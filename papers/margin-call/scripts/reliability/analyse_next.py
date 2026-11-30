"""Next tests: costs in 2026 prices; before/after Ratcliffe's closure (30 Sep 2024) and NESO's
interconnector trading cap (20 May 2026); do margin-notice days coincide with frequency and cost strain?

Run from papers/margin-call: PYTHONPATH=scripts/gas-availability uv run --with pandas python scripts/reliability/analyse_next.py
"""
import csv, json, re
import pandas as pd
from notices import notice_windows  # from ../gas-availability (PYTHONPATH)

d = pd.read_csv("data/daily_layers.csv", parse_dates=["date"]).set_index("date")
f = pd.read_csv("data/freq_daily_v2.csv", parse_dates=["date"]).set_index("date")
f = f.rename(columns={"pct_outside_49_8_50_2": "pct_out", "excursions_10s": "exc"})
d = d.join(f[["pct_out", "exc", "f_std"]], how="left")
d["demand_mwh"] = d.demand_mwh.where((d.demand_mwh > 0) & (d.bal_total.fillna(0) != 0))   # demand only on days with cost data (some days net negative)

# ---- CPI (ONS D7BT): annual index; 2026 = mean of the months published
cpi = {}
m26 = []
for row in csv.reader(open("data/ons_cpi_d7bt.csv")):
    if len(row) == 2 and row[0][:4].isdigit():
        if len(row[0]) == 4:
            cpi[int(row[0])] = float(row[1])
        elif re.fullmatch(r"2026 [A-Z]{3}", row[0]):   # months only, not quarters
            m26.append(float(row[1]))
cpi[2026] = sum(m26) / len(m26)
real = d.index.year.map(lambda y: cpi[2026] / cpi[y])
d["bal_real"] = d.bal_total * real
y = d.index.year
t = pd.DataFrame({"balancing_£bn_nominal": (d.bal_total.groupby(y).sum() / 1e9).round(2),
                  "balancing_£bn_2026_prices": (d.bal_real.groupby(y).sum() / 1e9).round(2),
                  "£/MWh_2026_prices": (d.bal_real.groupby(y).sum() / d.demand_mwh.groupby(y).sum()).round(2)})
print("COSTS IN 2026 PRICES (ONS CPI D7BT; 2026 = mean of Jan-Oct index)")
print(t.to_string())


def window(a, b):
    w = d[(d.index >= a) & (d.index < b)]
    return dict(days=len(w), inertia_mean=round(w.inertia_mean.mean(), 1),
                days_inertia_min_below_120=int((w.inertia_min < 120).sum()),
                f_std_mHz=round(w.f_std.median() * 1000, 1), excursions_per_100_days=round(w.exc.sum() / w.exc.count() * 100, 1),
                pct_time_outside=round(w.pct_out.mean(), 3),
                bal_gbp_per_MWh_2026=round(w.bal_real.sum() / w.demand_mwh.sum(), 2),
                thermal_TWh=round(-w.cb_thermal_constraints_volume.sum() / 1e6, 2),
                inertia_actions_GWh=round(w.cb_increasing_system_inertia_volume.sum() / 1e3, 0),
                voltage_actions_GWh=round(w.cb_voltage_constraints_volume.sum() / 1e3, 0))


print("\nRATCLIFFE (last coal station) closed 30 Sep 2024: 12 months before vs after")
print(pd.DataFrame({"Oct 2023-Sep 2024": window("2023-10-01", "2024-10-01"),
                    "Oct 2024-Sep 2025": window("2024-10-01", "2025-10-01")}).to_string())

print("\nNESO INTERCONNECTOR TRADING CAP from 20 May 2026: same dates a year apart")
print(pd.DataFrame({"20 May-28 Nov 2025": window("2025-05-20", "2025-11-29"),
                    "20 May-28 Nov 2026": window("2026-05-20", "2026-11-29")}).to_string())

# ---- coincidence: margin-notice days in 2026 against other days June-November 2026
W = json.load(open("data/warnings_all.json"))
n = notice_windows(W)
nd = set(n.start.dt.tz_localize("UTC").dt.tz_convert("Europe/London").dt.normalize().dt.tz_localize(None))
s = d[(d.index >= "2026-06-01") & (d.index < "2026-11-29")].copy()
s["notice"] = s.index.isin(nd)
cols = ["inertia_mean", "f_std", "exc", "pct_out", "bal_real", "cb_thermal_constraints_volume"]
print("\nNOTICE DAYS vs OTHER DAYS, Jun-Nov 2026 (medians; inertia data end 26 Jul)")
print(s.groupby("notice")[cols].median().round(3).to_string())
print("notice days:", sorted(str(x.date()) for x in s.index[s.notice]))
