"""Physical notifications (Elexon PN) for every gas unit in the rebuild, for each low-wind
notice day and the six days before it. Usage: python fetch_pn.py OUT.jsonl"""
import json, sys, time, urllib.request
import datetime as dt
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, "scripts")
from rebuild import STATIONS

B = "https://data.elexon.co.uk/bmrs/api/v1/balancing/physical"
DAYS = ["2025-01-08", "2026-06-24", "2026-06-26", "2026-07-09", "2026-08-12", "2026-09-28", "2026-10-06", "2026-11-09"]
units = sorted({u for _, (c, us, d, g) in STATIONS.items() for u in us if u.startswith(("T_", "E_"))})


def get(args):
    unit, day = args
    d = dt.date.fromisoformat(day)
    # Elexon's `to` date is exclusive: two calls cover the six days before and the notice day itself
    out = []
    for a, b in ((d - dt.timedelta(days=6), d), (d, d + dt.timedelta(days=1))):
        url = f"{B}?bmUnit={unit}&from={a}&to={b}&dataset=PN&format=json"
        for i in range(5):
            try:
                out += [dict(r, notice_day=day) for r in json.load(urllib.request.urlopen(url, timeout=60))["data"]]
                break
            except Exception:
                time.sleep(2 ** i)
        else:
            out.append(dict(bmUnit=unit, notice_day=day, error=True))
    return out


jobs = [(u, d) for u in units for d in DAYS]
with open(sys.argv[1], "w") as f, ThreadPoolExecutor(4) as ex:
    n = 0
    for rows in ex.map(get, jobs):
        for r in rows:
            f.write(json.dumps(r) + "\n"); n += 1
print("units", len(units), "jobs", len(jobs), "rows", n, file=sys.stderr)
