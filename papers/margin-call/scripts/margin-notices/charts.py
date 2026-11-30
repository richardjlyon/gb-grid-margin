"""Charts for the margin-notice note. Run: uv run --with pandas,matplotlib python scripts/margin-notices/charts.py (from papers/margin-call)."""
import json, re, pandas as pd, matplotlib
matplotlib.use('Agg'); import matplotlib.pyplot as plt, matplotlib.ticker
plt.rcParams.update({'svg.fonttype':'none','font.family':['Space Grotesk','DejaVu Sans'],'font.size':11,
    'axes.spines.top':False,'axes.spines.right':False,'axes.edgecolor':'#565e66','axes.labelcolor':'#15181c',
    'xtick.color':'#565e66','ytick.color':'#565e66','figure.facecolor':'white','axes.facecolor':'white'})
INK,SLATE,RED,GREEN,RULE='#15181c','#565e66','#d6121f','#1b6e45','#d7dbdf'
W=json.load(open('data/warnings_all.json'))
issues=[]
for w in W:
    t=w['warningText']
    if w['warningType']!='ELECTRICITY MARGIN NOTICE' or 'CANCEL' in t.upper(): continue
    win=re.search(r'from\s+(\d{1,2}:\d{2})\s*hrs\s+to\s+(\d{1,2}:\d{2})\s*hrs\s+on\s+\w+\s+(\d{2}/\d{2}/\d{4})',t)
    g=lambda p:int((re.search(p,t,re.I) or [0,0])[1])
    issues.append(dict(pub=w['publishTime'],day=pd.to_datetime(win.group(3),dayfirst=True),
        short=g(r'shortfall\s+(\d+)\s*MW'),excl=g(r'(\d+)\s*MW of generation is excluded')))
I=pd.DataFrame(issues).sort_values('pub'); I.to_csv('data/notice_figures.csv',index=False)
days=sorted(I.day.unique())
# 1 timeline: notice days per month
m=pd.Series(1,index=pd.DatetimeIndex(days)).resample('MS').sum().reindex(pd.date_range('2023-05-01','2026-11-01',freq='MS'),fill_value=0)
fig,ax=plt.subplots(figsize=(8,3.2))
ax.bar(m.index,m.values,width=20,color=[RED if d>=pd.Timestamp('2026-05-01') else INK for d in m.index])
ax.axvline(pd.Timestamp('2026-05-20'),color=SLATE,lw=1,ls='--')
ax.text(pd.Timestamp('2026-05-10'),4.6,'20 May 2026: cap on NESO\ninterconnector trading',ha='right',va='top',fontsize=9,color=SLATE)
ax.set_ylabel('Days with a margin notice'); ax.set_yticks(range(0,6))
import matplotlib.dates as mdates; ax.xaxis.set_major_locator(mdates.YearLocator()); ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y'))
ax.text(0,-0.25,'Electricity Margin Notice days per month, May 2023 to November 2026. Source: Elexon system warnings.',transform=ax.transAxes,fontsize=8,color=SLATE)
fig.tight_layout(); fig.savefig('charts/notices-per-month.svg'); plt.close(fig)
# 2 shortfall vs excluded, per notice day (largest figure in any issue that day)
d=I.groupby('day').agg(short=('short','max'),excl=('excl','max'))
fig,ax=plt.subplots(figsize=(8,3.6)); x=range(len(d)); w=0.38
ax.bar([i-w/2 for i in x],d.short,w,color=INK,label='Shortfall NESO declared')
ax.bar([i+w/2 for i in x],d.excl,w,color=RED,label='Generation NESO excluded for network constraints')
ax.set_xticks(list(x)); ax.set_xticklabels([t.strftime('%-d %b\n%Y') for t in d.index],fontsize=8)
ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v,_: f'{v:,.0f}')); ax.set_ylabel('MW'); ax.legend(frameon=False,fontsize=9,loc='upper left')
ax.text(0,-0.32,'Largest figure in any notice issued for each day. Source: NESO notice texts, Elexon system warnings.',transform=ax.transAxes,fontsize=8,color=SLATE)
fig.tight_layout(); fig.savefig('charts/shortfall-vs-excluded.svg'); plt.close(fig)
print(d); print('notice days',len(days),'before 20 May 2026',sum(1 for t in days if t<pd.Timestamp('2026-05-20')))
