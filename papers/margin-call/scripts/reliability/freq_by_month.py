"""Dips below 49.8 Hz and spikes above 50.2 Hz per day, averaged by month, from data/freq_daily_v2.csv.
Writes data/freq_by_month.csv. Run from papers/margin-call: uv run --with pandas python scripts/reliability/freq_by_month.py"""
import pandas as pd

d = pd.read_csv("data/freq_daily_v2.csv", parse_dates=["date"])
m = d.groupby(d.date.dt.strftime("%Y-%m"))[["dips_below_49_8", "spikes_above_50_2"]].mean().round(2)
m.index.name = "date"
m.columns = ["dips_below_49.8_per_day", "spikes_above_50.2_per_day"]
m.to_csv("data/freq_by_month.csv")
