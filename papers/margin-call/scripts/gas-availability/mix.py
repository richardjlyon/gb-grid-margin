"""Measured generation mix over a window, from Grid Margin's settled stores
(data/history/fuelhh_*.csv and embedded_*.csv: Elexon FUELHH and NESO embedded estimates).

window_mix(fuel, emb, start, end): mean GW over half-hours starting in [start, end) (naive UTC).
"""
import pandas as pd

INT = ["INTELEC", "INTEW", "INTFR", "INTGRNL", "INTIFA2", "INTIRL", "INTNED", "INTNEM", "INTNSL", "INTVKL"]


def _win(df, start, end):
    t = pd.to_datetime(df.period_start_utc, utc=True).dt.tz_localize(None)
    return df[(t >= start) & (t < end)]


def window_mix(fuel, emb, start, end):
    f, e = _win(fuel, start, end), _win(emb, start, end)
    g = lambda x: round(float(x) / 1000, 3)
    ints = [c for c in INT if c in f]
    return dict(
        ccgt_gw=g(f.CCGT.mean()), nuclear_gw=g(f.NUCLEAR.mean()),
        net_imports_gw=g(f[ints].sum(axis=1).mean()),
        wind_gw=g(f.WIND.mean() + (e.embedded_wind_mw.mean() if len(e) else 0)),
        solar_gw=g(e.embedded_solar_mw.mean() if len(e) else 0),
        demand_gw=g(f.INDO.mean()),
    )
