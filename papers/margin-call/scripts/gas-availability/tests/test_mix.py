import pandas as pd
from mix import window_mix

T = pd.Timestamp


def test_window_mix_means_and_derived_columns():
    fuel = pd.DataFrame({
        "period_start_utc": pd.to_datetime(["2026-06-24T17:30:00Z", "2026-06-24T18:00:00Z", "2026-06-24T18:30:00Z"]),
        "CCGT": [15000, 16000, 17000], "NUCLEAR": [4000, 4000, 4000], "WIND": [2000, 3000, 9999],
        "INTFR": [1000, -500, 0], "INTNED": [500, 500, 0], "INDO": [30000, 31000, 0],
    })
    emb = pd.DataFrame({
        "period_start_utc": pd.to_datetime(["2026-06-24T18:00:00Z", "2026-06-24T18:30:00Z"]),
        "embedded_wind_mw": [400, 9999], "embedded_solar_mw": [1200, 9999],
    })
    # window 17:30-18:30 UTC: the first two half-hours only
    m = window_mix(fuel, emb, T("2026-06-24 17:30"), T("2026-06-24 18:30"))
    assert m["ccgt_gw"] == 15.5
    assert m["nuclear_gw"] == 4.0
    assert m["net_imports_gw"] == 0.75        # (1500 + 0) / 2
    assert m["wind_gw"] == 2.9                # transmission 2.5 + embedded 0.4 (only half-hour present)
    assert m["solar_gw"] == 1.2
    assert m["demand_gw"] == 30.5
