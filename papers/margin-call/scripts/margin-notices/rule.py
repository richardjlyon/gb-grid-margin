import pandas as pd
d=pd.read_csv('data/daily.csv',index_col=0,parse_dates=True)
def show(mask,name):
    s=d[mask]; print(f'\n{name}: {len(s)} days, {s.emn.sum()} with notice')
    print(s.round(0).to_string())
show((d.peak_demand>42000)&(d.constraint_excess_eve>4000)&(d.int_eve_min<0),'his rule (demand>42GW, excess>4GW, evening export)')
show((d.peak_demand>41000)&(d.constraint_excess_eve>3000)&(d.int_eve_min<1500),'looser')
show((d.peak_demand>42000)&(d.int_eve_min<0),'demand>42GW + export, any constraint')
