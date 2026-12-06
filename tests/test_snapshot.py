from engine import snapshot
from engine.grid_engine import compute_verdict
from engine.models import NameplateSeries

# A synthetic half-hour: transmission wind 2000, gas 9000, nuclear 3000, biomass 1000,
# net imports = INTFR 1000 + INTNED 500 = 1500; embedded solar 4000, embedded wind 800.
FUELHH = {"settlement_date": "2026-06-24", "settlement_period": 24,
          "period_start_utc": "2026-06-24T10:30:00Z",
          "WIND": 2000, "CCGT": 9000, "OCGT": 0, "NUCLEAR": 3000, "BIOMASS": 1000,
          "NPSHYD": 100, "OTHER": 200, "PS": -500, "COAL": 0, "OIL": 0,
          "INTFR": 1000, "INTNED": 500}
EMB = {"settlement_date": "2026-06-24", "settlement_period": 24,
       "period_start_utc": "2026-06-24T10:30:00Z",
       "embedded_solar_mw": 4000, "embedded_wind_mw": 800,
       "embedded_solar_capacity_mw": 16000}
NS = NameplateSeries.model_validate_json(open("data/nameplate_series.json").read())
CAPS = {"INTFR": 2000, "INTNED": 1000}  # both legs reporting -> active cap 3000

def test_frame_matches_compute_verdict():
    mix = {c: (FUELHH.get(c) or 0) for c in __import__("engine.reliability", fromlist=["_MIX_COLUMNS"])._MIX_COLUMNS}
    v = compute_verdict(mix, {"solar_mw": 4000, "wind_mw": 800, "time": EMB["period_start_utc"]})
    f = snapshot.extract_frame(FUELHH, EMB, NS, CAPS, price=77.0)
    assert f["firm_mw"] == v["firm_mw"]
    assert f["notfirm_mw"] == v["notfirm_mw"]
    assert f["demand_mw"] == v["national_demand_mw"]
    assert f["net_import_mw"] == 1500
    assert f["firm_pct"] == v["firm_pct"]
    # import CF = max(1500,0)/3000 = 0.5 -> 50.0%
    assert f["import_cf_pct"] == 50.0
    assert f["price_gbp_mwh"] == 77.0
    assert f["t"] == "2026-06-24T10:30:00Z" and f["sp"] == 24


import json
from engine import history, embedded_history, system_price_history, derived

def _stores():
    return (history.read_store(), embedded_history.read_store(),
            system_price_history.read_store(),
            derived.load_nameplate_series(),
            {c: l["capacity_mw"] for c, l in json.load(open("data/interconnectors.json"))["links"].items()})

def test_series_real_anchors_8jan2025():
    fh, emb, pr, ns, caps = _stores()
    frames = snapshot.extract_series("2025-01-08", "2025-01-08",
                                     fuelhh_rows=fh, embedded_rows=emb, price_rows=pr, ns=ns, caps=caps)
    assert len(frames) == 48
    by_sp = {f["sp"]: f for f in frames}
    assert by_sp[31]["price_gbp_mwh"] == 2900.0
    assert by_sp[37]["net_import_mw"] == 6014
    assert frames == sorted(frames, key=lambda f: f["t"])


class _IfaHalf:
    def leg_mw(self, leg, t, rated):
        return 1000 if leg == "INTFR" else rated


def test_frame_import_cf_divides_by_available_capacity():
    # IFA declared at 1000 MW: available 1000 + 1000 = 2000; net 1500 -> 75.0%, not 50.0%.
    f = snapshot.extract_frame(FUELHH, EMB, NS, CAPS, price=77.0, avail=_IfaHalf())
    assert f["import_cf_pct"] == 75.0
