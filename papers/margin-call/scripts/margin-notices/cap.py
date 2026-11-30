import pandas as pd, glob, json, re
H=str(__import__("pathlib").Path(__file__).resolve().parents[4])+'/data/history'   # Grid Margin's settled store
d=pd.read_csv('data/ic_req.csv',parse_dates=['Start Time','End Time'])
d=d[(d['Buy Sell']=='Buy')&d['Cleared Volume'].notna()]
rows=[]
for _,r in d.iterrows():
    for h in pd.date_range(r['Start Time'],r['End Time']-pd.Timedelta(minutes=1),freq='h'):
        rows.append((h.floor('h'),r['Cleared Volume']))
hb=pd.DataFrame(rows,columns=['hour','buy']).groupby('hour').buy.sum()
# continental flow (UTC half-hours) -> local hour approx using period_start_utc
fh=pd.concat([pd.read_csv(f) for f in sorted(glob.glob(f'{H}/fuelhh_202[5-6].csv'))])
nov=pd.read_csv('data/merged_nov.csv')
cont=['INTFR','INTIFA2','INTELEC','INTNED','INTNEM','INTVKL']
fh['t']=pd.to_datetime(fh.period_start_utc).dt.tz_convert('Europe/London').dt.tz_localize(None)
nov['t']=pd.to_datetime(nov.settlementDate)+pd.to_timedelta((nov.settlementPeriod-1)*30,'min')
a=pd.concat([fh[['t']+cont],nov[['t']+cont]]).drop_duplicates('t',keep='last')
a['cont']=a[cont].sum(axis=1); a['hour']=a.t.dt.floor('h')
cf=a.groupby('hour').cont.mean()
x=pd.DataFrame({'buy':hb}).join(cf,how='left').fillna({'buy':0})
x=x[(x.index>='2025-05-20')&(x.index<'2026-11-28')]
# EMN days
W=json.load(open('data/warnings_all.json')); emn=set()
for w in W:
    if w['warningType']=='ELECTRICITY MARGIN NOTICE' and 'CANCEL' not in w['warningText'].upper():
        m=re.search(r'(\d{2}/\d{2}/\d{4})',w['warningText'].split('period')[-1]); emn.add(pd.to_datetime(m.group(1),dayfirst=True).date())
x['emn']=[h.date() in emn for h in x.index]
x['after']=x.index>='2026-05-20'
# hours where NESO bought >1500 MW while continental links still net exporting after the buy (opposite to schedule)
big=x[x.buy>1500]
print(big.groupby(['after','emn']).size().rename('hours buying >1.5 GW'))
print(big.assign(day=big.index.date).groupby(['after','emn']).day.nunique().rename('days'))
print(big[big.after&~big.emn].assign(day=lambda z:z.index.date).groupby('day').agg(hours=('buy','size'),maxbuy=('buy','max'),cont=('cont','mean')).to_string())
