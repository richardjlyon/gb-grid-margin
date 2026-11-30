import json, pandas as pd
D='data'
c=pd.DataFrame(json.load(open(f'{D}/constraints_nov.json')))
c['t']=pd.to_datetime(c['Date_ Time GMT_BST']); c['Flow_MW']=c['Flow_MW'].astype(float); c['Limit_MW']=c['Limit_MW'].astype(float)
c['excess']=c['Flow_MW']-c['Limit_MW']
print(c['Constraint Group'].unique())
ex=c.pivot_table(index='t',columns='Constraint Group',values='excess')
mx=ex.max(axis=1); arg=ex.idxmax(axis=1)
day=pd.DataFrame({'max_excess':mx,'group':arg}).groupby(mx.index.date).agg(max_excess=('max_excess','max'))
day['group']=[arg[mx[mx.index.date==d].idxmax()] for d in day.index]
print(day.loc[pd.Timestamp('2026-11-12').date():])
f=pd.DataFrame(json.load(open(f'{D}/fuelhh_nov.json')))
p=f.pivot_table(index=['settlementDate','settlementPeriod'],columns='fuelType',values='generation').reset_index()
p['t']=pd.to_datetime(p.settlementDate)+pd.to_timedelta((p.settlementPeriod-1)*30,'min')  # local-ish
ints=[x for x in p.columns if str(x).startswith('INT')]
p['net_int']=p[ints].sum(axis=1)
dm=pd.DataFrame(json.load(open(f'{D}/demand_nov.json'))['data'] if isinstance(json.load(open(f'{D}/demand_nov.json')),dict) else json.load(open(f'{D}/demand_nov.json')))
print(dm.columns.tolist())
dm=dm.groupby(['settlementDate','settlementPeriod']).last().reset_index()
p=p.merge(dm[['settlementDate','settlementPeriod','initialDemandOutturn','initialTransmissionSystemDemandOutturn']],on=['settlementDate','settlementPeriod'])
g=p.groupby('settlementDate').agg(peak_INDO=('initialDemandOutturn','max'),peak_ITSDO=('initialTransmissionSystemDemandOutturn','max'),min_netint=('net_int','min'),max_netint=('net_int','max'),wind_mean=('WIND','mean'))
# net int at the evening peak (SP 35-38 = 17:00-19:00)
ev=p[p.settlementPeriod.between(35,38)].groupby('settlementDate').net_int.mean().rename('netint_1700_1900')
print(g.join(ev).loc['2026-11-12':].round(0).to_string())
p.to_csv(f'{D}/merged_nov.csv',index=False); ex.to_csv(f'{D}/excess_nov.csv')
