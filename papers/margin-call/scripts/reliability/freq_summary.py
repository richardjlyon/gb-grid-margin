"""Frequency by year and by winter, lows and highs separately (after Porter, Watt-Logic, Dec 2024:
upper breaches falling, lower breaches rising). Input: freq_daily_v2.csv.
Run from this folder: uv run --with pandas python scripts/reliability/freq_summary.py data/freq_daily_v2.csv
"""
import sys
import pandas as pd

f = pd.read_csv(sys.argv[1], parse_dates=["date"])
cols = ["seconds", "bad_readings", "seconds_below_49_8", "seconds_above_50_2", "dips_below_49_8",
        "dips_below_49_8_10s", "spikes_above_50_2", "seconds_beyond_statutory"]
d = f.groupby("date")[cols].sum()            # days split across monthly files are rejoined
d = d[d.seconds > 80000]                     # near-complete days only
d["f_min"] = f.groupby("date").f_min.min()


def table(g):
    n = g.size()
    hrs = lambda c: (g[c].sum() / 3600).round(1)
    return pd.DataFrame({
        "days": n,
        "bad_readings_per_day": (g.bad_readings.sum() / n).round(0),
        "hours_below_49.8": hrs("seconds_below_49_8"),
        "hours_above_50.2": hrs("seconds_above_50_2"),
        "dips_below_49.8_per_100d": (g.dips_below_49_8.sum() / n * 100).round(0),
        "dips_10s+_per_100d": (g.dips_below_49_8_10s.sum() / n * 100).round(0),
        "spikes_above_50.2_per_100d": (g.spikes_above_50_2.sum() / n * 100).round(0),
        "days_with_a_dip_below_49.8_%": (g.dips_below_49_8.apply(lambda s: (s > 0).mean()) * 100).round(0),
        "lowest_Hz": g.f_min.min(),
    })


pd.set_option("display.width", 250)
print("BY CALENDAR YEAR (2026 to 31 Oct)")
t = table(d.groupby(d.index.year))
print(t.to_string())
w = d[d.index.month.isin([11, 12, 1, 2])]
season = w.index.year.where(w.index.month >= 11, w.index.year - 1)
print("\nBY WINTER, November to February (as Porter)")
tw = table(w.groupby(season))
tw.index = [f"{y}/{str(y + 1)[2:]}" for y in tw.index]
print(tw.to_string())
t.to_csv("data/freq_by_year.csv"); tw.to_csv("data/freq_by_winter.csv")
