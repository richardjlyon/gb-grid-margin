"""Unit by unit on each low-wind notice day: out, running, or declared available but idle
(and if idle, whether it had run in the previous six days). Measured from REMIT (declared
availability, Porter's rules) and Elexon physical notifications (what each unit planned to generate).

Run from this folder: PYTHONPATH=scripts/gas-availability uv run --with pandas python scripts/gas-availability/analyse_units.py
"""
import json
import numpy as np
import pandas as pd
from rebuild import STATIONS, unit_segments
from notices import notice_windows
from units import pn_mean, ran, classify

CUT = pd.Timestamp("2026-11-29 23:59")
ALIAS = {"T_RYHPS-1": ["48W00000RYHPS-1J"], "T_DAMC-1": ["48W000000DAMC-1M"], "E_SHOS-1": ["48W000000SHOS-1N"],
         "T_MRWD-1": ["MRWD-1", "MWRD-1", "MRWD"], "T_CARR-1": ["CARR-1"], "T_CARR-2": ["CARR-2"],
         "T_SCCL-1": ["SCCL-1"], "T_SCCL-2": ["SCCL-2"], "T_SCCL-3": ["SCCL-3"],
         "T_WBURB-1": ["WBURB-1"], "T_WBURB-2": ["WBURB-2"], "T_WBURB-3": ["WBURB-3"], "T_SHBA-1": ["T_SHB-A1"]}
unit_info = {u: (st, cap) for st, (_, us, _, _) in STATIONS.items() for u, cap in us.items() if u.startswith(("T_", "E_")) and u != "T_SHB-A1"}  # T_SHB-A1: old alias of T_SHBA-1

remit = pd.read_json("data/raw/remit_gas_all.jsonl", lines=True)
for c in ["publishTime", "eventStartTime", "eventEndTime"]:
    remit[c] = pd.to_datetime(remit[c], utc=True).dt.tz_localize(None)
remit = remit[remit.eventEndTime >= "2024-12-01"]
pn = pd.read_json("data/raw/pn_notice_weeks.jsonl", lines=True)

W = json.load(open("data/warnings_all.json"))
n = notice_windows(W)
n["day"] = n.start.dt.tz_localize("UTC").dt.tz_convert("Europe/London").dt.date.astype(str)
win = n.groupby("day").agg(start=("start", "min"), end=("end", "max"))
DAYS = sorted(pn.notice_day.astype(str).unique())


def unavailable_mean(unit, cap, start, end):
    rows = remit[remit.assetId.isin([unit] + ALIAS.get(unit, []))]
    grid = pd.date_range(start, end, freq="30min", inclusive="left")
    u = np.zeros(len(grid))
    for a, b, m, k in unit_segments(rows, cap, CUT):
        u = np.maximum(u, np.where((grid >= a) & (grid < b), m, 0))
    return float(np.minimum(u, cap).mean())


recs = []
for day in DAYS:
    s, e = win.loc[day, "start"], win.loc[day, "end"]
    for unit, (st, cap) in unit_info.items():
        rows = pn[(pn.bmUnit == unit) & (pn.notice_day.astype(str) == day)]
        if "error" in rows and rows.get("error", pd.Series(dtype=bool)).fillna(False).any():
            continue
        avail = cap - unavailable_mean(unit, cap, s, e)
        run_mw = pn_mean(rows, s, e)
        before = ran(rows, s - pd.Timedelta(days=6), s)
        recs.append(dict(day=day, station=st, unit=unit, cap_mw=cap, avail_mw=round(avail), pn_mw=round(run_mw),
                         ran_previous_6_days=before, state=classify(avail, cap, run_mw, before)))
u = pd.DataFrame(recs)
u.to_csv("data/notice_days_units.csv", index=False)

pd.set_option("display.width", 220)
# idle capacity counted as the declared available MW of idle units
u["idle_avail_gw"] = np.where(u.state.str.startswith("idle"), u.avail_mw, 0) / 1000
t = u.pivot_table(index="day", columns="state", values="avail_mw", aggfunc="sum").fillna(0) / 1000
t["declared_out_gw"] = (u.cap_mw - u.avail_mw).groupby(u.day).sum() / 1000
t["running_pn_gw"] = u.pn_mw.groupby(u.day).sum() / 1000
t["units_idle_no_run_6d"] = u[u.state == "idle, no run in previous 6 days"].groupby("day").size()
print("GW of declared-available capacity by unit state; declared_out = capacity declared unavailable; running_pn = notified output of all units")
print(t.round(2).to_string())
print()
for day in DAYS:
    x = u[(u.day == day) & u.state.str.startswith("idle")].sort_values("avail_mw", ascending=False)
    print(day, "idle:", "; ".join(f"{r.unit} {r.avail_mw} MW{' (cold)' if not r.ran_previous_6_days else ''}" for r in x.itertuples()))
