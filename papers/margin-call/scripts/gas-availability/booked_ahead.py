"""Gas (CCGT) maintenance booked a year ahead: planned outages of the 31 stations as notified in REMIT by 29 November
of the year before (every revision read as declared then, by rebuild.py's rules), averaged over June, GW.
Before any overruns, breakdowns or later notices. The paper: 9.2 (June 2025), 7.9 (June 2026), 12.3 (June 2027).
Run from papers/margin-call: uv run --with pandas python scripts/gas-availability/booked_ahead.py data/raw/remit_gas_all.jsonl"""
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, "scripts/gas-availability")
from rebuild import STATIONS, unit_segments  # noqa: E402

df = pd.read_json(sys.argv[1], lines=True)
for c in ["publishTime", "eventStartTime", "eventEndTime"]:
    df[c] = pd.to_datetime(df[c], utc=True).dt.tz_localize(None)

for year in (2025, 2026, 2027):
    cutoff = pd.Timestamp(f"{year - 1}-11-29 23:59")
    month = pd.Timestamp(f"{year}-06-01")
    g0 = df[df.eventEndTime >= month]                       # notices whose event runs into June or later
    grid = pd.date_range(month, month + pd.offsets.MonthBegin(1), freq="h", inclusive="left")
    total = np.zeros(len(grid))
    for st, (_, units, _, _) in STATIONS.items():
        for unit, cap in units.items():
            g = g0[g0.assetId == unit]
            if not len(g):
                continue
            p = np.zeros(len(grid))
            for a, b, mw, kind in unit_segments(g, cap, cutoff):
                if kind == "planned":
                    p = np.maximum(p, np.where((grid >= a) & (grid < b), mw, 0))
            total += np.minimum(p, cap)
    print(f"June {year}, as booked by 29 Nov {year - 1}: {total.mean() / 1000:.1f} GW")
