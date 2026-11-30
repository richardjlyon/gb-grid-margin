"""Download every gas REMIT revision published Aug 2017 - Oct 2026 from Elexon Insights.

Output: one JSON object per line (full message detail), all fuels filtered to Fossil Gas.
Usage: python fetch_remit.py OUT.jsonl [FUEL, default "Fossil Gas"] [FROM, default 2017-06-01]
"""
import json, sys, time, datetime as dt, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor

B = "https://data.elexon.co.uk/bmrs/api/v1"
OUT = sys.argv[1]
FUEL = sys.argv[2] if len(sys.argv) > 2 else "Fossil Gas"
FROM = dt.datetime.fromisoformat(sys.argv[3]) if len(sys.argv) > 3 else dt.datetime(2017, 6, 1)


def get(url, tries=5):
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return json.load(r)
        except Exception as e:  # network blips, 429s
            time.sleep(2 ** i)
            err = e
    raise err


def week_ids(start):
    end = start + dt.timedelta(days=7) - dt.timedelta(seconds=1)
    q = urllib.parse.urlencode({"from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                "to": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                "fuelType": FUEL, "latestRevisionOnly": "false", "format": "json"})
    return [d["id"] for d in get(f"{B}/remit/list/by-publish?{q}")["data"]]


def details(ids):
    q = "&".join(f"messageId={i}" for i in ids)
    return get(f"{B}/remit?{q}&format=json")["data"]


starts = []
t = FROM
while t < dt.datetime(2026, 11, 30):
    starts.append(t)
    t += dt.timedelta(days=7)

with ThreadPoolExecutor(4) as ex:
    ids = sorted({i for w in ex.map(week_ids, starts) for i in w})
print("ids", len(ids), file=sys.stderr)

batches = [ids[i:i + 50] for i in range(0, len(ids), 50)]
n = 0
with open(OUT, "w") as f, ThreadPoolExecutor(4) as ex:
    for rows in ex.map(details, batches):
        for r in rows:
            if r.get("fuelType") == FUEL:
                f.write(json.dumps(r) + "\n")
                n += 1
print("rows", n, file=sys.stderr)
