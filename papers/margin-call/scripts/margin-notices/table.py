"""The daily table data/daily.csv, from 9 May 2023: peak demand, the evening's minimum net interconnector flow and mean
wind, the largest evening excess of NESO's day-ahead boundary flow over its limit, NESO's surplus forecast two days
ahead, and whether a margin notice was issued. Inputs: data/warnings_all.json, data/merged_nov.csv, this repository's
data/history/fuelhh_*.csv, and two downloads in data/raw/ made by fetch_hist.py (constraints_all.csv, ocnmfd_all.json).
Run from papers/margin-call: uv run --with pandas python scripts/margin-notices/table.py"""
import json, re, pandas as pd, numpy as np, glob
D='data'; H=str(__import__("pathlib").Path(__file__).resolve().parents[4])+'/data/history'   # Grid Margin's settled store
# EMN days
W=json.load(open(f'{D}/warnings_all.json')); emn=set()
for w in W:
    if w['warningType']=='ELECTRICITY MARGIN NOTICE' and 'CANCEL' not in w['warningText'].upper():
        m=re.search(r'(\d{2}/\d{2}/\d{4})',w['warningText'].split('period')[-1])
        if m: emn.add(pd.to_datetime(m.group(1),dayfirst=True).date())
# fuelhh history
fh=pd.concat([pd.read_csv(f) for f in sorted(glob.glob(f'{H}/fuelhh_202[3-6].csv'))])
nov=pd.read_csv(f'{D}/merged_nov.csv')
ints=[c for c in fh.columns if c.startswith('INT')]
fh['net_int']=fh[ints].sum(axis=1)
nov=nov.rename(columns={'initialDemandOutturn':'INDO'})
cols=['settlement_date','settlement_period','INDO','WIND','net_int']
nov2=nov.rename(columns={'settlementDate':'settlement_date','settlementPeriod':'settlement_period'})[cols]
fh=pd.concat([fh[cols],nov2]).drop_duplicates(['settlement_date','settlement_period'],keep='last')
fh['date']=pd.to_datetime(fh.settlement_date).dt.date
ev=fh[fh.settlement_period.between(33,40)]  # 16:00-20:00 local
day=fh.groupby('date').agg(peak_demand=('INDO','max'))
day=day.join(ev.groupby('date').agg(int_eve_min=('net_int','min'),wind_eve=('WIND','mean')))
# constraints
c=pd.read_csv(f'{D}/raw/constraints_all.csv'); c['t']=pd.to_datetime(c['Date_ Time GMT_BST'])
c=c[c.t.dt.hour.between(16,19)]; c['ex']=c.Flow_MW-c.Limit_MW; c['date']=c.t.dt.date
day=day.join(c.groupby('date').ex.max().rename('constraint_excess_eve'))
# OCNMFD surplus for D published two days before (latest such)
O=pd.DataFrame(json.load(open(f'{D}/raw/ocnmfd_all.json')))
O['pub']=pd.to_datetime(O.publishTime).dt.date; O['fd']=pd.to_datetime(O.forecastDate).dt.date
O['lead']=(pd.to_datetime(O.fd)-pd.to_datetime(O.pub)).dt.days
o2=O[O.lead==2].sort_values('publishTime').groupby('fd').surplus.last().rename('neso_surplus_D2')
day=day.join(o2)
day['emn']=[d in emn for d in day.index]
day=day.loc[pd.Timestamp('2023-05-09').date():]
day.to_csv(f'{D}/daily.csv')
pd.set_option('display.width',200)
print(day[day.emn].round(0).to_string())
print('\nN days',len(day),'EMN days',day.emn.sum())
