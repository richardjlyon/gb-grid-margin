import json, urllib.request, datetime as dt, collections
B='https://data.elexon.co.uk/bmrs/api/v1'
def get(u):
    with urllib.request.urlopen(u, timeout=120) as r: return json.load(r)
days=['2025-11-19','2025-11-20','2026-01-14','2026-01-26','2026-01-29','2026-11-23','2026-11-24','2026-11-25','2026-11-26','2026-11-27']
print('day | NESO interconnector trades 16-20h (MWh, + = more into GB) | derated margin 8h ahead min (MW) | LOLP max')
for d in days:
    x=get(f'{B}/datasets/DISBSAD/stream?from={d}T16:00Z&to={d}T19:59Z')
    iv=sum(r['volume'] for r in x if (r.get('assetId') or '').startswith('I'))
    l=get(f'{B}/forecast/system/loss-of-load?from={d}T16:00Z&to={d}T19:30Z&format=json')['data']
    l8=[r for r in l if r['forecastHorizon']==8]
    dm=min((r['deratedMargin'] for r in l8),default=None); lp=max((r['lossOfLoadProbability'] for r in l8),default=None)
    print(d, round(iv), dm and round(dm), lp)
