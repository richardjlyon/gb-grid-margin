"""Downloads for the margin-notice tables: Elexon's system warnings (data/warnings_all.json), NESO's OC2 surplus
forecasts (data/raw/ocnmfd_all.json), and NESO's Day Ahead Constraint Flows and Limits (data/raw/constraints_all.csv).
Run from papers/margin-call: python3 scripts/margin-notices/fetch_hist.py"""
import json, os, urllib.request, urllib.parse, datetime as dt
D='data'; os.makedirs(f'{D}/raw', exist_ok=True)
def get(u):
    with urllib.request.urlopen(u, timeout=300) as r: return json.load(r)
# warnings 2019-2026
W=[]; d=dt.date(2019,1,1)
while d<dt.date(2026,11,29):
    e=min(d+dt.timedelta(days=170),dt.date(2026,11,29))
    W+=get(f'https://data.elexon.co.uk/bmrs/api/v1/system/warnings?publishDateTimeFrom={d}T00:00Z&publishDateTimeTo={e}T00:00Z&format=json')['data']
    d=e
json.dump(W,open(f'{D}/warnings_all.json','w')); print('warnings',len(W))
# OCNMFD
O=[]; d=dt.date(2019,1,1)
while d<dt.date(2026,11,29):
    e=min(d+dt.timedelta(days=60),dt.date(2026,11,29))
    try: O+=get(f'https://data.elexon.co.uk/bmrs/api/v1/datasets/OCNMFD/stream?publishDateTimeFrom={d}T00:00Z&publishDateTimeTo={e}T00:00Z')
    except Exception as x: print('ocnmfd fail',d,x)
    d=e
json.dump(O,open(f'{D}/raw/ocnmfd_all.json','w')); print('ocnmfd',len(O))
# constraints: NESO Day Ahead Constraint Flows and Limits, the whole file
urllib.request.urlretrieve('https://api.neso.energy/dataset/cf3cbc92-2d5d-4c2b-bd29-e11a21070b26/resource/38a18ec1-9e40-465d-93fb-301e80fd1352/download/day-ahead-constraints-limits-and-flow-output-v1.5.csv', f'{D}/raw/constraints_all.csv')
print('constraints downloaded')
# NESO's interconnector trading requirements and auction results (data/ic_req.csv)
urllib.request.urlretrieve('https://api.neso.energy/datastore/dump/6a928369-bed3-445f-af8a-69cdb2cc5089', f'{D}/ic_req.csv')
print('interconnector requirements downloaded')
