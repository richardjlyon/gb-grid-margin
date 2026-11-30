import json, urllib.request, collections, sys
B='https://data.elexon.co.uk/bmrs/api/v1'
def get(u):
    with urllib.request.urlopen(u, timeout=120) as r: return json.load(r)
for d in sys.argv[1:]:
    x=get(f'{B}/datasets/DISBSAD/stream?from={d}T16:00Z&to={d}T19:59Z')
    by=collections.defaultdict(float)
    for r in x:
        a=r.get('assetId') or ''
        if a.startswith('I'): by[a[:4]]+=r['volume']
    print(d, {k:round(v) for k,v in sorted(by.items(),key=lambda kv:-abs(kv[1]))})
