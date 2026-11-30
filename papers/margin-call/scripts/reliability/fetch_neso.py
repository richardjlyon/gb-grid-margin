"""Download every CSV resource of the named NESO data-portal datasets into data/raw/<dataset>/.
Usage: python fetch_neso.py DATASET [DATASET ...]"""
import json, os, sys, urllib.request

API = "https://api.neso.energy/api/3/action/package_show?id="
for ds in sys.argv[1:]:
    res = json.load(urllib.request.urlopen(API + ds, timeout=60))["result"]["resources"]
    os.makedirs(f"data/raw/{ds}", exist_ok=True)
    for r in res:
        if (r.get("format") or "").upper() != "CSV":
            continue
        fn = f"data/raw/{ds}/{r['id'][:8]}-{r['url'].rsplit('/', 1)[-1]}"  # file names repeat across years
        if not os.path.exists(fn):
            urllib.request.urlretrieve(r["url"], fn)
        print(ds, os.path.basename(fn), os.path.getsize(fn))
