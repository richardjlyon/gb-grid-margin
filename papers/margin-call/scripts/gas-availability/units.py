"""Unit-level state on a notice day, from physical notifications (Elexon PN) and the REMIT rebuild.

pn_mean(rows, start, end): mean notified MW over [start, end) (naive UTC), ramps integrated.
ran(rows, since, until, mw=50): did the unit notify output above `mw` at any time in the period?
classify(...): out / running / idle, ran in previous 6 days / idle, no run in previous 6 days.
"""
import pandas as pd


def _t(s):
    return pd.to_datetime(s, utc=True).dt.tz_localize(None)


def pn_mean(rows, start, end):
    if not len(rows):
        return 0.0
    a, b = _t(rows.timeFrom), _t(rows.timeTo)
    lo, hi = a.clip(lower=start), b.clip(upper=end)
    dur = (b - a).dt.total_seconds()
    keep = (hi > lo) & (dur > 0)
    total = 0.0
    for (x0, x1, y0, y1, s0, s1) in zip(a[keep], b[keep], rows.levelFrom[keep], rows.levelTo[keep], lo[keep], hi[keep]):
        span = (x1 - x0).total_seconds()
        f = lambda t: y0 + (y1 - y0) * (t - x0).total_seconds() / span
        total += (f(s0) + f(s1)) / 2 * (s1 - s0).total_seconds()
    return total / (end - start).total_seconds()


def ran(rows, since, until, mw=50):
    if not len(rows):
        return False
    a, b = _t(rows.timeFrom), _t(rows.timeTo)
    m = (b > since) & (a < until)
    return bool(((rows.levelFrom[m] > mw) | (rows.levelTo[m] > mw)).any())


def classify(avail_mw, cap, running_mw, ran_before):
    if avail_mw < 0.5 * cap:
        return "out"
    if running_mw >= 0.2 * cap:
        return "running"
    return "idle, ran in previous 6 days" if ran_before else "idle, no run in previous 6 days"
