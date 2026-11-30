"""Compare the rebuild with Porter's published station figures."""
import sys
import numpy as np, pandas as pd

out = pd.read_pickle(sys.argv[1])
# Porter's figures: mean avail 2018-25, avail 2026 YTD, unplanned % 2018-25, extensions % of plan
P = {
 "Connah's Quay": (75.3, 85.2, 7.7, 49.1), "Cottam": (81.4, 57.0, 5.5, 28.3),
 "Didcot B": (72.4, 58.1, 10.1, 59.5), "Enfield": (69.8, 57.0, 5.3, 110.7),
 "Keadby 1": (74.0, 72.6, 3.8, 15.4), "King's Lynn": (67.7, 36.4, 14.2, 84.1),
 "Little Barford": (64.7, 57.4, 7.5, 107.5), "Medway": (71.9, 5.6, 9.4, 15.0),
 "Rocksavage": (76.7, 87.4, 9.1, 18.1), "Rye House": (82.9, 68.1, 2.7, 23.4),
 "South Humber Bank 1": (86.3, np.nan, 3.8, 0.8), "South Humber Bank 2": (79.9, 71.9, 9.8, 27.6),
 "Sutton Bridge": (62.6, 73.3, 15.1, 45.2), "Coryton": (72.3, 58.7, 10.6, 17.6),
 "Damhead Creek": (74.3, 31.2, 6.9, 18.4), "Great Yarmouth": (66.9, 19.0, 13.4, 57.3),
 "Marchwood": (90.4, 93.4, 2.5, np.nan), "Peterhead": (82.6, 92.0, 3.6, 10.2),
 "Saltend": (88.7, 72.8, 5.8, 23.2), "Seabank": (90.5, 91.5, 2.8, 39.1),
 "Shoreham": (71.3, 66.5, 17.8, 10.6), "Spalding": (87.6, 89.9, 3.0, 22.8),
 "Immingham CHP": (82.1, 78.2, 5.7, 13.0), "Carrington": (86.6, 72.0, 4.1, 3.7),
 "Grain": (79.7, 86.2, 4.0, 44.2), "Keadby 2": (62.9, 66.0, 7.8, 11.6),
 "Langage": (68.2, 46.3, 11.4, 46.2), "Pembroke": (85.8, 80.2, 6.4, 25.7),
 "Severn": (85.4, 91.1, 1.6, 14.2), "Staythorpe C": (83.3, 88.0, 5.0, 51.7),
 "West Burton B": (85.1, 81.2, 6.3, 12.6),
}
rows = []
annual = {}
for st, d in out.items():
    cap = d.attrs["cap"]
    d = d[d.inservice]
    tot = d.planned + d.extension + d.unplanned
    yr = d.index.year
    ann = (1 - tot.groupby(yr).sum() / (cap * tot.groupby(yr).size()))
    annual[st] = ann
    a1825 = ann.loc[2018:2025]
    a1825 = a1825[d.groupby(yr).size().loc[2018:2025] > 17520 * 0.5]  # years mostly in service
    s = d[(yr >= 2018) & (yr <= 2025)]
    unpl = s.unplanned.sum() / (cap * len(s)) * 100
    extr = s.extension.sum() / s.planned.sum() * 100 if s.planned.sum() else np.nan
    a26 = ann.get(2026, np.nan) * 100
    rows.append(dict(station=st, mean_1825=a1825.mean() * 100, porter_1825=P[st][0],
                     y2026=a26, porter_2026=P[st][1], unpl=unpl, porter_unpl=P[st][2],
                     ext=extr, porter_ext=P[st][3]))
r = pd.DataFrame(rows).set_index("station").round(1)
r["d_1825"] = (r.mean_1825 - r.porter_1825).round(1)
r["d_2026"] = (r.y2026 - r.porter_2026).round(1)
pd.set_option("display.width", 200)
print(r.to_string())
print("\nMEDIANS            mine   Porter")
for a, b in [("mean_1825", "porter_1825"), ("y2026", "porter_2026"), ("unpl", "porter_unpl"), ("ext", "porter_ext")]:
    print(f"{a:12s} {r[a].median():8.1f} {r[b].median():8.1f}")
print("\nstations within 3 points (2018-25):", int((r.d_1825.abs() <= 3).sum()), "of", r.d_1825.notna().sum())
print("stations within 3 points (2026):", int((r.d_2026.abs() <= 3).sum()), "of", r.d_2026.notna().sum())
print("correlation 2018-25:", round(r.mean_1825.corr(r.porter_1825), 3), " 2026:", round(r.y2026.corr(r.porter_2026), 3))
r.to_csv(sys.argv[2])
pd.DataFrame(annual).to_csv(sys.argv[3])
