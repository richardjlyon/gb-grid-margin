"""Grid Gauge — live data engine (v1).

Pulls the latest FUELINST snapshot from Elexon's BMRS Insights API plus the NESO
embedded solar/wind estimate, and computes the live headline numbers: the verdict
pair and the capacity-trap share, as shares of national demand.

No modelled figures. Every number traces to Elexon or NESO:
- transmission generation + interconnector flows: Elexon FUELINST (5-min).
- embedded solar + embedded wind: NESO embedded forecast (the figure NESO nets
  off national demand; CORS-open, so the live browser layer can fetch it too).
- demand reconciliation: Elexon demand outturn (INDO — national demand).

Two build-time guards defend the published figures (see sanity_check):
- cross-check: NESO embedded solar must agree with Sheffield Solar PV_Live (the
  independent GB outturn series) within tolerance. PV_Live is server-side only —
  it sends no CORS header, so it cannot be the live figure, only the auditor.
- reconciliation: the supply-side denominator must agree with Elexon INDO +
  embedded within tolerance.

Denominator = national demand, defined as:
    national_demand = positive transmission generation (excl. interconnectors and
                      pumped storage)
                    + net interconnector imports (sum of all INT*, exports net off)
                    + embedded solar
                    + embedded wind
Pumped-storage pumping (negative PS) is demand, not supply, so it is excluded.
Shares sum to 100% by construction. See engine/NOTES.md.
"""

from __future__ import annotations

import json
import time
import urllib.request
from datetime import datetime, timedelta, timezone

from engine.models import (
    DemandOutturnRow,
    EmbeddedRow,
    FuelInstRecord,
    PvLiveResponse,
)

BASE = "https://data.elexon.co.uk/bmrs/api/v1"
NESO = "https://api.neso.energy/api/3/action"
PVLIVE = "https://api.solar.sheffield.ac.uk/pvlive/api/v4"

# NESO embedded solar/wind forecast — live (rolling) resource.
NESO_EMBEDDED_RID = "db6c038f-98af-4570-ab60-24d71ebd0ae5"

# Fuel-type groupings within FUELINST.
GAS = {"CCGT", "OCGT"}
WIND = {"WIND"}
# Interconnectors are INT*; pumped storage is PS — both handled specially below.

# Build-time guard tolerances.
# NESO EMBEDDED_SOLAR_FORECAST vs Sheffield PV_Live OUTTURN: a forecast against a
# measurement, so their normal disagreement IS forecast error, not a feed fault. The
# tripwire's job is a GROSS feed fault (zeroed, doubled, frozen or wrong-unit), so it
# trips only on a gap that is large both as a share of PV_Live and in megawatts.
# The share alone polices the weather: on a dull winter day a 1,500 MW miss on a 25 GW
# fleet is 100% of the reading (2026-12-07 and 2026-12-08 failed good builds that way).
# Nor are the two always the same half-hour: NESO drops past rows on republish, so at
# dusk its 15:30 met PV_Live's 15:00 (2026-12-11, 463 vs 1322; PV_Live's 15:30 was 447).
# Measured on 16,525 half-hours of NESO forecasts as issued, Jan 2025 - Dec 2026: 0.17%
# trip, 0.26% when one half-hour apart; the old rule (50% above a 1,000 MW floor) tripped
# 2.6% and 9.5% of sunlit ones. Below 3,000 MW of sun a zeroed feed passes: that is the
# size of an ordinary forecast miss, so no threshold can tell them apart.
# Recalibrate with scripts/calibrate_solar_guard.py, never by taste.
SOLAR_CROSSCHECK_TOL = 0.50
SOLAR_CROSSCHECK_MIN_GAP_MW = 3000
# Reconciliation is loose by design. INDO (national demand) is the right reference, NOT
# ITSDO: ITSDO additionally counts interconnector exports, station load and PS pumping
# as demand, so it diverged from this national-demand reconstruction by the export
# volume on an export night and false-alarmed (engine/NOTES.md §3). This guard exists
# to catch a gross feed failure (zeroed/doubled/wrong-unit), not to certify accuracy —
# the headline-moving solar figure is policed separately by the PV_Live cross-check.
# The residual is reported (reconcile_residual_pct) rather than hidden.
# The normal gap is NOT a small constant offset: the supply reconstruction runs above
# INDO, and the gap grows overnight as demand falls while pumping, exports and station
# load do not (2026-11-09: 6% at 00:30Z rising to 16% at 03:30Z). Over the settled
# store 2016-2026 the gap peaks at +24.8% on an ordinary night, while a zeroed, doubled
# or wrong-unit FUELINST injected into any clean half-hour misses by at least 41.4%
# (smallest on a sunny summer weekend, when embedded solar is large). 12% sat inside
# the normal range: it tripped the 2026-11-09 03:50Z build (15.0%) on good data and
# staled site/data/latest.json. 0.33 sits midway between the two, and in ten years
# trips only the half-hours that are holes in the settled data (0.05%). Recalibrate
# with scripts/calibrate_reconcile_guard.py, never by taste.
RECONCILE_TOL = 0.33          # denominator vs INDO + embedded — gross-fault tripwire

# Retry budget for the flaky NESO origin, mirroring NESO_RETRIES in site/live.js so the
# build tolerates exactly what the live browser layer already tolerates.
NESO_RETRIES = 1
NESO_RETRY_BACKOFF_S = 2.0

# Snapshot/embedded preconditions — mirrored byte-for-byte in site/verdict.js so the
# browser refuses a structurally-valid-but-incomplete feed exactly as the build does.
REQUIRED_FUELS = {"CCGT", "WIND", "NUCLEAR"}   # must be present in a complete FUELINST bucket
DEMAND_FLOOR_MW = 15000        # a plausible-floor; below this the bucket is partial
EMBEDDED_WINDOW_MIN = 30       # embedded estimate must be within this of the snapshot


def validate_snapshot(mix: dict[str, int], demand: int) -> bool:
    """True only if the FUELINST bucket looks complete (not a partial publish)."""
    if not REQUIRED_FUELS <= mix.keys():
        return False
    if not any(k.upper().startswith("INT") for k in mix):
        return False
    return demand >= DEMAND_FLOOR_MW


def embedded_in_window(embedded_time: str, snapshot_time: str) -> bool:
    """True if the embedded estimate is within EMBEDDED_WINDOW_MIN of the snapshot.

    Fail-closed: an unparseable timestamp returns False (treated as stale), never fresh.
    """
    try:
        emb = datetime.fromisoformat(embedded_time)
        snap = datetime.fromisoformat(snapshot_time)
    except ValueError:
        return False
    return abs((emb - snap).total_seconds()) <= EMBEDDED_WINDOW_MIN * 60


def _get_json(url: str, retries: int = 0, backoff_s: float = 2.0) -> dict | list:
    """GET and parse JSON, optionally retrying a transient failure.

    `retries` mirrors NESO_RETRIES in site/live.js. The browser already retried a
    flaky NESO origin once while this build did not, so a blip the live page rode
    out instead failed the build and staled site/data/latest.json.
    """
    req = urllib.request.Request(url, headers={"User-Agent": "grid-gauge/1.0"})
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as exc:                      # noqa: BLE001 — retry any transport/parse blip
            last = exc
            if attempt < retries:
                time.sleep(backoff_s * (attempt + 1))
    raise last if last else RuntimeError(f"no response from {url}")


# --- Elexon FUELINST -------------------------------------------------------

def fetch_fuelinst(minutes: int = 180) -> list[FuelInstRecord]:
    """Return FUELINST records published in the last `minutes` minutes.

    180 (mirroring site/live.js FUELINST_WINDOW_MIN) so the window also holds the bucket
    at the INDO period's midpoint — INDO publishes ~30-60 min behind real time, and the
    reconciliation must compare like times (see sanity_check).
    """
    now = datetime.now(timezone.utc)
    frm = now.replace(second=0, microsecond=0)
    frm = frm.fromtimestamp(now.timestamp() - minutes * 60, timezone.utc)
    fmt = "%Y-%m-%dT%H:%MZ"
    url = (f"{BASE}/datasets/FUELINST/stream"
           f"?publishDateTimeFrom={frm.strftime(fmt)}"
           f"&publishDateTimeTo={now.strftime(fmt)}")
    data = _get_json(url)
    assert isinstance(data, list), "FUELINST stream did not return a list"
    return [FuelInstRecord.model_validate(r) for r in data]


def latest_snapshot(records: list[FuelInstRecord]) -> tuple[str, dict[str, int]]:
    """Collapse records to the single most recent 5-min snapshot: {fuelType: MW}."""
    if not records:
        raise RuntimeError("FUELINST returned no records")
    latest = max(r.start_time for r in records)
    mix = {r.fuel_type: r.generation for r in records if r.start_time == latest}
    return latest, mix


def snapshot_at(records: list[FuelInstRecord], anchor: datetime) -> tuple[str, dict[str, int]]:
    """Collapse records to the 5-min snapshot nearest `anchor`: (time, {fuelType: MW}).

    Mirrored in site/verdict.js snapshotAt — the reconciliation guard on both sides
    reconstructs demand at the reference's own time, not at "now".
    """
    if not records:
        raise RuntimeError("FUELINST returned no records")
    nearest = min(
        (r.start_time for r in records),
        key=lambda t: abs(datetime.fromisoformat(t) - anchor))
    mix = {r.fuel_type: r.generation for r in records if r.start_time == nearest}
    return nearest, mix


# --- NESO embedded solar/wind ----------------------------------------------

def fetch_embedded_rows() -> list[EmbeddedRow]:
    """Return the full NESO embedded forecast horizon.

    limit=1000 + explicit sort, mirroring site/live.js: limit=100 with no sort relied on
    NESO keeping _id=1 pinned to ~now, and a late republish silently dropped the row
    nearest the anchor.

    Retried NESO_RETRIES times, matching site/live.js. The NESO origin intermittently
    answers 200 with an EMPTY record set (seen 2026-09-30T05:25Z), which is a blip and
    not an empty horizon — so the retry covers the empty payload, not just a thrown
    transport error. Without it a blip the live page rides out instead failed the build
    and left site/data/latest.json to age past its 12 h cutoff.
    """
    url = (f"{NESO}/datastore_search"
           f"?resource_id={NESO_EMBEDDED_RID}&limit=1000&sort=_id")
    for attempt in range(NESO_RETRIES + 1):
        payload = _get_json(url, retries=NESO_RETRIES)
        assert isinstance(payload, dict), "NESO datastore_search did not return an object"
        raw = payload["result"]["records"]
        if raw:
            return [EmbeddedRow.model_validate(r) for r in raw]
        if attempt < NESO_RETRIES:
            time.sleep(NESO_RETRY_BACKOFF_S * (attempt + 1))
    raise RuntimeError("NESO embedded forecast returned no records")


def pick_embedded(rows: list[EmbeddedRow], at: datetime) -> dict:
    """Return the embedded estimate nearest `at`: {time, solar, wind, *_capacity}."""
    row = min(rows, key=lambda r: abs((r.when() - at).total_seconds()))
    return {
        "time": f"{row.date_gmt[:10]}T{row.time_gmt}Z",
        "solar_mw": row.solar_mw,
        "wind_mw": row.wind_mw,
        "solar_capacity_mw": row.solar_capacity_mw,
        "wind_capacity_mw": row.wind_capacity_mw,
    }


# --- Sheffield Solar PV_Live (cross-check only) -----------------------------

def fetch_pvlive_solar() -> dict:
    """Return the latest national PV_Live outturn: {generation_mw, time}."""
    data = _get_json(f"{PVLIVE}/gsp/0")
    assert isinstance(data, dict), "PV_Live did not return an object"
    resp = PvLiveResponse.model_validate(data)
    return {"time": resp.time(), "solar_mw": resp.solar_mw()}


# --- Elexon demand (reconciliation only) ------------------------------------

def fetch_indo() -> tuple[int, str]:
    """Return the latest Initial (National) Demand Outturn: (MW, period startTime).

    Picks the most recent row carrying a non-null INDO — Elexon occasionally publishes
    a present-but-null demand for the very latest period, which must not abort the build.
    The startTime is needed because INDO lags real time by ~30-60 min: the reconciliation
    must compare it against a reconstruction for the SAME half-hour, not for "now".
    """
    today = datetime.now(timezone.utc).date()
    # From yesterday: for the first hour of a day Elexon has no demand for "today" yet
    # (2026-11-18 and 2026-11-20 builds failed on that at ~00:10Z).
    url = (f"{BASE}/demand/outturn"
           f"?settlementDateFrom={today - timedelta(days=1)}&settlementDateTo={today}")
    payload = _get_json(url)
    assert isinstance(payload, dict), "demand/outturn did not return an object"
    rows = [DemandOutturnRow.model_validate(r) for r in payload["data"]]
    for row in reversed(rows):
        if row.indo is not None:
            return row.indo, row.start_time
    raise RuntimeError("demand/outturn returned no non-null INDO value")


# --- Verdict ----------------------------------------------------------------

def compute_verdict(mix: dict[str, int], embedded: dict) -> dict:
    """Compute live shares of national demand from FUELINST + embedded estimate."""
    solar = embedded["solar_mw"]
    embedded_wind = embedded["wind_mw"]

    trans_wind = sum(mix.get(f, 0) for f in WIND)
    wind = trans_wind + embedded_wind
    gas = sum(mix.get(f, 0) for f in GAS)
    net_imports = sum(v for k, v in mix.items() if k.upper().startswith("INT"))
    nuclear = mix.get("NUCLEAR", 0)
    biomass = mix.get("BIOMASS", 0)

    # Positive transmission generation excluding interconnectors and pumped storage.
    # INT* is matched case-insensitively so the JS port (toUpperCase) cannot diverge.
    other = sum(v for k, v in mix.items()
                if v > 0 and not k.upper().startswith("INT") and k != "PS"
                and k not in WIND | GAS | {"NUCLEAR", "BIOMASS"})

    # National demand = supply serving it. Pumped-storage pumping (negative PS) is
    # demand, so it is not in this sum; interconnector exports net off via net_imports.
    demand = (trans_wind + gas + nuclear + biomass + other
              + net_imports + solar + embedded_wind)

    def pct(x: int) -> float:
        return round(x / demand * 100, 1) if demand else 0.0

    # The reliability cut: firm, dispatchable, weather-independent generation Britain can
    # call on (gas + nuclear + biomass + other firm fuels) vs the sources that fall away
    # together in a synoptic calm (wind + solar + imports). These partition demand exactly.
    firm = gas + nuclear + biomass + other
    notfirm = wind + solar + net_imports

    return {
        "snapshot": None,        # filled by caller
        "embedded_time": embedded["time"],
        "national_demand_mw": demand,
        "wind_mw": wind,
        "solar_mw": solar,
        "gas_mw": gas,
        "net_import_mw": net_imports,
        "nuclear_mw": nuclear,
        "biomass_mw": biomass,
        "other_mw": other,
        "firm_mw": firm,
        "notfirm_mw": notfirm,
        "wind_pct": pct(wind),
        "solar_pct": pct(solar),
        "gas_pct": pct(gas),
        "import_pct": pct(net_imports),
        "nuclear_pct": pct(nuclear),
        "biomass_pct": pct(biomass),
        "other_pct": pct(other),
        "firm_pct": pct(firm),
        "notfirm_pct": pct(notfirm),
        "gas_plus_imports_pct": pct(gas + net_imports),
        "renewables_pct": pct(wind + solar),
        "solar_included": True,
    }


def sanity_check(v: dict, pvlive_solar: float, neso_solar_at_pvlive: float | None,
                 indo: int, recon_demand_mw: float | None, recon_embedded: dict | None) -> None:
    """Build-time guards: fail loudly if a published figure is implausible.

    Both external references (PV_Live, INDO) lag real time by ~30-60 min, so each is
    compared against OUR value for the reference's own timestamp — never against "now".
    Comparing now-vs-lagged tripped both guards every steep morning ramp (the Aug 2026
    four-day fallback outage). A reference that cannot be time-aligned arrives as None
    and that check is skipped: these are gross-feed-failure tripwires, not freshness
    gates — freshness is policed by embedded_in_window/validate_snapshot.
    """
    assert v["national_demand_mw"] > 0, "non-positive national demand"
    assert 0 <= v["wind_pct"] <= 100, f"wind_pct out of range: {v['wind_pct']}"
    assert v["gas_plus_imports_pct"] <= 100.0, "gas+imports over 100%"

    # Cross-check: NESO embedded solar vs Sheffield PV_Live, at PV_Live's timestamp
    # (or the next half-hour, when NESO has already dropped that row).
    if neso_solar_at_pvlive is not None:
        gap = abs(neso_solar_at_pvlive - pvlive_solar)
        allowed = max(SOLAR_CROSSCHECK_TOL * pvlive_solar, SOLAR_CROSSCHECK_MIN_GAP_MW)
        assert gap <= allowed, (
            f"solar cross-check failed: NESO {neso_solar_at_pvlive} vs "
            f"PV_Live {pvlive_solar:.0f} (gap {gap:.0f} MW > {allowed:.0f} MW)")

    # Reconciliation: supply-side reconstruction vs Elexon INDO (national demand) +
    # embedded, all evaluated at the INDO period's midpoint. PARITY-LOCKED with
    # site/live.js tryLive.
    v["reconcile_residual_pct"] = None
    if recon_demand_mw is not None and recon_embedded is not None:
        expected = indo + recon_embedded["solar_mw"] + recon_embedded["wind_mw"]
        if expected > 0:
            diff = abs(recon_demand_mw - expected) / expected
            v["reconcile_residual_pct"] = round(diff * 100, 1)
            assert diff <= RECONCILE_TOL, (
                f"demand reconciliation failed: computed {recon_demand_mw} vs "
                f"INDO+embedded {expected} ({diff:.1%} > {RECONCILE_TOL:.0%})")


def aligned_refs(records: list[FuelInstRecord], embedded_rows: list[EmbeddedRow],
                 pvlive_time: str, indo_start: str) -> tuple[float | None, float | None, dict | None]:
    """Time-align the two external references for sanity_check.

    Returns (neso_solar_at_pvlive, recon_demand_mw, recon_embedded); None where the
    nearest available data is further than EMBEDDED_WINDOW_MIN from the reference's
    own time (that check is then skipped rather than compared across a ramp).
    """
    neso_solar = None
    emb_at_pvlive = pick_embedded(embedded_rows, datetime.fromisoformat(pvlive_time))
    if embedded_in_window(emb_at_pvlive["time"], pvlive_time):
        neso_solar = emb_at_pvlive["solar_mw"]

    recon_demand, recon_embedded = None, None
    mid = datetime.fromisoformat(indo_start) + timedelta(minutes=15)
    mid_iso = mid.strftime("%Y-%m-%dT%H:%M:%SZ")
    recon_time, recon_mix = snapshot_at(records, mid)
    emb_at_mid = pick_embedded(embedded_rows, mid)
    if embedded_in_window(recon_time, mid_iso) and embedded_in_window(emb_at_mid["time"], mid_iso):
        recon_embedded = emb_at_mid
        recon_demand = compute_verdict(recon_mix, emb_at_mid)["national_demand_mw"]
    return neso_solar, recon_demand, recon_embedded


def main() -> None:
    records = fetch_fuelinst()
    snapshot, mix = latest_snapshot(records)
    embedded_rows = fetch_embedded_rows()
    embedded = pick_embedded(embedded_rows, datetime.now(timezone.utc))
    pvlive = fetch_pvlive_solar()
    indo, indo_start = fetch_indo()

    verdict = compute_verdict(mix, embedded)
    verdict["snapshot"] = snapshot
    neso_solar, recon_demand, recon_embedded = aligned_refs(
        records, embedded_rows, pvlive["time"], indo_start)
    sanity_check(verdict, pvlive["solar_mw"], neso_solar, indo, recon_demand, recon_embedded)

    print(f"Snapshot: {snapshot}  (embedded {embedded['time']})")
    print(f"  Renewables (wind+solar): {verdict['renewables_pct']}%  "
          f"({verdict['wind_mw'] + verdict['solar_mw']} MW)")
    print(f"    of which wind        : {verdict['wind_pct']}%  ({verdict['wind_mw']} MW)")
    print(f"    of which solar       : {verdict['solar_pct']}%  ({verdict['solar_mw']} MW)")
    print(f"  Gas & imports          : {verdict['gas_plus_imports_pct']}%  "
          f"({verdict['gas_mw'] + verdict['net_import_mw']} MW)")
    print(f"    of which gas         : {verdict['gas_pct']}%  ({verdict['gas_mw']} MW)")
    print(f"    of which imports     : {verdict['import_pct']}%  ({verdict['net_import_mw']} MW)")
    print(f"  National demand        : {verdict['national_demand_mw']} MW")
    print(f"  [cross-check] PV_Live solar {pvlive['solar_mw']:.0f} MW @ {pvlive['time']}")
    print(f"  [reconcile]   INDO {indo} MW + embedded  "
          f"(residual {verdict['reconcile_residual_pct']}%)")
    print(json.dumps(verdict, indent=2))


if __name__ == "__main__":
    main()
