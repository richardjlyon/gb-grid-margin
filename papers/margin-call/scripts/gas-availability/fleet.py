"""Fleet-level checks of Porter's autumn findings, plus a pilot of the follow-on analysis:
CCGT availability on winter evening peaks and on Electricity Margin Notice days."""
import sys, json
import numpy as np, pandas as pd

out = pd.read_pickle(sys.argv[1])
cap = sum(d.attrs["cap"] for d in out.values())
idx = next(iter(out.values())).index
def fleet(col_fn):
    num = sum(np.where(d.inservice, col_fn(d), 0) for d in out.values())
    den = sum(np.where(d.inservice, d.attrs["cap"], 0) for d in out.values())
    return pd.Series(num, idx), pd.Series(den, idx)

pe_n, den = fleet(lambda d: d.planned + d.extension)
ex_n, _ = fleet(lambda d: d.extension)
all_n, _ = fleet(lambda d: d.planned + d.extension + d.unplanned)
f = pd.DataFrame({"pe": pe_n, "ext": ex_n, "all": all_n, "den": den})
m = f.groupby([f.index.year, f.index.month]).sum()
share = lambda c: (m[c] / m.den * 100).round(1)
print("September, % of fleet out:   planned+ext / extension / all")
for y in range(2018, 2027):
    print(y, share("pe").get((y, 9)), share("ext").get((y, 9)), share("all").get((y, 9)))
print("October 2026 all:", share("all").get((2026, 10)))
sep26 = f.loc["2026-09"]
print("worst day Sept 2026 GW out (daily mean):", round(sep26["all"].resample("D").mean().max() / 1000, 1))
print("Planned+ext share of year:", {y: share_y for y, share_y in
      ((y, round(f.loc[str(y), "pe"].sum() / f.loc[str(y), "den"].sum() * 100, 1)) for y in range(2018, 2027))})

# ---- pilot: winter weekday evening peak (17:00-19:00 UK, Nov-Feb) availability
avail_gw = (f.den - f["all"]) / 1000
local = avail_gw.tz_localize("UTC").tz_convert("Europe/London")
peak = local[(local.index.month.isin([11, 12, 1, 2])) & (local.index.weekday < 5) &
             (local.index.hour >= 17) & (local.index.hour < 19)]
wy = np.where(peak.index.month >= 11, peak.index.year, peak.index.year - 1)
den_l = (f.den / 1000).tz_localize("UTC").tz_convert("Europe/London").reindex(peak.index)
print("\nWinter weekday 17-19h: mean available CCGT GW / share of in-service capacity / worst half-hour GW")
for w in sorted(set(wy)):
    s = peak[wy == w]; d = den_l[wy == w]
    if w < 2018: continue
    print(f"{w}/{str(w+1)[2:]}  {s.mean():5.1f} GW  {(s/d).mean()*100:5.1f}%  min {s.min():5.1f} GW")

# EMN / CM notice days
notes = json.load(open(sys.argv[2]))
days = sorted({x["publishTime"][:10] for x in notes
               if x["warningType"] in ("ELECTRICITY MARGIN NOTICE", "CAPACITY MARKET NOTICE")
               and "CANCEL" not in x["warningText"][:300].upper()})
print("\nMargin / CM notice days: available CCGT GW 16:00-20:00 UK (mean) and % of capacity")
for dday in days:
    s = local[dday]
    s = s[(s.index.hour >= 16) & (s.index.hour < 20)]
    if len(s):
        d = den_l.reindex(s.index) if False else (f.den / 1000).tz_localize("UTC").tz_convert("Europe/London").reindex(s.index)
        print(dday, f"{s.mean():5.1f} GW  {(s/d).mean()*100:5.1f}%")
