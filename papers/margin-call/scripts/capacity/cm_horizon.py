"""How long Britain's CCGTs are contracted in the capacity market (NESO Capacity Market Register,
CMU file of 25 Nov 2026). For every CCGT unit holding an agreement for delivery year 2026/27 (Oct 2026 -
Sep 2027), the last delivery year any of its agreements covers. Terminated agreements left out.
Usage: python3 cm_horizon.py data/cm_register_cmu.csv"""
import csv, re, sys, collections

rows = list(csv.DictReader(open(sys.argv[1], encoding="utf-8-sig")))
units = collections.defaultdict(lambda: {"years": set(), "cap": 0.0, "derated": 0.0})
for x in rows:
    if x["CMU Technology"] != "Combined Cycle Gas Turbine (CCGT)":
        continue
    if not x["Capacity Agreement Awarded"].lower().startswith("y"):
        continue
    if x["Capacity Agreement has been Terminated"].lower().startswith("y"):
        continue
    ys = [int(a) for a, b in re.findall(r"(20\d\d)/(20\d\d)", x["Delivery Years for which Agreement Valid"])]
    if not ys:
        continue
    u = units[x["CM Unit Name"].strip()]
    u["years"].update(range(min(ys), max(ys) + 1))
    u["cap"] = max(u["cap"], float(x["Connection or DSR Capacity"] or 0))
    u["derated"] = max(u["derated"], float(x["De Rated Capacity"] or 0))
held = {k: v for k, v in units.items() if 2026 in v["years"]}
total = sum(v["cap"] for v in held.values())
by_last = collections.Counter()
for v in held.values():
    by_last[max(v["years"])] += v["cap"]
print(f"CCGT units contracted for 2026/27: {len(held)}, {total/1000:.1f} GW connection capacity")
cum = 0
for y in sorted(by_last):
    cum += by_last[y]
    print(f"  last contracted year {y}/{str(y+1)[2:]} (ends Sep {y+1}): {by_last[y]/1000:5.1f} GW   cumulative {cum/1000:5.1f} GW ({cum/total:.0%})")
for k, v in sorted(held.items(), key=lambda kv: max(kv[1]["years"])):
    if max(v["years"]) >= 2030:
        print("   ", k, f"{v['cap']:.0f} MW", f"to {max(v['years'])}/{str(max(v['years'])+1)[2:]}")

# The latest auction (2029-30, T-4): gas (CCGT) agreements awarded, by duration in years, by count and by
# connection capacity (the paper: 30 of the 34 gas agreements, 16.3 of 18.1 GW, were for one year)
dur_n, dur_mw = collections.Counter(), collections.Counter()
for x in rows:
    if (x["Auction Name"].startswith("2029-30 (T-4)") and x["CMU Technology"] == "Combined Cycle Gas Turbine (CCGT)"
            and x["Capacity Agreement Awarded"].lower().startswith("y")):
        d = x["Duration of Capacity Agreement Awarded"].strip()
        dur_n[d] += 1
        dur_mw[d] += float(x["Connection or DSR Capacity"] or 0)
print("2029-30 auction CCGT agreements by duration (count):", dict(dur_n))
print("by capacity MW:", {k: round(v) for k, v in dur_mw.items()})
