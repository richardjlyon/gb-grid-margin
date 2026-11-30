"""NESO 1-second system frequency -> daily measures.

read_freq(path_or_buffer): Series of Hz indexed by naive UTC timestamps (NESO's early files
carry UK-local offsets, +0000/+0100; later ones none, taken as UTC).
daily_freq(series): one row per day (readings outside 45-55 Hz dropped as bad data): seconds of data,
bad readings, seconds below 49.8 and above 50.2 Hz, dips below 49.8 Hz (any length, and 10 s or more), spikes above 50.2 Hz, % of time outside 49.8-50.2 Hz,
excursions (runs outside 49.8-50.2 Hz lasting at least 10 s), seconds beyond the statutory
49.5-50.5 Hz, min, max and standard deviation.
"""
import numpy as np
import pandas as pd


def read_freq(src):
    df = pd.read_csv(src)
    # offsets (+0000, +0100 in summer) are converted to UTC; times without one are taken as UTC
    t = pd.to_datetime(df.dtm.astype(str), format="mixed", utc=True).dt.tz_localize(None)
    return pd.Series(df.f.to_numpy(dtype=float), index=t, name="f").sort_index()


def _runs(mask, min_len):
    m = np.asarray(mask, dtype=np.int8)
    if not len(m):
        return 0
    edges = np.diff(np.concatenate(([0], m, [0])))
    starts, ends = np.where(edges == 1)[0], np.where(edges == -1)[0]
    return int(((ends - starts) >= min_len).sum())


def daily_freq(s):
    rows = []
    for day, x in s.groupby(s.index.normalize()):
        raw = x.to_numpy()
        ok = (raw > 45) & (raw < 55)          # NESO files carry zeros and gaps (Porter, Dec 2024)
        v = raw[ok]
        if not len(v):
            continue
        low, high = v < 49.8, v > 50.2
        rows.append(dict(date=day, seconds=len(v), bad_readings=int((~ok).sum()),
                         pct_outside_49_8_50_2=round((low | high).mean() * 100, 4),
                         seconds_below_49_8=int(low.sum()), seconds_above_50_2=int(high.sum()),
                         dips_below_49_8=_runs(low, 1), dips_below_49_8_10s=_runs(low, 10),
                         spikes_above_50_2=_runs(high, 1),
                         excursions_10s=_runs(low, 10) + _runs(high, 10),
                         seconds_beyond_statutory=int(((v < 49.5) | (v > 50.5)).sum()),
                         f_min=v.min(), f_max=v.max(), f_std=round(v.std(), 5)))
    return pd.DataFrame(rows).set_index("date")
