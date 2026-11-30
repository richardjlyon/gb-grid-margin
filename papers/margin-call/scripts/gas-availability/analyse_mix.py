"""What else was short on the notice days, and why 2026's summer had notices when earlier
summers with less gas available did not. Measured only.

Inputs: REMIT gas rebuild (data/raw/rebuild_20261129.pkl), Grid Margin's settled stores read
from GitHub main (git show; FUELHH, embedded), Elexon FUELHH 26-29 Nov 2026 (data/), notice days.
Run from papers/margin-call: PYTHONPATH=scripts/gas-availability uv run --with pandas python scripts/gas-availability/analyse_mix.py
"""
import io, subprocess
import numpy as np
import pandas as pd
from mix import window_mix
from notices import notice_windows

REPO = str(__import__("pathlib").Path(__file__).resolve().parents[4])   # the repository root
show = lambda p: pd.read_csv(f"{REPO}/{p}")
fuel = pd.concat([show(f"data/history/fuelhh_{y}.csv") for y in range(2019, 2027)] +
                 [pd.read_csv("data/fuelhh_2026-11-26_29.csv")], ignore_index=True)
fuel["period_start_utc"] = pd.to_datetime(fuel.period_start_utc, utc=True)
fuel = fuel.drop_duplicates("period_start_utc", keep="first")
emb = pd.concat([show(f"data/history/embedded_{y}.csv") for y in range(2019, 2027)], ignore_index=True)
emb["period_start_utc"] = pd.to_datetime(emb.period_start_utc, utc=True)

rb = pd.read_pickle("data/raw/rebuild_20261129.pkl")
idx = next(iter(rb.values())).index
cap = sum(np.where(d.inservice, d.attrs["cap"], 0) for d in rb.values())
out = sum(np.where(d.inservice, d.planned + d.extension + d.unplanned, 0) for d in rb.values())
gas_av = pd.Series((cap - out) / 1000, index=idx.tz_localize("UTC"), name="gas_avail_gw")

# ---- notice days: the full measured mix over each notice window
nd = pd.read_csv("data/notice_days.csv")
import json
W = json.load(open("data/warnings_all.json"))
n = notice_windows(W)
n["day"] = n.start.dt.tz_localize("UTC").dt.tz_convert("Europe/London").dt.date.astype(str)
win = n.groupby("day").agg(start=("start", "min"), end=("end", "max"))
rows = []
for _, r in nd.iterrows():
    s, e = win.loc[r.day, "start"], win.loc[r.day, "end"]
    m = window_mix(fuel, emb, s, e)
    rows.append(dict(day=r.day, kind=r.kind, shortfall_gw=r.shortfall_gw, gas_avail_gw=r.available_gw, **m,
                     gas_headroom_gw=round(r.available_gw - m["ccgt_gw"], 2)))
mx = pd.DataFrame(rows)
mx.to_csv("data/notice_days_mix.csv", index=False)

# ---- summers compared: weekday evening peak 17:00-20:00 UK, June to October
f = fuel.set_index("period_start_utc")
e = emb.set_index("period_start_utc")
ints = [c for c in f.columns if c.startswith("INT")]
df = pd.DataFrame({
    "gas_avail_gw": gas_av,
}).join(pd.DataFrame({
    "ccgt_gw": f.CCGT / 1000, "nuclear_gw": f.NUCLEAR / 1000, "biomass_gw": f.BIOMASS / 1000, "net_imports_gw": f[ints].sum(axis=1) / 1000,
    "tx_wind_gw": f.WIND / 1000, "demand_gw": f.INDO / 1000}), how="inner").join(
    pd.DataFrame({"emb_wind_gw": e.embedded_wind_mw / 1000, "solar_gw": e.embedded_solar_mw / 1000}), how="left")
df["wind_gw"] = df.tx_wind_gw + df.emb_wind_gw.fillna(0)
uk = df.index.tz_convert("Europe/London")
sel = (uk.hour >= 17) & (uk.hour < 20) & (uk.day_of_week < 5) & uk.month.isin([6, 7, 8, 9, 10])
s = df[sel]
yr = s.index.tz_convert("Europe/London").year
cols = ["gas_avail_gw", "ccgt_gw", "nuclear_gw", "biomass_gw", "wind_gw", "solar_gw", "net_imports_gw", "demand_gw"]
summ = s.groupby(yr)[cols].mean().round(2)
# calm evenings: transmission + embedded wind under 4 GW
calm = s[s.wind_gw < 4]
summ["calm_halfhours"] = calm.groupby(calm.index.tz_convert("Europe/London").year).size()
summ["calm_gas_avail_gw"] = calm.groupby(calm.index.tz_convert("Europe/London").year).gas_avail_gw.mean().round(2)
summ["calm_nuclear_gw"] = calm.groupby(calm.index.tz_convert("Europe/London").year).nuclear_gw.mean().round(2)
summ["calm_net_imports_gw"] = calm.groupby(calm.index.tz_convert("Europe/London").year).net_imports_gw.mean().round(2)
summ["calm_biomass_gw"] = calm.groupby(calm.index.tz_convert("Europe/London").year).biomass_gw.mean().round(2)
summ["calm_demand_gw"] = calm.groupby(calm.index.tz_convert("Europe/London").year).demand_gw.mean().round(2)
# an index, not a margin: declared gas available + nuclear and biomass output + net imports, minus demand
# (leaves out wind, solar, storage, hydro, OCGT and reserve requirements)
summ["calm_index_gw"] = (summ.calm_gas_avail_gw + summ.calm_nuclear_gw + summ.calm_biomass_gw + summ.calm_net_imports_gw - summ.calm_demand_gw).round(2)
summ.to_csv("data/summers_compared.csv")

pd.set_option("display.width", 250)
print("NOTICE DAYS: measured mix over the notice window (GW, mean)")
print(mx.to_string(index=False))
print("\nJUNE-OCTOBER weekday evenings 17:00-20:00 UK, by year (GW, mean)")
print(summ.to_string())
