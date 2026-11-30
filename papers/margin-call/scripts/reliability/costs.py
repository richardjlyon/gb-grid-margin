"""The paper's yearly cost, volume and inertia figures, 2018-2026, from data/daily_layers.csv.

Balancing cost per MWh of demand in 2026 prices (ONS CPI D7BT: annual index; 2026 the mean of its published months,
not quarters), demand counted only on days with cost data; the constraint share of the bill; thermal constraint
volume; NESO's mean outturn inertia. Run from papers/margin-call: python3 scripts/reliability/costs.py"""
import csv
import re
from collections import defaultdict

YEARS = range(2018, 2027)
cpi, m26 = {}, []
for r in csv.reader(open("data/ons_cpi_d7bt.csv")):
    if len(r) == 2 and re.fullmatch(r"\d{4}", r[0]):
        cpi[int(r[0])] = float(r[1])
    elif len(r) == 2 and re.fullmatch(r"2026 [A-Z]{3}", r[0]):
        m26.append(float(r[1]))
cpi[2026] = sum(m26) / len(m26)

num = lambda x: float(x) if x not in ("", None) else 0.0
con, oth, dem, vol, inert, n = (defaultdict(float) for _ in range(6))
for r in csv.DictReader(open("data/daily_layers.csv")):
    y = int(r["date"][:4])
    if y not in YEARS:
        continue
    k = cpi[2026] / cpi[y]
    con[y] += num(r["bal_constraints"]) * k
    oth[y] += (num(r["bal_total"]) - num(r["bal_constraints"])) * k
    if num(r["bal_total"]):
        dem[y] += num(r["demand_mwh"])
    vol[y] += -num(r["cb_thermal_constraints_volume"])
    if r["inertia_mean"]:
        inert[y] += num(r["inertia_mean"]); n[y] += 1

print("year  £/MWh(2026 prices)  constraint share  thermal constraint TWh  mean inertia GVA.s")
for y in YEARS:
    print(f"{y}  {(con[y] + oth[y]) / dem[y]:8.2f}  {con[y] / (con[y] + oth[y]):10.0%}  {vol[y] / 1e6:14.1f}"
          f"  {inert[y] / n[y] if n[y] else float('nan'):14.0f}")
