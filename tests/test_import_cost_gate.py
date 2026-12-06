# tests/test_import_cost_gate.py
"""Independent recompute gate for the import_cost.json payload.

Recomputes daily import value straight from the raw CSV store (data/history/fuelhh_*.csv
and data/history/system_price_*.csv), sharing NO code with engine.import_cost, then
asserts the published payload cells agree on a sample of days. Also checks the
summary.worst_day and sanity-checks known magnitudes.

Skips if the raw data/history files are not present.
"""
from __future__ import annotations

import csv
import glob
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HIST = ROOT / "data" / "history"
FUELHH_GLOB = str(HIST / "fuelhh_*.csv")
PRICE_GLOB = str(HIST / "system_price_20*.csv")

pytestmark = pytest.mark.skipif(
    not glob.glob(FUELHH_GLOB) or not glob.glob(PRICE_GLOB),
    reason="history store not present in this checkout",
)


# ---------------------------------------------------------------------------
# Independent recompute — shares NO code with engine.import_cost
# ---------------------------------------------------------------------------

def _independent_daily_import_value() -> dict[str, float]:
    """Recompute daily import value from raw CSVs.

    Join FUELHH to system_price on (settlement_date, settlement_period).
    net_import = sum of INT* legs (case-insensitive; blank/None → 0).
    per-SP contribution = max(max(net_import, 0) * 0.5 * price, 0.0).
    Skip SPs with no price-store match.
    Aggregate per day, round to 1 dp.
    """
    # Load price index: (settlement_date, settlement_period) → float
    price_idx: dict[tuple[str, str], float] = {}
    for path in sorted(glob.glob(PRICE_GLOB)):
        with open(path, newline="") as f:
            for row in csv.DictReader(f):
                price_idx[(row["settlement_date"], row["settlement_period"])] = float(
                    row["system_sell_price"]
                )

    # Accumulate daily import value from fuelhh rows
    daily_acc: dict[str, float] = {}
    for path in sorted(glob.glob(FUELHH_GLOB)):
        with open(path, newline="") as f:
            reader = csv.DictReader(f)
            # Identify INT* columns (case-insensitive, exclude INDO/ITSDO which are demand cols)
            int_cols = [
                c for c in (reader.fieldnames or [])
                if c.upper().startswith("INT") and c not in ("INDO", "ITSDO")
            ]
            for row in reader:
                key = (row["settlement_date"], row["settlement_period"])
                if key not in price_idx:
                    continue
                price = price_idx[key]
                # Sum INT* legs; blanks and None → 0
                net_import = sum(
                    float(row[c]) if row.get(c) not in (None, "") else 0.0
                    for c in int_cols
                )
                imp = max(net_import, 0.0)
                # Floor per-SP contribution at £0 (negative price → no cost)
                contribution = max(imp * 0.5 * price, 0.0)
                d = row["settlement_date"]
                daily_acc[d] = daily_acc.get(d, 0.0) + contribution

    return {d: round(v, 1) for d, v in daily_acc.items()}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _published_payload() -> dict:
    from engine import import_cost, history, system_price_history
    fuelhh_rows = history.read_store()
    price_rows = system_price_history.read_store()
    return import_cost.build_payload(fuelhh_rows, price_rows, "test")


def _carpet_cell(payload: dict, day: str) -> float | None:
    """Return the carpet cell for a given YYYY-MM-DD date, or None if absent."""
    year = day[:4]
    md = day[5:]
    doy = payload["carpet"]["doy"]
    rows = payload["carpet"]["rows"]
    if year not in rows or md not in doy:
        return None
    return rows[year][doy.index(md)]


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_sample_days_match_independent_recompute():
    """Published carpet cells must exactly match independent recompute for sample days."""
    independent = _independent_daily_import_value()
    payload = _published_payload()

    # Sample: 2026-06-23, 2022-12-12 (big day), 2020-02-29 (leap), 2021-07-15 (summer),
    # 2022-11-26 (export day — net negative, so published cell must be £0.0).
    samples = ["2026-06-23", "2022-12-12", "2020-02-29", "2021-07-15", "2022-11-26"]
    checked = 0
    for day in samples:
        published = _carpet_cell(payload, day)
        # All five are settled historical dates that are always present; a missing cell
        # is a data regression, not a benign skip — fail loudly.
        assert published is not None, f"{day}: sample day absent from carpet"
        indep = independent.get(day)
        assert indep is not None, f"{day}: day missing from independent recompute"
        assert published == indep, (
            f"{day}: published={published} != independent={indep}"
        )
        checked += 1

    assert checked == 5, f"expected all 5 sample days checked, got {checked}"


def test_export_day_cell_is_zero_and_nonnegative():
    """Export day (2022-11-26) has net negative imports; its cell must be £0.0."""
    payload = _published_payload()
    cell = _carpet_cell(payload, "2022-11-26")
    assert cell is not None, "2022-11-26 missing from carpet"
    assert cell == 0.0, f"export day cell should be 0.0, got {cell}"
    # Belt-and-braces: assert no cell in any year is negative
    for yr, row in payload["carpet"]["rows"].items():
        for i, v in enumerate(row):
            if v is not None:
                assert v >= 0.0, (
                    f"carpet cell {yr}[{i}] = {v} is negative (import cost can't be negative)"
                )


def test_worst_day_matches_independent_max():
    """summary.worst_day must match the maximum over the independent daily series."""
    independent = _independent_daily_import_value()
    payload = _published_payload()
    worst_date, worst_val = max(independent.items(), key=lambda kv: kv[1])
    pub_worst = payload["summary"]["worst_day"]
    assert pub_worst["date"] == worst_date, (
        f"worst_day.date mismatch: published={pub_worst['date']} independent={worst_date}"
    )
    assert pub_worst["value_gbp"] == worst_val, (
        f"worst_day.value_gbp mismatch: published={pub_worst['value_gbp']} independent={worst_val}"
    )


def test_sanity_magnitudes():
    """Sanity-check known magnitudes against expected order of magnitude (±15%)."""
    independent = _independent_daily_import_value()

    # 2026-06-23: EMN-day context — expected ~£3.5m
    v_jun26 = independent["2026-06-23"]
    assert 3_500_000 * 0.85 <= v_jun26 <= 3_500_000 * 1.15, (
        f"2026-06-23: £{v_jun26:,.1f} is outside ±15% of £3.5m"
    )

    # 2022-12-12: high-price winter squeeze — expected ~£52m
    v_dec22 = independent["2022-12-12"]
    assert 52_000_000 * 0.85 <= v_dec22 <= 52_000_000 * 1.15, (
        f"2022-12-12: £{v_dec22:,.1f} is outside ±15% of £52m"
    )


# ---------------------------------------------------------------------------
# Homepage rolling-year RATE carpet — independent recompute (shares NO engine code)
# ---------------------------------------------------------------------------

def _independent_rate_cells() -> dict[tuple[str, str], int]:
    """Recompute the half-hourly import-spend rate (£/h) per (date, SP) from raw CSVs.

    rate = max(net_import, 0) × price; export half-hours floor to £0; rounded to whole £/h.
    Shares NO code with engine.import_cost.
    """
    price_idx: dict[tuple[str, str], float] = {}
    for path in sorted(glob.glob(PRICE_GLOB)):
        with open(path, newline="") as f:
            for row in csv.DictReader(f):
                price_idx[(row["settlement_date"], row["settlement_period"])] = float(
                    row["system_sell_price"]
                )

    cells: dict[tuple[str, str], int] = {}
    for path in sorted(glob.glob(FUELHH_GLOB)):
        with open(path, newline="") as f:
            reader = csv.DictReader(f)
            int_cols = [
                c for c in (reader.fieldnames or [])
                if c.upper().startswith("INT") and c not in ("INDO", "ITSDO")
            ]
            for row in reader:
                key = (row["settlement_date"], row["settlement_period"])
                if key not in price_idx:
                    continue
                sp = int(row["settlement_period"])
                if not (1 <= sp <= 48):
                    continue
                net_import = sum(
                    float(row[c]) if row.get(c) not in (None, "") else 0.0
                    for c in int_cols
                )
                rate = max(max(net_import, 0.0) * price_idx[key], 0.0)
                cells[key] = round(rate)
    return cells


def _rate_payload() -> dict:
    from engine import history, import_cost, system_price_history
    return import_cost.build_rate_payload(
        history.read_store(), system_price_history.read_store(), "test"
    )


def test_rate_carpet_cells_match_independent_recompute():
    """Published rate-carpet cells must exactly match an independent recompute for sample SPs."""
    cells = _independent_rate_cells()
    payload = _rate_payload()
    by_date = {d["date"]: d for d in payload["days"]}

    checked = 0
    for date, day in by_date.items():
        for sp_idx, published in enumerate(day["cf"]):
            if published is None:
                continue
            key = (date, str(sp_idx + 1))
            indep = cells.get(key)
            assert indep is not None, f"{date} SP{sp_idx + 1}: missing from independent recompute"
            assert published == indep, (
                f"{date} SP{sp_idx + 1}: published={published} != independent={indep}"
            )
            checked += 1
            if checked >= 2000:        # a generous sample across the whole window
                return
    assert checked > 0, "no rate-carpet cells checked"


def test_rate_cap_reaches_worst_cell():
    """The published cap must sit at or above the worst published cell (extreme not clipped)."""
    payload = _rate_payload()
    worst = max(c for d in payload["days"] for c in d["cf"] if c is not None)
    assert payload["cap_per_h"] >= worst
    assert payload["cap_per_h"] - worst < 500_000  # …and no more than one rounding step above it


# ---------------------------------------------------------------------------
# Homepage import capacity-factor carpet — independent recompute (shares NO engine code)
# ---------------------------------------------------------------------------

def _interconnector_caps() -> dict[str, int]:
    import json
    table = json.loads((ROOT / "data" / "interconnectors.json").read_text())
    return {code: link["capacity_mw"] for code, link in table["links"].items()}


def _independent_available(leg: str, mid: datetime, rated: int, notices: list[dict]) -> float:
    """Available MW for one cable at one instant from the raw REMIT store, written afresh: the lowest
    of the rated capacity and every non-dismissed notice covering the instant (its profile step if it
    has one, else its headline available figure). The store already keeps one revision per notice."""
    def ts(s):
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    best = float(rated)
    for n in notices:
        if n["leg"] != leg or n["status"] == "Dismissed":
            continue
        cap = None
        hit = [p[2] for p in n["profile"] if ts(p[0]) <= mid < ts(p[1])]
        if hit:
            cap = hit[0]
        elif ts(n["start"]) <= mid and (n["end"] is None or mid < ts(n["end"])):
            cap = n["available_mw"]
        if isinstance(cap, (int, float)) and cap >= 0:
            best = min(best, cap)
    return best


def _independent_import_cf(first_date: str) -> dict[tuple[str, str], float]:
    """Recompute import CF per (date, SP) from raw FUELHH + the raw REMIT store, from first_date on:
    max(net,0) / Σ available capacity of the INT legs reporting that half-hour, read at the
    half-hour's midpoint. Shares NO code with engine.import_cost or engine.remit.
    """
    import json
    caps = _interconnector_caps()
    notices = json.loads((HIST / "remit_interconnectors.json").read_text())["notices"]
    by_leg: dict[str, list[dict]] = {}
    for n in notices:
        by_leg.setdefault(n["leg"], []).append(n)
    cells: dict[tuple[str, str], float] = {}
    for path in sorted(glob.glob(FUELHH_GLOB)):
        if Path(path).stem.split("_")[1] < first_date[:4]:
            continue
        with open(path, newline="") as f:
            reader = csv.DictReader(f)
            int_cols = [c for c in (reader.fieldnames or [])
                        if c.upper().startswith("INT") and c not in ("INDO", "ITSDO")]
            for row in reader:
                sp = int(row["settlement_period"])
                if not (1 <= sp <= 48) or row["settlement_date"] < first_date:
                    continue
                mid = (datetime.fromisoformat(row["period_start_utc"].replace("Z", "+00:00"))
                       + timedelta(minutes=15))
                active = sum(_independent_available(c, mid, caps[c], by_leg.get(c, []))
                             for c in int_cols if c in caps and row.get(c) not in (None, ""))
                if active <= 0:
                    continue
                net = sum(float(row[c]) if row.get(c) not in (None, "") else 0.0 for c in int_cols)
                cells[(row["settlement_date"], str(sp))] = round(max(net, 0.0) / active, 4)
    return cells


def _power_payload() -> dict:
    from engine import derived, history
    return derived.import_power_payload(history.read_store(), "2026-12-06T00:00:00Z")


def test_interconnector_table_sums_to_published_total():
    import json
    table = json.loads((ROOT / "data" / "interconnectors.json").read_text())
    assert sum(l["capacity_mw"] for l in table["links"].values()) == table["total_capacity_mw"]


def test_import_cf_cells_match_independent_recompute():
    """Published import-CF cells must exactly match an independent recompute (available capacity
    from the raw REMIT store) for sample SPs. Samples the whole year, including the November IFA
    outage, not only the first days."""
    payload = _power_payload()
    indep = _independent_import_cf(payload["days"][0]["date"])
    checked = 0
    for day in payload["days"]:
        for sp_idx, published in enumerate(day["cf"]):
            if published is None:
                continue
            key = (day["date"], str(sp_idx + 1))
            assert key in indep, f"{key}: missing from independent recompute"
            assert published == indep[key], (
                f"{key}: published={published} != independent={indep[key]}"
            )
            checked += 1
    assert checked > 0, "no import-CF cells checked"


def test_import_cf_mid_november_2026_divides_by_ifas_declared_1000_mw():
    """13-22 Nov 2026: IFA ran flat near 1000 MW while its REMIT profile declared 1000 MW available,
    so the heatmap must not count IFA's full 2000 MW. A known half-hour checked by hand: 18 Nov SP 30
    (14:30 UTC), all ten cables reporting."""
    payload = _power_payload()
    day = next((d for d in payload["days"] if d["date"] == "2026-11-18"), None)
    if day is None:
        pytest.skip("18 Nov 2026 outside the rolling year")
    indep = _independent_import_cf("2026-11-18")
    assert day["cf"][29] == indep[("2026-11-18", "30")]
    full = sum(_interconnector_caps().values())
    row = next(r for r in csv.DictReader(open(HIST / "fuelhh_2026.csv"))
               if r["settlement_date"] == "2026-11-18" and r["settlement_period"] == "30")
    net = sum(float(row[c]) for c in _interconnector_caps())
    assert day["cf"][29] > round(net / full, 4)   # larger than the old full-capacity figure
