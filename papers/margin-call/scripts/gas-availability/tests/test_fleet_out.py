import pandas as pd
from stress import fleet_out

T = pd.Timestamp


def station(cap, planned, ext, unpl, inservice=True, region="SE"):
    idx = pd.date_range("2026-06-24 17:00", periods=4, freq="30min")
    d = pd.DataFrame({"planned": planned, "extension": ext, "unplanned": unpl, "inservice": inservice}, index=idx)
    d.attrs = dict(cap=cap, decade="1990s", region=region)
    return d


def test_mean_gw_out_by_kind_over_the_window():
    rb = {
        # 18:00-19:00 window = the last two half-hours
        "A": station(1000, [0, 0, 400, 400], [0, 0, 0, 200], [0, 0, 0, 0]),
        "B": station(500, [0, 0, 0, 0], [0, 0, 0, 0], [500, 500, 0, 500], region="N"),
    }
    r = fleet_out(rb, T("2026-06-24 18:00"), T("2026-06-24 19:00"))
    assert r["capacity_gw"] == 1.5
    assert r["planned_gw"] == 0.4
    assert r["overrun_gw"] == 0.1
    assert r["breakdown_gw"] == 0.25
    assert r["available_gw"] == 0.75
    assert r["available_pct"] == 50.0
    assert r["se_out_gw"] == 0.5


def test_station_out_of_service_drops_from_capacity():
    rb = {"A": station(1000, [0] * 4, [0] * 4, [0] * 4),
          "B": station(500, [500] * 4, [0] * 4, [0] * 4, inservice=False)}
    r = fleet_out(rb, T("2026-06-24 17:00"), T("2026-06-24 19:00"))
    assert r["capacity_gw"] == 1.0 and r["available_pct"] == 100.0
