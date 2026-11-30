import json, urllib.request, pandas as pd, time
def get(u):
    with urllib.request.urlopen(u, timeout=120) as r: return json.load(r)
def power(c,a,b):
    d=get(f'https://api.energy-charts.info/public_power?country={c}&start={a}&end={b}')
    t=pd.to_datetime(d['unix_seconds'],unit='s',utc=True).tz_convert('Europe/London')
    df=pd.DataFrame({p['name']:p['data'] for p in d['production_types']},index=t)
    return df
def price(z,a,b):
    d=get(f'https://api.energy-charts.info/price?bzn={z}&start={a}&end={b}')
    return pd.Series(d['price'],index=pd.to_datetime(d['unix_seconds'],unit='s',utc=True).tz_convert('Europe/London'))
out={}
for lab,(a,b) in {'2026-11-16..20':('2026-11-16','2026-11-20'),'2026-11-24..27':('2026-11-24','2026-11-27'),'2025-11-19..20':('2025-11-19','2025-11-20')}.items():
    de=power('de',a,b); fr=power('fr',a,b); time.sleep(12)
    pde=price("DE-LU",a,b); time.sleep(12); pfr=price("FR",a,b); time.sleep(12); pnl=price("NL",a,b); time.sleep(12)
    ev=lambda s: s[(s.index.hour>=17)&(s.index.hour<19)].mean()
    out[lab]=dict(DE_wind_mean_MW=(de['Wind onshore'].fillna(0)+de['Wind offshore'].fillna(0)).mean(),
                  FR_load_peak_MW=fr['Load'].max() if 'Load' in fr else None,
                  DE_price_17_19=ev(pde),FR_price_17_19=ev(pfr),NL_price_17_19=ev(pnl))
print(pd.DataFrame(out).round(0).to_string())
