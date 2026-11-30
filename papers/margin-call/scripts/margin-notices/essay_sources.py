"""Save raw source extracts for the margin-notices essay. Usage: python3 essay_sources.py <essay>/sources <scratch data dir>"""
import json, sys, time, urllib.request, csv, pathlib, collections
OUT=pathlib.Path(sys.argv[1]); RAW=OUT/'raw'; DATA=pathlib.Path(sys.argv[2])
B='https://data.elexon.co.uk/bmrs/api/v1'
def get(u):
    with urllib.request.urlopen(u, timeout=120) as r: return json.load(r)
days=['2025-11-19','2025-11-20','2026-01-14','2026-01-26','2026-01-29','2026-11-23','2026-11-24','2026-11-25','2026-11-26','2026-11-27']
lines=['# Derived figures for the margin-notices essay','','Each figure: the query, then the value. Raw responses in `raw/`. Fetched 28 Nov 2026. Times are UTC (= UK time in November).','',
'## NESO interconnector trades and de-rated margin, 16:00-20:00','','| Day | NESO interconnector trades, MWh (Elexon DISBSAD, assetId starting I; + = energy bought into GB) | Lowest de-rated margin 8 h ahead, MW (Elexon LOLPDRM) |','|---|---|---|']
for d in days:
    u1=f'{B}/datasets/DISBSAD/stream?from={d}T16:00Z&to={d}T19:59Z'; x=get(u1); json.dump(x,open(RAW/f'disbsad-{d}.json','w'))
    iv=sum(r['volume'] for r in x if (r.get('assetId') or '').startswith('I'))
    u2=f'{B}/forecast/system/loss-of-load?from={d}T16:00Z&to={d}T19:30Z&format=json'; l=get(u2)['data']; json.dump(l,open(RAW/f'lolpdrm-{d}.json','w'))
    dm=min(r['deratedMargin'] for r in l if r['forecastHorizon']==8)
    lines.append(f'| {d} | {iv:,.0f} | {dm:,.0f} |')
lines+=['','Queries: `'+B+'/datasets/DISBSAD/stream?from=<day>T16:00Z&to=<day>T19:59Z`; `'+B+'/forecast/system/loss-of-load?from=<day>T16:00Z&to=<day>T19:30Z`.','']
# interconnector auctions on notice days
import pandas as pd
ic=pd.read_csv(DATA/'ic_req.csv',parse_dates=['Start Time'])
s=ic[(ic['Start Time']>='2026-11-24')&(ic['Start Time']<'2026-11-28')&(ic['Start Time'].dt.hour.between(16,19))]
s.to_csv(RAW/'neso-ic-auctions-2026-11-24-27-evening.csv',index=False)
g=s.groupby([s['Start Time'].dt.date,'Buy Sell']).agg(required=('Volume Required','sum'),cleared=('Cleared Volume','sum'))
lines+=['## NESO interconnector auctions, lots starting 16:00-19:00 local, 24-27 Nov 2026','','Source: NESO Data Portal, Interconnector Requirements and Auction Summary, https://api.neso.energy/datastore/dump/6a928369-bed3-445f-af8a-69cdb2cc5089 (rows in raw/).','','| Day | Buy/Sell | Required MW (sum of hourly lots = MWh) | Cleared |','|---|---|---|---|']
for (d,b),r in g.iterrows(): lines.append(f'| {d} | {b} | {r.required:,.0f} | {r.cleared:,.0f} |')
# PN at 17:30 on 24 Nov
x=get(f'{B}/balancing/physical/all?dataset=PN&settlementDate=2026-11-24&settlementPeriod=36&format=json')['data']
pn=sum(r['levelFrom'] for r in x if (r.get('bmUnit') or '').startswith('I_') or (r.get('nationalGridBmUnit') or '').startswith('I_'))
lines+=['',f'## Interconnector physical notifications, 24 Nov 2026, period 36 (17:30): sum over I_ units = {pn:,.0f} MW','',f'Query: `{B}/balancing/physical/all?dataset=PN&settlementDate=2026-11-24&settlementPeriod=36`','']
# constraint max per day 12-28 Nov (any hour) and evening
c=pd.read_csv(DATA/'raw'/'constraints_all.csv'); c['t']=pd.to_datetime(c['Date_ Time GMT_BST']); c=c[c.t>='2025-11-01']
c['ex']=c.Flow_MW-c.Limit_MW; c.to_csv(RAW/'neso-constraint-flows-limits-from-2025-11.csv',index=False)
lines+=['## Day-ahead flow above limit (NESO Day Ahead Constraint Flows and Limits, resource 38a18ec1-9e40-465d-93fb-301e80fd1352; rows from Nov 2025 in raw/)','','| Day | Max excess any hour (MW) | Boundary | Max excess 16:00-20:00 (MW) |','|---|---|---|---|']
for d in ['2025-11-19','2025-11-20','2026-11-14','2026-11-17','2026-11-24','2026-11-25','2026-11-26','2026-11-27']:
    x=c[c.t.dt.date.astype(str)==d]; i=x.ex.idxmax(); ev=x[x.t.dt.hour.between(16,19)].ex.max()
    lines.append(f"| {d} | {x.ex.max():,.0f} | {x.loc[i,'Constraint Group']} | {ev:,.0f} |")
open(OUT/'derived-figures.md','w').write('\n'.join(lines)+'\n'); print('\n'.join(lines))
