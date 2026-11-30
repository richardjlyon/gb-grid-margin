"""NESO Electricity Margin Notices -> one row per notice issue: the window it covers
(UK local time in the text, returned as naive UTC), the shortfall and the generation
NESO excluded for network constraints. Cancellations and other warnings are dropped."""
import re
import pandas as pd

WINDOW = re.compile(r"from\s+(\d{1,2}:\d{2})\s*hrs\s+to\s+(\d{1,2}:\d{2})\s*hrs\s+on\s+\w+\s+(\d{2}/\d{2}/\d{4})", re.I)
SHORT = re.compile(r"shortfall\s+(\d+)\s*MW", re.I)
EXCL = re.compile(r"(\d+)\s*MW of generation is excluded", re.I)


def _utc(date, hhmm):
    t = pd.Timestamp(pd.to_datetime(date, dayfirst=True).strftime("%Y-%m-%d") + " " + hhmm)
    return t.tz_localize("Europe/London").tz_convert("UTC").tz_localize(None)


def notice_windows(rows):
    out = []
    for w in rows:
        if w.get("warningType") != "ELECTRICITY MARGIN NOTICE":
            continue
        text = " ".join(str(w.get("warningText", "")).replace("\\n", " ").split())
        if "CANCELLATION" in text.upper():
            continue
        m = WINDOW.search(text)
        if not m:
            continue
        start, end = _utc(m.group(3), m.group(1)), _utc(m.group(3), m.group(2))
        if end <= start:
            end += pd.Timedelta(days=1)
        s, e = SHORT.search(text), EXCL.search(text)
        out.append(dict(published=pd.Timestamp(w["publishTime"]).tz_localize(None), start=start, end=end,
                        shortfall_mw=int(s.group(1)) if s else None, excluded_mw=int(e.group(1)) if e else 0))
    return pd.DataFrame(out, columns=["published", "start", "end", "shortfall_mw", "excluded_mw"])
