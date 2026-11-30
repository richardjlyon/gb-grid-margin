"""Energy-Charts extracts for the essay. Usage: python3 essay_continent.py <essay>/sources"""
import json, sys, time, urllib.request, pathlib, pandas as pd
OUT=pathlib.Path(sys.argv[1]); RAW=OUT/'raw'
def get(u):
    with urllib.request.urlopen(u, timeout=120) as r: return json.load(r)
rows=[]
for lab,(a,b) in {'16-20 Nov 2026':('2026-11-16','2026-11-20'),'24-27 Nov 2026':('2026-11-24','2026-11-27'),'19-20 Nov 2025':('2025-11-19','2025-11-20')}.items():
    r={'period':lab}
    for c in ['de','fr']:
        u=f'https://api.energy-charts.info/public_power?country={c}&start={a}&end={b}'; d=get(u); json.dump(d,open(RAW/f'energy-charts-power-{c}-{a}.json','w')); time.sleep(12)
        df=pd.DataFrame({p['name']:p['data'] for p in d['production_types']},index=pd.to_datetime(d['unix_seconds'],unit='s',utc=True))
        if c=='de': r['DE wind mean MW']=round((df['Wind onshore'].fillna(0)+df['Wind offshore'].fillna(0)).mean())
        else: r['FR peak load MW']=round(df['Load'].max())
    for z in ['DE-LU','FR','NL']:
        u=f'https://api.energy-charts.info/price?bzn={z}&start={a}&end={b}'; d=get(u); json.dump(d,open(RAW/f'energy-charts-price-{z}-{a}.json','w')); time.sleep(12)
        s=pd.Series(d['price'],index=pd.to_datetime(d['unix_seconds'],unit='s',utc=True).tz_convert('Europe/London'))
        r[f'{z} day-ahead price 17:00-19:00 mean EUR/MWh']=round(s[(s.index.hour>=17)&(s.index.hour<19)].mean())
    rows.append(r)
t=pd.DataFrame(rows).set_index('period').T
txt='# Continental conditions (Energy-Charts, Fraunhofer ISE; data from ENTSO-E and Bundesnetzagentur/SMARD, CC BY 4.0)\n\nQueries: https://api.energy-charts.info/public_power?country=<de|fr>&start=<a>&end=<b> and /price?bzn=<zone>&start=<a>&end=<b>. Fetched 28 Nov 2026. Raw in raw/.\n\n'+t.to_markdown()+'\n'
open(OUT/'continent.md','w').write(txt); print(txt)
