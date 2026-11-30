"""Gas (CCGT) capacity declared available at the evening peak, 17:00-20:00 UK time, each day from 1 June 2026,
from the REMIT rebuild (rebuild.py output). Writes data/gas-available-evening-daily-2026.csv.
Run from papers/margin-call: uv run --with pandas python scripts/gas-availability/evening_daily.py data/raw/rebuild_20261129.pkl"""
import sys

import pandas as pd



def available_gw(rb, a, b):
    """Mean GW declared available over the half-hours in [a, b): the fleet's in-service capacity less every outage,
    summed per half-hour in GW, then averaged."""
    s = sum(w.inservice * (d.attrs["cap"] - w.planned - w.extension - w.unplanned)
            for d in rb.values() for w in [d[(d.index >= a) & (d.index < b)]])
    return (s / 1000).mean()


rb = pd.read_pickle(sys.argv[1])
end = max(d.index.max() for d in rb.values()).normalize()
rows = []
for day in pd.date_range("2026-06-01", end, freq="D", inclusive="left"):
    a, b = (pd.Timestamp(f"{day:%Y-%m-%d} {h}:00", tz="Europe/London").tz_convert("UTC").tz_localize(None) for h in (17, 20))
    rows.append({"date": f"{day:%Y-%m-%d}", "gas_available_gw_17_20": round(available_gw(rb, a, b), 2)})
pd.DataFrame(rows).to_csv("data/gas-available-evening-daily-2026.csv", index=False)
