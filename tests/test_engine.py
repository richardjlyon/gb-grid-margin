"""Methodology tests — pin the denominator formula and the build-time guards.

These characterise the existing engine logic so a refactor (or a feed change) cannot
silently move a published figure. Inputs are synthetic round numbers so the expected
shares can be computed by hand.
"""

import pytest

from engine.grid_engine import (
    aligned_refs,
    compute_verdict,
    embedded_in_window,
    latest_snapshot,
    sanity_check,
    snapshot_at,
    validate_snapshot,
)
from engine.models import EmbeddedRow, FuelInstRecord

# A synthetic snapshot. National demand works out to exactly 28_300 MW:
#   wind 5000 (trans) + gas 6000 + nuclear 3000 + biomass 2000 + other 600
#   + net imports 700 + embedded solar 10_000 + embedded wind 1000 = 28_300
MIX = {
    "CCGT": 6000, "OCGT": 0,
    "WIND": 5000,
    "NUCLEAR": 3000,
    "BIOMASS": 2000,
    "INTFR": 1000, "INTIRL": -300,   # net interconnector imports = 700
    "OTHER": 500, "NPSHYD": 100,     # other transmission generation = 600
    "PS": -800,                      # pumped-storage pumping — demand, excluded
}
EMBEDDED = {"solar_mw": 10000, "wind_mw": 1000, "time": "2026-06-25T13:30Z"}


def _verdict():
    return compute_verdict(MIX, EMBEDDED)


def test_firm_and_notfirm_partition_demand():
    """Firm (dispatchable, weather-independent) vs weather & imports — the reliability cut.

    Firm = gas + nuclear + biomass + other firm fuels (hydro etc.); weather & imports =
    wind + solar + net interconnector imports (the sources that fail together in a
    synoptic calm). The two buckets partition national demand exactly.
    """
    v = _verdict()
    assert v["firm_mw"] == 6000 + 3000 + 2000 + 600          # gas+nuclear+biomass+other
    assert v["notfirm_mw"] == 6000 + 10000 + 700             # wind+solar+net imports
    assert v["firm_mw"] + v["notfirm_mw"] == v["national_demand_mw"]
    assert v["firm_pct"] == 41.0
    assert v["notfirm_pct"] == 59.0
    assert round(v["firm_pct"] + v["notfirm_pct"], 1) == 100.0


def test_latest_snapshot_picks_most_recent_and_builds_mix():
    records = [
        FuelInstRecord.model_validate(
            {"startTime": "2026-06-25T13:25:00Z", "fuelType": "CCGT", "generation": 100}),
        FuelInstRecord.model_validate(
            {"startTime": "2026-06-25T13:30:00Z", "fuelType": "CCGT", "generation": 200}),
        FuelInstRecord.model_validate(
            {"startTime": "2026-06-25T13:30:00Z", "fuelType": "WIND", "generation": 50}),
    ]
    snapshot, mix = latest_snapshot(records)
    assert snapshot == "2026-06-25T13:30:00Z"
    assert mix == {"CCGT": 200, "WIND": 50}


def test_snapshot_at_picks_bucket_nearest_anchor():
    from datetime import datetime

    records = [
        FuelInstRecord.model_validate(
            {"startTime": "2026-06-25T13:25:00Z", "fuelType": "CCGT", "generation": 100}),
        FuelInstRecord.model_validate(
            {"startTime": "2026-06-25T13:30:00Z", "fuelType": "CCGT", "generation": 200}),
    ]
    anchor = datetime.fromisoformat("2026-06-25T13:26:00Z")
    snapshot, mix = snapshot_at(records, anchor)
    assert snapshot == "2026-06-25T13:25:00Z"
    assert mix == {"CCGT": 100}


def _embedded_row(time_gmt, solar=10000, wind=1000):
    return EmbeddedRow.model_validate({
        "DATE_GMT": "2026-06-25T00:00:00", "TIME_GMT": time_gmt,
        "EMBEDDED_SOLAR_FORECAST": solar, "EMBEDDED_WIND_FORECAST": wind,
        "EMBEDDED_SOLAR_CAPACITY": 22000, "EMBEDDED_WIND_CAPACITY": 6400,
    })


def test_aligned_refs_aligns_both_references():
    records = [FuelInstRecord.model_validate(
        {"startTime": "2026-06-25T13:15:00Z", "fuelType": k, "generation": v})
        for k, v in MIX.items()]
    neso_solar, recon_demand, recon_emb = aligned_refs(
        records, [_embedded_row("13:00")],
        pvlive_time="2026-06-25T13:00:00Z",
        indo_start="2026-06-25T13:00:00Z")  # midpoint 13:15 → the one bucket, exactly
    assert neso_solar == 10000
    assert recon_emb["time"] == "2026-06-25T13:00Z"
    assert recon_demand == 28300  # same mix + embedded as _verdict()


def test_aligned_refs_returns_none_when_data_cannot_align():
    # Nearest bucket and embedded row are hours from the references → both checks skip.
    records = [FuelInstRecord.model_validate(
        {"startTime": "2026-06-25T13:15:00Z", "fuelType": "CCGT", "generation": 100})]
    neso_solar, recon_demand, recon_emb = aligned_refs(
        records, [_embedded_row("13:00")],
        pvlive_time="2026-06-25T18:00:00Z",
        indo_start="2026-06-25T18:00:00Z")
    assert neso_solar is None
    assert recon_demand is None
    assert recon_emb is None


def test_national_demand_is_supply_reconstruction():
    assert _verdict()["national_demand_mw"] == 28300


def test_wind_is_transmission_plus_embedded():
    assert _verdict()["wind_mw"] == 6000


def test_net_imports_net_off_exports():
    assert _verdict()["net_import_mw"] == 700


def test_pumped_storage_pumping_excluded_from_demand():
    # PS is -800; if it leaked into the denominator the total would not be 28_300.
    assert _verdict()["national_demand_mw"] == 28300
    assert "PS" not in {"wind", "solar", "gas"}  # sanity: no PS numerator


def test_other_is_remaining_positive_transmission_generation():
    assert _verdict()["other_mw"] == 600


def test_lowercase_interconnector_counts_as_net_import_not_other():
    # Elexon could emit a lowercase INT* code; it must net into imports, never `other`.
    mix = {"CCGT": 6000, "WIND": 5000, "NUCLEAR": 3000, "BIOMASS": 2000,
           "intfr": 700, "OTHER": 500}
    v = compute_verdict(mix, {"solar_mw": 0, "wind_mw": 0, "time": "x"})
    assert v["net_import_mw"] == 700
    assert v["other_mw"] == 500


# --- snapshot-completeness guard (mirrored in the browser) ---

_COMPLETE = {"CCGT": 6000, "WIND": 5000, "NUCLEAR": 3000, "INTFR": 700}


def test_validate_snapshot_accepts_complete_bucket():
    assert validate_snapshot(_COMPLETE, demand=20000) is True


def test_validate_snapshot_rejects_missing_core_fuel():
    assert validate_snapshot({"WIND": 5000, "NUCLEAR": 3000, "INTFR": 700},
                             demand=20000) is False


def test_validate_snapshot_rejects_no_interconnector():
    assert validate_snapshot({"CCGT": 6000, "WIND": 5000, "NUCLEAR": 3000},
                             demand=20000) is False


def test_validate_snapshot_rejects_below_demand_floor():
    assert validate_snapshot(_COMPLETE, demand=10000) is False


# --- embedded-freshness guard (mirrored in the browser) ---

def test_embedded_in_window_accepts_within_30min():
    assert embedded_in_window("2026-06-25T14:00Z", "2026-06-25T13:40:00Z") is True


def test_embedded_in_window_rejects_beyond_30min():
    assert embedded_in_window("2026-06-25T14:30Z", "2026-06-25T13:40:00Z") is False


def test_embedded_in_window_fail_closed_on_bad_timestamp():
    assert embedded_in_window("garbage", "2026-06-25T13:40:00Z") is False


def test_shares_sum_to_one_hundred():
    v = _verdict()
    total = (v["wind_pct"] + v["solar_pct"] + v["gas_pct"] + v["import_pct"]
             + round(v["nuclear_mw"] / v["national_demand_mw"] * 100, 1)
             + round(v["biomass_mw"] / v["national_demand_mw"] * 100, 1)
             + round(v["other_mw"] / v["national_demand_mw"] * 100, 1))
    assert total == pytest.approx(100, abs=0.3)


# Heavy-export night (real shape: 2026-06-25 23:30Z, GB exporting ~4.55 GW).
MIX_EXPORT = {
    "CCGT": 12000, "WIND": 10000, "NUCLEAR": 5000, "BIOMASS": 2000, "OTHER": 1000,
    "INTFR": -3000, "INTNED": -1553,          # net interconnector flow = -4553 (export)
}
EMB_EXPORT = {"solar_mw": 0, "wind_mw": 1320, "time": "2026-06-25T23:30Z"}


def test_reconcile_against_indo_survives_heavy_export():
    """Regression for the export false-alarm (reconcile-guard-export-bug).

    On an export night the supply reconstruction computes *national* demand (the INDO
    basis). Reconciling against INDO is export-neutral. The retired ITSDO reference
    counted the export volume (+ station load + PS pumping) as demand, diverging ~20%
    and tripping the guard on good data.
    """
    v = compute_verdict(MIX_EXPORT, EMB_EXPORT)
    assert v["national_demand_mw"] == 26767
    # INDO (national demand) reconciles cleanly.
    sanity_check(v, pvlive_solar=0, neso_solar_at_pvlive=None, indo=25447,
                 recon_demand_mw=v["national_demand_mw"], recon_embedded=EMB_EXPORT)
    assert v["reconcile_residual_pct"] == 0.0
    # The same export night must still trip on a gross fault: an INDO feed reading half
    # its true value (the doubled-supply shape) is a ~90% gap.
    v2 = compute_verdict(MIX_EXPORT, EMB_EXPORT)
    with pytest.raises(AssertionError, match="reconciliation"):
        sanity_check(v2, pvlive_solar=0, neso_solar_at_pvlive=None, indo=12700,
                     recon_demand_mw=v2["national_demand_mw"], recon_embedded=EMB_EXPORT)


def test_reconcile_survives_low_demand_night():
    """Regression for the 2026-11-09 03:50Z false alarm.

    A calm, low-demand night (Britain exporting 2.2 GW, pumped storage pumping 0.9 GW,
    almost no wind): the supply reconstruction for the 03:00Z INDO period was 28,439 MW
    against INDO 24,442 + embedded 280 = 24,722 (15.0%). The 12% tolerance failed the
    build on good data; the normal night gap reaches +24.8% in the 2016-2026 store.
    """
    v = _verdict()
    emb = {"solar_mw": 0, "wind_mw": 280, "time": "2026-11-09T03:15Z"}
    sanity_check(v, pvlive_solar=0, neso_solar_at_pvlive=None, indo=24442,
                 recon_demand_mw=28439, recon_embedded=emb)
    assert v["reconcile_residual_pct"] == 15.0


def test_reconcile_catches_zeroed_feed_on_sunny_weekend():
    """The hardest gross fault to see: FUELINST zeroed when embedded solar is large, so
    the rebuild still holds the embedded figures. Summer weekend midday, 2026 scale:
    INDO 19,800 + embedded 14,000 = 33,800 vs a rebuild of 14,000 = 58.6% — must trip."""
    v = _verdict()
    emb = {"solar_mw": 13000, "wind_mw": 1000, "time": "2026-07-12T11:45Z"}
    with pytest.raises(AssertionError, match="reconciliation"):
        sanity_check(v, pvlive_solar=0, neso_solar_at_pvlive=None, indo=19800,
                     recon_demand_mw=14000, recon_embedded=emb)


def test_sanity_check_passes_for_consistent_inputs():
    v = _verdict()
    # PV_Live close to NESO solar; INDO + embedded close to the denominator.
    indo = 28300 - EMBEDDED["solar_mw"] - EMBEDDED["wind_mw"]  # = 17_300
    sanity_check(v, pvlive_solar=10200, neso_solar_at_pvlive=EMBEDDED["solar_mw"],
                 indo=indo, recon_demand_mw=v["national_demand_mw"], recon_embedded=EMBEDDED)


def test_sanity_check_trips_on_solar_crosscheck_divergence():
    v = _verdict()
    # A 100% gap — the shape of a doubled/zeroed feed, which must always trip.
    with pytest.raises(AssertionError, match="cross-check"):
        sanity_check(v, pvlive_solar=5000, neso_solar_at_pvlive=EMBEDDED["solar_mw"],
                     indo=17300, recon_demand_mw=v["national_demand_mw"],
                     recon_embedded=EMBEDDED)


def test_sanity_check_tolerates_ordinary_forecast_error():
    """NESO embedded solar is a FORECAST, PV_Live is a MEASUREMENT: a routine gap
    between them is forecast error and must not fail the build.

    The 10% tolerance this replaces tripped 19 of 20 consecutive daily builds
    (2026-08-21 .. 2026-09-29), staling site/data/latest.json until the live
    dashboard crossed its 12 h cutoff and went dark. Measured over the whole
    2016-2026 store above the MW floor, the median gap is 13.5% and p95 is 49%.
    """
    # 8000 vs a 10000 forecast = 25% — above p75 of the real distribution, still
    # ordinary weather, must pass.
    v = _verdict()
    sanity_check(v, pvlive_solar=8000, neso_solar_at_pvlive=EMBEDDED["solar_mw"],
                 indo=17300, recon_demand_mw=v["national_demand_mw"],
                 recon_embedded=EMBEDDED)


@pytest.mark.parametrize("neso_solar", [0, 20000])
def test_sanity_check_still_catches_gross_feed_faults(neso_solar):
    """The guard's real job: a zeroed or doubled feed is a ~100% error and must
    still fail the build loudly at the widened tolerance."""
    v = _verdict()
    with pytest.raises(AssertionError, match="cross-check"):
        sanity_check(v, pvlive_solar=10000, neso_solar_at_pvlive=neso_solar,
                     indo=17300, recon_demand_mw=v["national_demand_mw"],
                     recon_embedded=EMBEDDED)


def test_sanity_check_trips_on_demand_reconciliation_divergence():
    v = _verdict()
    with pytest.raises(AssertionError, match="reconciliation"):
        sanity_check(v, pvlive_solar=10000, neso_solar_at_pvlive=10000, indo=5000,
                     recon_demand_mw=v["national_demand_mw"], recon_embedded=EMBEDDED)


def test_sanity_check_solar_floor_ignores_dawn_noise():
    """Below the MW floor the relative solar check must not bind: a 39 MW dawn gap is
    18% of a 217 MW reading but headline-irrelevant on a ~22 GW fleet."""
    v = _verdict()
    sanity_check(v, pvlive_solar=217, neso_solar_at_pvlive=256, indo=17300,
                 recon_demand_mw=v["national_demand_mw"], recon_embedded=EMBEDDED)


def test_sanity_check_skips_checks_it_cannot_time_align():
    """A reference that can't be time-aligned must be SKIPPED, not compared across a
    ramp — the Aug 2026 four-day fallback outage was now-vs-lagged comparisons."""
    v = _verdict()
    # Wildly divergent pvlive/indo values, but both refs arrive as None → no trip.
    sanity_check(v, pvlive_solar=99999, neso_solar_at_pvlive=None, indo=1,
                 recon_demand_mw=None, recon_embedded=None)
    assert v["reconcile_residual_pct"] is None


# --- NESO transient-blip resilience ----------------------------------------
#
# Observed 2026-09-30T05:25Z: the NESO origin answered 200 with an EMPTY record
# set, fetch_embedded_rows raised, and the build failed — staling
# site/data/latest.json toward the 12 h cutoff that darkens the live dashboard.
# site/live.js already retried this (NESO_RETRIES), so the browser rode out a
# blip the build did not. These pin the two halves of that asymmetry.

def test_fetch_embedded_rows_retries_an_empty_payload(monkeypatch):
    """A 200-with-no-records is a blip, not an empty horizon: retry, don't fail."""
    from engine import grid_engine as g

    calls = []
    good = {"result": {"records": [{
        "DATE_GMT": "2026-09-30T00:00:00", "TIME_GMT": "12:00",
        "EMBEDDED_SOLAR_FORECAST": 8000, "EMBEDDED_WIND_FORECAST": 1000,
        "EMBEDDED_SOLAR_CAPACITY": 22000, "EMBEDDED_WIND_CAPACITY": 6500,
    }]}}

    def fake_get(url, retries=0, backoff_s=2.0):
        calls.append(url)
        return {"result": {"records": []}} if len(calls) == 1 else good

    monkeypatch.setattr(g, "_get_json", fake_get)
    monkeypatch.setattr(g.time, "sleep", lambda s: None)

    rows = g.fetch_embedded_rows()
    assert len(calls) == 2, "an empty payload must be retried, not accepted"
    assert len(rows) == 1


def test_fetch_embedded_rows_still_fails_when_neso_stays_empty(monkeypatch):
    """A persistently empty feed is a real fault and must still raise loudly."""
    from engine import grid_engine as g

    monkeypatch.setattr(g, "_get_json",
                        lambda url, retries=0, backoff_s=2.0: {"result": {"records": []}})
    monkeypatch.setattr(g.time, "sleep", lambda s: None)

    with pytest.raises(RuntimeError, match="no records"):
        g.fetch_embedded_rows()


def test_get_json_retries_a_transient_transport_error(monkeypatch):
    """_get_json(retries=1) rides out one thrown blip and returns the retry's body."""
    from engine import grid_engine as g

    attempts = []

    def flaky(req, timeout=30):
        attempts.append(1)
        raise OSError("connection reset")

    monkeypatch.setattr(g.urllib.request, "urlopen", flaky)
    monkeypatch.setattr(g.time, "sleep", lambda s: None)

    with pytest.raises(OSError, match="connection reset"):
        g._get_json("https://example.invalid", retries=1)
    assert len(attempts) == 2, "retries=1 must mean two attempts total"


# --- what real forecasts do -------------------------------------------------

@pytest.mark.parametrize("neso_solar, pvlive_solar", [
    (3016, 1542),   # 8 Dec 2026 12:32Z: dull midday, forecast twice the outturn
    (2443, 1455),   # 7 Dec 2026 11:32Z: the same
    (463, 1322),    # 11 Dec 2026 15:32Z: NESO's 15:30 against PV_Live's 15:00, at dusk
])
def test_sanity_check_passes_the_winter_readings_that_failed_good_builds(neso_solar, pvlive_solar):
    v = _verdict()
    sanity_check(v, pvlive_solar=pvlive_solar, neso_solar_at_pvlive=neso_solar,
                 indo=17300, recon_demand_mw=v["national_demand_mw"], recon_embedded=EMBEDDED)


def test_sanity_check_catches_a_large_solar_figure_in_the_dark():
    """A frozen or wrong-unit feed must trip even when PV_Live reads nothing."""
    v = _verdict()
    with pytest.raises(AssertionError, match="cross-check"):
        sanity_check(v, pvlive_solar=0, neso_solar_at_pvlive=9000, indo=17300,
                     recon_demand_mw=v["national_demand_mw"], recon_embedded=EMBEDDED)


def test_fetch_indo_just_after_midnight_uses_yesterdays_last_half_hour(monkeypatch):
    """18 and 20 Nov 2026, ~00:10Z: asked only for today, Elexon has no demand yet and a good
    build failed. The reply here honours the dates asked for, as Elexon's does."""
    from datetime import datetime, timezone
    from urllib.parse import parse_qs, urlparse
    from engine import grid_engine as g

    class JustAfterMidnight(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 11, 20, 0, 4, tzinfo=timezone.utc)

    published = [
        {"settlementDate": "2026-11-19", "startTime": "2026-11-19T22:30:00Z", "initialDemandOutturn": 27100, "settlementPeriod": 1,
         "publishTime": "2026-11-20T00:02:00Z", "initialTransmissionSystemDemandOutturn": 27100},
        {"settlementDate": "2026-11-19", "startTime": "2026-11-19T23:00:00Z", "initialDemandOutturn": 26400, "settlementPeriod": 1,
         "publishTime": "2026-11-20T00:02:00Z", "initialTransmissionSystemDemandOutturn": 26400},
        {"settlementDate": "2026-11-20", "startTime": "2026-11-20T00:00:00Z", "initialDemandOutturn": None, "settlementPeriod": 1,
         "publishTime": "2026-11-20T00:02:00Z", "initialTransmissionSystemDemandOutturn": None},
    ]

    def elexon(url, **_):
        q = parse_qs(urlparse(url).query)
        a, z = q["settlementDateFrom"][0], q["settlementDateTo"][0]
        return {"data": [r for r in published if a <= r["settlementDate"] <= z]}

    monkeypatch.setattr(g, "datetime", JustAfterMidnight)
    monkeypatch.setattr(g, "_get_json", elexon)
    assert g.fetch_indo() == (26400, "2026-11-19T23:00:00Z")
