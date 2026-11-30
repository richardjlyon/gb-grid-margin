import json, urllib.request, urllib.parse, datetime as dt, csv, sys, os
D='data'
def get(u):
    with urllib.request.urlopen(u, timeout=120) as r: return json.load(r)
# 1 constraint flows, Nov 2026
sql = 'SELECT * FROM "38a18ec1-9e40-465d-93fb-301e80fd1352" WHERE "Date_ Time GMT_BST" >= \'2026-11-01\''
rows=get('https://api.neso.energy/api/3/action/datastore_search_sql?sql='+urllib.parse.quote(sql))['result']['records']
json.dump(rows, open(f'{D}/constraints_nov.json','w')); print('constraints', len(rows))
# 2 FUELHH + demand, 1 Nov - 27 Nov
out=[]
d=dt.date(2026,11,1)
while d<=dt.date(2026,11,27):
    e=min(d+dt.timedelta(days=6), dt.date(2026,11,27))
    out+=get(f'https://data.elexon.co.uk/bmrs/api/v1/datasets/FUELHH/stream?settlementDateFrom={d}&settlementDateTo={e}')
    d=e+dt.timedelta(days=1)
json.dump(out, open(f'{D}/fuelhh_nov.json','w')); print('fuelhh', len(out))
dem=get('https://data.elexon.co.uk/bmrs/api/v1/demand/outturn?settlementDateFrom=2026-11-01&settlementDateTo=2026-11-27&format=json')
json.dump(dem, open(f'{D}/demand_nov.json','w')); print('demand', len(dem.get('data',dem)))
