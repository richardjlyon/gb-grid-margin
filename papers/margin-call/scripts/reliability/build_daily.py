"""One row per day, Apr 2017 to Nov 2026: inertia, balancing and constraint costs and volumes,
demand. Frequency and notices are joined later. Every column from NESO or Elexon.

Run from papers/margin-call: uv run --with pandas python scripts/reliability/build_daily.py
"""
import glob, io, subprocess
import pandas as pd

R = "data/raw"


def dates(x):
    """NESO files mix 2025-04-01 and 13/04/2017 (day first)."""
    x = x.astype(str).str.strip()
    slash = x.str.contains("/")
    out = pd.Series(pd.NaT, index=x.index, dtype="datetime64[ns]")
    out[slash] = pd.to_datetime(x[slash].str[:10], format="%d/%m/%Y")
    out[~slash] = pd.to_datetime(x[~slash].str[:10], format="%Y-%m-%d")
    return out


cat = lambda pat: pd.concat([pd.read_csv(f) for f in sorted(glob.glob(pat))], ignore_index=True)

# inertia: GVA.s per settlement period (NESO System Inertia; excludes stability pathfinder units)
i = cat(f"{R}/system-inertia/*.csv")
i["date"] = dates(i["Settlement Date"])
inertia = i.groupby("date").agg(inertia_mean=("Outturn Inertia", "mean"), inertia_min=("Outturn Inertia", "min"))

# daily balancing costs (NESO BSUoS cost data), £ per settlement period by category
b = cat(f"{R}/daily-balancing-costs-balancing-services-use-of-system/*.csv")
b["date"] = dates(b.SETT_DATE)
cats = ["Energy Imbalance", "Frequency Control", "Positive Reserve", "Constraints", "Negative Reserve", "Other"]
bal = b.groupby("date")[cats].sum()
bal.columns = ["bal_" + c.lower().replace(" ", "_") for c in cats]
bal["bal_total"] = bal.sum(axis=1)

# constraint breakdown (NESO): £ and MWh by reason
c = cat(f"{R}/constraint-breakdown/*.csv")
c["date"] = dates(c.Date)
c = c.groupby("date").sum(numeric_only=True)
c.columns = ["cb_" + x.lower().replace(" ", "_") for x in c.columns]

# demand: Elexon INDO from Grid Margin's store (GitHub main), for costs per MWh
REPO = str(__import__("pathlib").Path(__file__).resolve().parents[4])   # the repository root
fh = pd.concat([pd.read_csv(f"{REPO}/data/history/fuelhh_{y}.csv", usecols=["settlement_date", "INDO"]) for y in range(2017, 2027)])
fh["date"] = pd.to_datetime(fh.settlement_date)
dem = (fh.groupby("date").INDO.sum() / 2).rename("demand_mwh")   # half-hourly MW -> MWh

d = inertia.join([bal, c, dem], how="outer").sort_index()
d = d[(d.index >= "2017-04-01") & (d.index <= "2026-11-29")]
d.to_csv("data/daily_layers.csv")
print(d.shape)
print(d.describe().T[["count", "mean", "min", "max"]].round(1).to_string())
