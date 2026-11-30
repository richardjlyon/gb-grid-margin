"""Evenings on which the planned flow across a main boundary exceeded its limit by more than 4,000 MW, counted
1 October to 27 November each year, from data/daily.csv (constraint_excess_eve: the largest excess of NESO's
day-ahead boundary flow over its limit, 16:00-20:00, MW). Run from papers/margin-call."""
import csv
from collections import Counter

c = Counter()
for r in csv.DictReader(open("data/daily.csv")):
    md = r["date"][5:]
    if "10-01" <= md <= "11-27" and r["constraint_excess_eve"] and float(r["constraint_excess_eve"]) > 4000:
        c[r["date"][:4]] += 1
for y in sorted({r["date"][:4] for r in csv.DictReader(open("data/daily.csv"))}):
    print(y, c[y])
