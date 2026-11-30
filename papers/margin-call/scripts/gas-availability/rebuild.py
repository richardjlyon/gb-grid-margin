"""Independent rebuild of Porter's REMIT-implied availability for the GB CCGT fleet.

Follows the calculation notes in her appendices (simplified where marked):
- revisions grouped by mRID; each revision's MW applies from its publish time
  (the first revision also covers any time before it was published); the latest
  revision sets the end date and type;
- dismissed notices count from start until dismissal;
- unplanned-type notices citing a planned outage count as planned;
- planned-type notices citing a fault and first published < 30 days ahead count as unplanned;
- ambient derates of 200 MW or under excluded;
- unavailable MW = min(normal capacity, unit cap) - available MW;
- planned outages of >= 7 days opened by an advance plan: time past the planned end
  (last forecast before the outage began) counts as extension;
- per unit, overlapping notices are not added: planned > extension > unplanned;
- mothball periods excluded from both numerator and capacity-hours.
Simplified: the 48-hour continuation rule and placeholder corrections are not applied;
30-minute grid instead of one minute.

Usage: python rebuild.py remit_gas_all.jsonl OUTDIR [CUTOFF, default 2026-10-28 23:59 as Porter]
"""
import re, sys, json
import numpy as np
import pandas as pd

FAULT = re.compile(r"fault|trip|fail|leak|defect|damage|repair|vibration|forced|breakdown|issue|problem", re.I)
PLANNED_WORD = re.compile(r"(?<!un)planned|maintenance|overhaul|inspection", re.I)
AMBIENT = re.compile(r"ambient|temperature|weather|heat ?wave|hot", re.I)

# station -> (capacity MW, {assetId: unit cap MW}, commissioned decade, region)
U = lambda ids, cap: {i: cap for i in ids}
STATIONS = {
    "Connah's Quay": (1380, U(["T_CNQPS-1", "T_CNQPS-2", "T_CNQPS-3", "T_CNQPS-4"], 345), "1990s", "NW"),
    "Cottam": (440, U(["T_CDCL-1"], 440), "1990s", "Mid"),
    "Didcot B": (1490, {"T_DIDCB5": 780, "T_DIDCB6": 710}, "1990s", "S"),
    "Enfield": (442, U(["T_EECL-1"], 442), "1990s", "SE"),
    "Keadby 1": (755, U(["T_KEAD-1"], 755), "1990s", "Humber"),
    "King's Lynn": (390, U(["E_KLYN-A-1"], 390), "1990s", "EA"),
    "Little Barford": (735, U(["T_LBAR-1"], 735), "1990s", "EA"),
    "Medway": (710, U(["T_MEDP-1"], 710), "1990s", "SE"),
    "Rocksavage": (748, U(["T_ROCK-1"], 748), "1990s", "NW"),
    "Rye House": (715, U(["T_RYHPS-1", "48W00000RYHPS-1J"], 715), "1990s", "SE"),
    "South Humber Bank 1": (810, U(["T_SHBA-1", "T_SHB-A1"], 810), "1990s", "Humber"),
    "South Humber Bank 2": (580, U(["T_SHBA-2"], 580), "1990s", "Humber"),
    "Sutton Bridge": (832, U(["T_SUTB-1"], 832), "1990s", "EA"),
    "Coryton": (750, U(["T_COSO-1"], 750), "2000s", "SE"),
    "Damhead Creek": (812, U(["T_DAMC-1", "48W000000DAMC-1M"], 812), "2000s", "SE"),
    "Great Yarmouth": (420, U(["E_GYAR-1"], 420), "2000s", "EA"),
    "Marchwood": (920, U(["T_MRWD-1", "MRWD-1", "MWRD-1", "MRWD"], 920), "2000s", "S"),
    "Peterhead": (1180, U(["T_PEHE-1"], 1180), "2000s", "Scot"),
    "Saltend": (1200, U(["T_SCCL-1", "T_SCCL-2", "T_SCCL-3", "SCCL-1", "SCCL-2", "SCCL-3"], 400), "2000s", "Humber"),
    "Seabank": (1220, {"T_SEAB-1": 810, "T_SEAB-2": 410}, "2000s", "S"),
    "Shoreham": (460, U(["E_SHOS-1", "48W000000SHOS-1N"], 460), "2000s", "SE"),
    "Spalding": (800, U(["T_SPLN-1"], 880), "2000s", "EA"),
    "Immingham CHP": (1230, U(["T_HUMR-1"], 1230), "2000s", "Humber"),
    "Carrington": (884, U(["T_CARR-1", "T_CARR-2", "CARR-1", "CARR-2"], 442), "2010s", "NW"),
    "Grain": (1326, U(["T_GRAI-6", "T_GRAI-7", "T_GRAI-8"], 442), "2010s", "SE"),
    "Keadby 2": (840, U(["T_KEAD-2"], 840), "2020s", "Humber"),
    "Langage": (905, U(["T_LAGA-1"], 905), "2010s", "S"),
    "Pembroke": (2325, U(["T_PEMB-11", "T_PEMB-21", "T_PEMB-31", "T_PEMB-41", "T_PEMB-51"], 465), "2010s", "Wales"),
    "Severn": (792, U(["T_SVRP-10", "T_SVRP-20"], 396), "2010s", "Wales"),
    "Staythorpe C": (1816, {"T_STAY-1": 445, "T_STAY-2": 457, "T_STAY-3": 457, "T_STAY-4": 457}, "2010s", "Mid"),
    "West Burton B": (1320, {"T_WBURB-1": 435, "T_WBURB-2": 450, "T_WBURB-3": 435,
                             "WBURB-1": 435, "WBURB-2": 450, "WBURB-3": 435}, "2010s", "Mid"),
}
# station -> list of (from, to) excluded (mothballed / not yet in service / closed)
EXCLUDE = {
    "Sutton Bridge": [("2020-07-31", "2024-01-01")],
    "Severn": [("2020-07-31", "2024-01-01")],
    "Keadby 2": [("2017-01-01", "2023-03-15")],
    "South Humber Bank 1": [("2026-04-15", "2027-01-01")],
}
# first REMIT coverage per station is taken from the data itself
CUTOFF = pd.Timestamp("2026-10-28 23:59")


def unit_segments(df, cap, cutoff=None):
    """All segments for one unit: applies the cutoff and the 48-hour continuation rule."""
    if cutoff is not None:
        df = df[df.publishTime <= cutoff]
    ev = []
    for _, g in df.groupby("mrid"):
        g = g.sort_values(["publishTime", "revisionNumber"])
        segs = event_segments(g, cap)
        if segs:
            lead = g.iloc[-1].eventStartTime - g.iloc[0].publishTime
            ev.append([segs[0][0], segs[-1][1], lead, segs, g])
    ev.sort(key=lambda e: e[0])
    out = []
    prev = []  # (end, kind of its last segment)
    for start, end, lead, segs, g in ev:
        kind0 = segs[0][3]
        if kind0 == "planned" and lead < pd.Timedelta(hours=48):
            touching = [k for (pe, k) in prev if abs(pe - start) <= pd.Timedelta(hours=2)]
            if touching:
                new = "unplanned" if touching[-1] == "unplanned" else "extension"
                segs = [(a, b, m, new) for a, b, m, _ in segs]
        prev.append((end, segs[-1][3]))
        out.extend(segs)
    return out


def event_segments(revs, cap):
    """Segments (start, end, MW, kind) for one mRID's revisions."""
    r = revs.sort_values(["publishTime", "revisionNumber"]).reset_index(drop=True)
    last = r.iloc[-1]
    first = r.iloc[0]
    start, end = last.eventStartTime, last.eventEndTime
    if last.eventStatus == "Dismissed":
        end = min(end, last.publishTime)
    if end <= start:
        return []
    kind = "planned" if last.unavailabilityType == "Planned" else "unplanned"
    cause = " ".join(str(c) for c in r.cause.fillna(""))
    if kind == "unplanned" and PLANNED_WORD.search(cause):
        kind = "planned"
    lead = start - first.publishTime
    if kind == "planned" and FAULT.search(cause) and lead < pd.Timedelta(days=30):
        kind = "unplanned"
    # planned baseline end: last forecast published before the outage began
    base_end = None
    if kind == "planned" and lead > pd.Timedelta(hours=48):
        before = r[r.publishTime <= start]
        if len(before):
            be = before.iloc[-1].eventEndTime
            if be - start >= pd.Timedelta(days=7) and be < end:
                base_end = be

    def mw(row):
        u = min(row.normalCapacity, cap) - row.availableCapacity
        u = max(0.0, min(u, cap))
        if u <= 200 and AMBIENT.search(str(row.cause or "")) and not FAULT.search(str(row.cause or "")):
            return 0.0
        return u

    # breakpoints: publish times inside (start, end), plus base_end
    cuts = sorted({start, end, *[p for p in r.publishTime if start < p < end],
                   *([base_end] if base_end is not None else [])})
    segs = []
    for a, b in zip(cuts[:-1], cuts[1:]):
        live = r[r.publishTime <= a]
        row = live.iloc[-1] if len(live) else first
        m = mw(row)
        if m <= 0:
            continue
        k = "extension" if base_end is not None and a >= base_end else kind
        if segs and segs[-1][1] == a and segs[-1][2] == m and segs[-1][3] == k:
            segs[-1] = (segs[-1][0], b, m, k)
        else:
            segs.append((a, b, m, k))
    return segs


def main(path, outdir, cutoff=CUTOFF):
    cutoff = pd.Timestamp(cutoff)
    df = pd.read_json(path, lines=True)
    for c in ["publishTime", "eventStartTime", "eventEndTime"]:
        df[c] = pd.to_datetime(df[c], utc=True).dt.tz_localize(None)
    unit2st = {u: (s, cap) for s, (_, units, _, _) in STATIONS.items() for u, cap in units.items()}
    df = df[df.assetId.isin(unit2st)]
    grid = pd.date_range("2017-08-01", cutoff.normalize(), freq="30min", inclusive="left")
    t0, n = grid[0], len(grid)
    idx = lambda t: int(np.clip((t - t0) / pd.Timedelta("30min"), 0, n))
    out = {}
    for st, (stcap, units, dec, reg) in STATIONS.items():
        P = np.zeros(n); E = np.zeros(n); Q = np.zeros(n)  # station sums
        first_seen = df[df.assetId.isin(units)].publishTime.min()
        for unit, cap in units.items():
            if unit not in set(df.assetId) or any(unit == u2 for u2 in []):
                continue
            p = np.zeros(n); e = np.zeros(n); q = np.zeros(n)
            for a, b, m, k in unit_segments(df[df.assetId == unit], cap, cutoff):
                i, j = idx(a), idx(b)
                arr = p if k == "planned" else e if k == "extension" else q
                arr[i:j] = np.maximum(arr[i:j], m)
            # planned > extension > unplanned, total capped at unit cap
            pp = np.minimum(p, cap); ee = np.minimum(e, cap - pp); qq = np.minimum(q, cap - pp - ee)
            P += pp; E += ee; Q += qq
        mask = np.ones(n, bool)
        if pd.notna(first_seen):
            mask[: idx(max(first_seen.normalize(), t0))] = False
        for a, b in EXCLUDE.get(st, []):
            mask[idx(pd.Timestamp(a)): idx(pd.Timestamp(b))] = False
        out[st] = pd.DataFrame({"planned": P, "extension": E, "unplanned": Q, "inservice": mask}, index=grid)
        out[st].attrs = dict(cap=stcap, decade=dec, region=reg)
    pd.to_pickle(out, f"{outdir}/rebuild_{cutoff:%Y%m%d}.pkl")
    return out


if __name__ == "__main__":
    main(*sys.argv[1:4])
