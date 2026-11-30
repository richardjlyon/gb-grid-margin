"""Gas (CCGT) fleet availability on NESO's margin-notice days, against the evening peak in
normal times. Inputs: the REMIT rebuild to 29 Nov 2026, the warnings record and daily table
from the 28 Nov margin-notice analysis. Outputs CSVs in data/ and prints the findings.

Run from papers/margin-call: PYTHONPATH=scripts/gas-availability uv run --with pandas python scripts/gas-availability/analyse.py
"""
import json
import numpy as np
import pandas as pd
from notices import notice_windows
from stress import fleet_out

M28 = "data"
rb = pd.read_pickle("data/raw/rebuild_20261129.pkl")
warn = json.load(open(f"{M28}/warnings_all.json"))
daily = pd.read_csv(f"{M28}/daily.csv", parse_dates=["date"]).set_index("date")

# ---- 1. one row per notice day: union of windows, largest shortfall in any issue
n = notice_windows(warn)
n["day"] = (n.start.dt.tz_localize("UTC").dt.tz_convert("Europe/London")).dt.date
days = n.groupby("day").agg(start=("start", "min"), end=("end", "max"),
                            shortfall_mw=("shortfall_mw", "max"), excluded_mw=("excluded_mw", "max"),
                            issues=("published", "size"))
rows = []
for day, r in days.iterrows():
    f = fleet_out(rb, r.start, r.end)
    d = daily.loc[pd.Timestamp(day)] if pd.Timestamp(day) in daily.index else None
    rows.append(dict(day=day, window_uk=f"{pd.Timestamp(r.start).tz_localize('UTC').tz_convert('Europe/London'):%H:%M}"
                     f"-{pd.Timestamp(r.end).tz_localize('UTC').tz_convert('Europe/London'):%H:%M}",
                     shortfall_gw=r.shortfall_mw / 1000, excluded_gw=r.excluded_mw / 1000, **f,
                     wind_eve_gw=None if d is None else round(d.wind_eve / 1000, 1),
                     peak_demand_gw=None if d is None else round(d.peak_demand / 1000, 1)))
nd = pd.DataFrame(rows)
nd["kind"] = np.where(nd.wind_eve_gw > 8, "high wind, Scottish bottleneck", "low wind, tight margin")
nd["gas_out_gw"] = (nd.planned_gw + nd.overrun_gw + nd.breakdown_gw).round(2)
nd.to_csv("data/notice_days.csv", index=False)

# ---- 2. the same measure at the weekday evening peak (17:00-20:00 UK), every day since 2018
idx = next(iter(rb.values())).index
uk = idx.tz_localize("UTC").tz_convert("Europe/London")
sel = (uk.hour >= 17) & (uk.hour < 20) & (uk.dayofweek < 5) & (uk.year >= 2018)
cap = sum(np.where(d.inservice, d.attrs["cap"], 0) for d in rb.values())
out = {k: sum(np.where(d.inservice, d[k], 0) for d in rb.values()) for k in ("planned", "extension", "unplanned")}
pk = pd.DataFrame({"cap": cap, **out}, index=uk)[sel]
pk["avail_pct"] = (1 - (pk.planned + pk.extension + pk.unplanned) / pk.cap) * 100
monthly = pk.groupby([pk.index.year, pk.index.month]).agg(
    avail_pct=("avail_pct", "mean"), planned_gw=("planned", "mean"), overrun_gw=("extension", "mean"),
    breakdown_gw=("unplanned", "mean"), cap_gw=("cap", "mean"))
for c in ["planned_gw", "overrun_gw", "breakdown_gw", "cap_gw"]:
    monthly[c] = monthly[c] / 1000
monthly.index.names = ["year", "month"]
monthly.round(2).to_csv("data/evening_peak_monthly.csv")

# ---- 3. print findings
pd.set_option("display.width", 220)
print("NOTICE DAYS (May 2023 - Nov 2026): gas fleet over the notice window, GW (mean)")
print(nd[["day", "window_uk", "kind", "shortfall_gw", "capacity_gw", "available_gw", "available_pct",
          "planned_gw", "overrun_gw", "breakdown_gw", "se_out_gw", "wind_eve_gw", "peak_demand_gw"]].to_string(index=False))
lw = nd[nd.kind.str.startswith("low")]
print(f"\nLow-wind notice days: {len(lw)}; gas available {lw.available_pct.min()}-{lw.available_pct.max()}%;"
      f" gas out {lw.gas_out_gw.min()}-{lw.gas_out_gw.max()} GW; shortfall {lw.shortfall_gw.min()}-{lw.shortfall_gw.max()} GW")
print("  days where overruns alone exceeded the shortfall:", int((lw.overrun_gw >= lw.shortfall_gw).sum()), "of", len(lw))
print("  days where breakdowns alone exceeded the shortfall:", int((lw.breakdown_gw >= lw.shortfall_gw).sum()), "of", len(lw))
print("  days where planned maintenance alone exceeded the shortfall:", int((lw.planned_gw >= lw.shortfall_gw).sum()), "of", len(lw))

print("\nWEEKDAY EVENING PEAK (17-20h UK) gas availability %, by month")
tab = monthly.avail_pct.unstack("month").round(1)
print(tab.to_string())
win = pk[pk.index.month.isin([12, 1, 2])].avail_pct
sa = pk[pk.index.month.isin([6, 7, 8, 9, 10])]
print("\nDec-Feb mean %:", round(win.mean(), 1), " Jun-Oct mean %:", round(sa.avail_pct.mean(), 1))
for y in range(2018, 2027):
    s = sa[sa.index.year == y]
    print(f"  Jun-Oct {y}: {s.avail_pct.mean():.1f}%  ({(s.cap - (s.planned + s.extension + s.unplanned)).mean()/1000:.1f} GW available of {s.cap.mean()/1000:.1f})")

# percentile of each notice day's availability among Jun-Oct 2026 weekday evenings
s26 = sa[sa.index.year == 2026].avail_pct
for _, r in lw.iterrows():
    if pd.Timestamp(r.day).year == 2026:
        print(f"  {r.day}: {r.available_pct}% -> lower than {(s26 > r.available_pct).mean()*100:.0f}% of Jun-Oct 2026 weekday evening half-hours")

# stations out on the low-wind notice days
print("\nSTATIONS OUT on low-wind notice days (GW mean over window: planned/overrun/breakdown)")
for _, r in lw.iterrows():
    d0 = days.loc[r.day]
    parts = []
    for st, d in rb.items():
        w = d[(d.index >= d0.start) & (d.index < d0.end) & d.inservice]
        if len(w):
            p, e, u = w.planned.mean(), w.extension.mean(), w.unplanned.mean()
            if p + e + u >= 200:
                lab = max((("planned", p), ("overrun", e), ("breakdown", u)), key=lambda x: x[1])[0]
                parts.append(f"{st} {(p+e+u)/1000:.2f} {lab}")
    print(f"  {r.day}: " + "; ".join(sorted(parts, key=lambda x: -float(x.split()[-2]))))
