"""CCGT fleet outage over a time window, from the REMIT rebuild (rebuild.py output).

fleet_out(rebuild, start, end): mean GW over the half-hours in [start, end) (naive UTC)
of in-service capacity, planned outage, overrun (extension), breakdown (unplanned),
available capacity, and the GW out in London and the south east.
"""
import numpy as np


def fleet_out(rb, start, end):
    cap = pl = ex = un = se = 0.0
    n = None
    for d in rb.values():
        w = d[(d.index >= start) & (d.index < end)]
        n = len(w)
        if not n:
            continue
        on = w.inservice.to_numpy()
        c = d.attrs["cap"]
        cap += (on * c).sum()
        pl += (on * w.planned).sum()
        ex += (on * w.extension).sum()
        un += (on * w.unplanned).sum()
        if d.attrs.get("region") == "SE":
            se += (on * (w.planned + w.extension + w.unplanned)).sum()
    if not n:
        return None
    g = lambda x: round(x / n / 1000, 3)
    avail = cap - pl - ex - un
    return dict(capacity_gw=g(cap), planned_gw=g(pl), overrun_gw=g(ex), breakdown_gw=g(un),
                available_gw=g(avail), available_pct=round(avail / cap * 100, 1) if cap else np.nan,
                se_out_gw=g(se))
