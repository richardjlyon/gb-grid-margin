"""Fetch FUELHH and demand outturn (Elexon) for days after Grid Margin's store ends, in the
store's wide format. Usage: python fetch_recent_mix.py FROM TO OUT.csv"""
import json, sys, urllib.request
import pandas as pd

B = "https://data.elexon.co.uk/bmrs/api/v1"
a, b, out = sys.argv[1:4]
get = lambda u: json.load(urllib.request.urlopen(u, timeout=60))["data"]
f = pd.DataFrame(get(f"{B}/datasets/FUELHH?settlementDateFrom={a}&settlementDateTo={b}&format=json"))
w = f.pivot_table(index=["settlementDate", "settlementPeriod", "startTime"], columns="fuelType", values="generation").reset_index()
d = pd.DataFrame(get(f"{B}/demand/outturn?settlementDateFrom={a}&settlementDateTo={b}&format=json"))
d = d.rename(columns={"initialDemandOutturn": "INDO", "initialTransmissionSystemDemandOutturn": "ITSDO"})
w = w.merge(d[["settlementDate", "settlementPeriod", "INDO", "ITSDO"]], on=["settlementDate", "settlementPeriod"], how="left")
w = w.rename(columns={"settlementDate": "settlement_date", "settlementPeriod": "settlement_period", "startTime": "period_start_utc"})
w.to_csv(out, index=False)
print(len(w), "half-hours", w.columns.tolist())
