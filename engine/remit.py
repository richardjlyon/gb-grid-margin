"""GB interconnector availability from Elexon REMIT outage notices (aios-harness#319).

One job: say how many MW of each cable's import capacity was actually available in a given
half-hour, from the operators' own published outage notices, so the import gauges divide by the
capacity that could be used, not the full rated capacity of a cable that is partly or wholly out.

Source: Elexon REMIT (public), `/remit/list/by-event` (7-day window limit) then `/remit?messageId=`.
Each cable's import direction is one REMIT asset (`remit_asset` in data/interconnectors.json).
A notice carries a headline `availableCapacity` for the whole event and, often, an `outageProfile`
of steps that overrides it (IFA's autumn 2026 works: headline 1500 MW, profile 1000 MW to 1 Dec).
"""

from __future__ import annotations

import json
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

INTERCONNECTORS_PATH = Path("data/interconnectors.json")


def _asset_to_leg(path: Path = INTERCONNECTORS_PATH) -> dict[str, str]:
    links = json.loads(Path(path).read_text())["links"]
    return {link["remit_asset"]: code for code, link in links.items()}


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def parse_notice(m: dict) -> dict:
    """One raw REMIT message -> the fields the store keeps. An asset not in the table fails loudly:
    a new cable must be added to data/interconnectors.json, never silently dropped."""
    legs = _asset_to_leg()
    if m["assetId"] not in legs:
        raise ValueError(f"REMIT asset {m['assetId']!r} is not in data/interconnectors.json")
    return {
        "mrid": m["mrid"],
        "revision": m["revisionNumber"],
        "asset": m["assetId"],
        "leg": legs[m["assetId"]],
        "status": m.get("eventStatus"),
        "normal_mw": m.get("normalCapacity"),
        "available_mw": m.get("availableCapacity"),
        "start": m["eventStartTime"],
        "end": m.get("eventEndTime"),
        "profile": [[p["startTime"], p["endTime"], p["capacity"]]
                    for p in (m.get("outageProfile") or [])],
        "type": m.get("unavailabilityType"),
        "cause": m.get("cause"),
        "published": m.get("publishTime"),
    }


def latest_revisions(notices: list[dict]) -> list[dict]:
    """Keep only the highest revision of each notice (mrid); notices are revised in place."""
    best: dict[str, dict] = {}
    for n in notices:
        if n["mrid"] not in best or n["revision"] > best[n["mrid"]]["revision"]:
            best[n["mrid"]] = n
    return [best[k] for k in sorted(best)]


def _valid(cap) -> bool:
    return isinstance(cap, (int, float)) and cap >= 0


def _capacity_at(n: dict, t: datetime) -> float | None:
    """The capacity a notice declares at instant t, or None if it does not cover t (or declares
    nothing usable: a missing or negative figure is skipped, not trusted). `n` is a notice with
    its times pre-parsed by Availability (_steps, _start, _end)."""
    for start, end, cap in n["_steps"]:
        if start <= t < end:
            return cap if _valid(cap) else None
    if n["_start"] <= t and (n["_end"] is None or t < n["_end"]):
        return n["available_mw"] if _valid(n["available_mw"]) else None
    return None


class Availability:
    """Available import MW per cable per instant, from a set of parsed notices."""

    def __init__(self, notices: list[dict]):
        self._by_leg: dict[str, list[dict]] = {}
        for n in latest_revisions(notices):
            if n["status"] == "Dismissed":
                continue
            p = {**n, "_steps": [(_ts(a), _ts(b), c) for a, b, c in n["profile"]],
                 "_start": _ts(n["start"]), "_end": _ts(n["end"]) if n["end"] else None}
            self._by_leg.setdefault(n["leg"], []).append(p)

    def leg_mw(self, leg: str, t: str, rated: float) -> float:
        when = _ts(t)
        caps = [c for n in self._by_leg.get(leg, []) if (c := _capacity_at(n, when)) is not None]
        return min([rated, *caps])


# ── the store: data/history/remit_interconnectors.json ─────────────────────────────
# {"coverage": {"from": date, "to": date (exclusive, 00:00 UTC)}, "notices": [parsed notice, ...]}. Coverage is the window
# of event time that has been fetched; it only grows, and contiguously, so a half-hour inside it with
# no notice really had none (full capacity), while one outside it is unknown and fails the build.

STORE_PATH = Path("data/history/remit_interconnectors.json")


def empty_store() -> dict:
    return {"coverage": None, "notices": []}


def merge(store: dict, notices: list[dict], fetched_from: str, fetched_to: str) -> dict:
    """Add freshly fetched notices for the event window [fetched_from, fetched_to]."""
    cov = store["coverage"]
    if cov is None:
        new_cov = {"from": fetched_from, "to": fetched_to}
    else:
        if fetched_from > cov["to"] or fetched_to < cov["from"]:
            raise ValueError(f"REMIT fetch {fetched_from}..{fetched_to} leaves a gap in coverage "
                             f"{cov['from']}..{cov['to']}")
        new_cov = {"from": min(cov["from"], fetched_from), "to": max(cov["to"], fetched_to)}
    return {"coverage": new_cov, "notices": latest_revisions(store["notices"] + notices)}


def guard_store(store: dict, span_from: str, span_to: str) -> None:
    """The store must cover every settled date the import gauges divide over, and every notice must
    belong to a known cable. Raises GuardError."""
    from engine.guards import require
    cov = store.get("coverage")
    require(cov is not None, "remit: store has no coverage (run python -m engine.remit backfill)")
    require(cov["from"] <= span_from,
            f"remit: store starts {cov['from']}, after the first settled date needed {span_from}")
    require(cov["to"] > span_to,
            f"remit: store ends {cov['to']}, before the last settled date needed {span_to}")
    legs = set(_asset_to_leg().values())
    for n in store["notices"]:
        require(n["leg"] in legs, f"remit: notice {n['mrid']} is for unknown cable {n['leg']}")


# ── fetching ────────────────────────────────────────────────────────────────────

BASE = "https://data.elexon.co.uk/bmrs/api/v1"
CHUNK_DAYS = 7          # the by-event list refuses a window longer than 7 days
DETAIL_BATCH = 100      # message ids per /remit detail call


def _get_json(url: str, timeout: float = 60, tries: int = 3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r:
                return json.load(r)
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))


def fetch_window(date_from: str, date_to: str, get_json=_get_json) -> list[dict]:
    """Every latest-revision REMIT notice on the ten import assets whose event overlaps
    [date_from, date_to) (UTC dates), parsed. Elexon's by-event list returns notices whose event
    period overlaps the window, so a long outage that began earlier is caught too."""
    ids: list[int] = []
    start, end = date.fromisoformat(date_from), date.fromisoformat(date_to)
    for asset in sorted(_asset_to_leg()):
        d0 = start
        while d0 < end:
            d1 = min(d0 + timedelta(days=CHUNK_DAYS), end)
            url = (f"{BASE}/remit/list/by-event?from={d0}T00:00Z&to={d1}T00:00Z"
                   f"&assetId={asset}&latestRevisionOnly=true&format=json")
            ids += [m["id"] for m in get_json(url)["data"] if m["id"] not in ids]
            d0 = d1
    out = []
    for i in range(0, len(ids), DETAIL_BATCH):
        q = "&".join(f"messageId={j}" for j in ids[i:i + DETAIL_BATCH])
        out += [parse_notice(m) for m in get_json(f"{BASE}/remit?{q}&format=json")["data"]]
    return latest_revisions(out)


# ── store I/O + CLI ────────────────────────────────────────────────────────────────

def read_store(path: Path = STORE_PATH) -> dict:
    p = Path(path)
    return json.loads(p.read_text()) if p.exists() else empty_store()


def write_store(store: dict, path: Path = STORE_PATH) -> None:
    from engine.build_site import _atomic_write
    body = {"source": f"Elexon REMIT outage notices, {BASE}/remit (import assets in "
                      "data/interconnectors.json); latest revision of each notice",
            **store}
    _atomic_write(Path(path), json.dumps(body, indent=1) + "\n")


def availability(store: dict) -> Availability:
    return Availability(store["notices"])


# Notices are revised after the event (IFA's autumn works notice was revised on 1 Dec, back-dating
# its profile), so the daily append re-reads the last few weeks, and a week ahead.
REFETCH_DAYS = 28
AHEAD_DAYS = 7


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    cmd = args[0] if args else ""
    store = read_store()
    today = datetime.now(timezone.utc).date()
    if cmd == "backfill":
        start = args[1] if len(args) > 1 else str(today - timedelta(days=400))
        end = str(today + timedelta(days=AHEAD_DAYS))
    elif cmd == "append":
        if store["coverage"] is None:
            print("remit: empty store, run backfill first", file=sys.stderr)
            return 1
        start = str(min(date.fromisoformat(store["coverage"]["to"]), today)
                    - timedelta(days=REFETCH_DAYS))
        end = str(today + timedelta(days=AHEAD_DAYS))
    elif cmd == "validate":
        cov = store["coverage"]
        if cov is None:
            print("remit: empty store", file=sys.stderr)
            return 1
        try:
            guard_store(store, cov["from"], str(today - timedelta(days=1)))
        except Exception as e:  # GuardError
            print(f"remit store invalid: {e}", file=sys.stderr)
            return 1
        print(f"remit store ok: {len(store['notices'])} notices, {cov['from']}..{cov['to']}")
        return 0
    else:
        print("usage: python -m engine.remit backfill [YYYY-MM-DD] | append | validate",
              file=sys.stderr)
        return 2
    notices = fetch_window(start, end)
    store = merge(store, notices, start, end)
    write_store(store)
    print(f"remit: {len(notices)} notices for {start}..{end}; store {len(store['notices'])} "
          f"notices, {store['coverage']['from']}..{store['coverage']['to']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
