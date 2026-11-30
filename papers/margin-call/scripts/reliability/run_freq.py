"""For each monthly NESO frequency file (2018 on), download, reduce to
daily measures with freq.py, append to freq_daily.csv, delete the download. Resumable.
Usage: uv run --with pandas python run_freq.py data/freq_resources.json data/freq_daily_v2.csv"""
import json, os, subprocess, sys
import pandas as pd
from freq import read_freq, daily_freq

res, out = sys.argv[1], sys.argv[2]
done = set(pd.read_csv(out).month) if os.path.exists(out) else set()
for name, url in json.load(open(res)):
    if not any(str(y) in name for y in range(2018, 2027)) or name in done:
        continue
    tmp = "month" + os.path.splitext(url)[1].lower()  # some months are .zip; pandas opens them by extension
    subprocess.run(["curl", "-sL", "--retry", "5", "-o", tmp, url], check=True)
    d = daily_freq(read_freq(tmp)).reset_index()
    d.insert(0, "month", name)
    d.to_csv(out, mode="a", header=not os.path.exists(out), index=False)
    os.remove(tmp)
    print(name, len(d), flush=True)
print("DONE", flush=True)
