"""Measure how often the live solar cross-check would trip on good data.

The guard compares NESO's embedded solar FORECAST, as it stood at build time, with
PV_Live's measured outturn. So this pairs NESO's archived forecasts (the last one issued
within about an hour of each half-hour) with PV_Live. The settled embedded store is no
substitute: it is a retrospective estimate and agrees with PV_Live far better than the
forecast the build actually sees.

Both feeds label a half-hour by its END (NESO 18:30 is settlement period 37, 18:00-18:30).

    uv run python -m scripts.calibrate_solar_guard
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from engine import grid_engine as ge

ARCHIVES = {2025: "fc13df13-2dad-4a1c-b9e3-4569efba4955",
            2026: "31861619-0b86-47ba-bac2-d008a760af54"}
HALF_HOUR = timedelta(minutes=30)


def _get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=180) as r:
        return json.load(r)


def forecasts() -> dict[datetime, int]:
    """Half-hour end (UTC) -> solar MW in the latest forecast issued around that time."""
    best: dict[datetime, tuple[str, int]] = {}
    for year, rid in ARCHIVES.items():
        for m in range(1, 13):
            a, z = f"{year}-{m:02d}-01", f"{year + m // 12}-{m % 12 + 1:02d}-01"
            # monthly: NESO's SQL endpoint caps a reply at 32,000 rows
            sql = (f'SELECT "DATE_GMT" AS d, "TIME_GMT"::text AS t, "EMBEDDED_SOLAR_FORECAST" AS mw, '
                   f'"Forecast_Datetime" AS issued FROM "{rid}" '
                   f"WHERE \"DATE_GMT\" >= '{a}' AND \"DATE_GMT\" < '{z}' "
                   f'AND "EMBEDDED_SOLAR_FORECAST" > 0 '
                   f'AND ("DATE_GMT" + "TIME_GMT"::time) - "Forecast_Datetime"::timestamp '
                   f"BETWEEN interval '-35 minutes' AND interval '65 minutes'")
            url = f"{ge.NESO}/datastore_search_sql?sql={urllib.parse.quote(sql)}"
            for r in _get(url)["result"]["records"]:
                k = datetime.fromisoformat(f"{r['d'][:10]}T{r['t'][:5]}")
                if k not in best or r["issued"] > best[k][0]:
                    best[k] = (r["issued"], r["mw"])
    return {k: mw for k, (_, mw) in best.items()}


def outturn() -> dict[datetime, float]:
    """Half-hour end (UTC) -> PV_Live national MW."""
    out: dict[datetime, float] = {}
    for year in ARCHIVES:                         # one long request times out
        body = _get(f"{ge.PVLIVE}/gsp/0?start={year}-01-01T00:00:00&end={year}-12-31T23:59:59")
        out.update({datetime.fromisoformat(t[:16]): mw for _, t, mw in body["data"] if mw is not None})
    return out


def main() -> None:
    neso, pv = forecasts(), outturn()
    for offset, label in ((0, "same half-hour"), (-1, "PV_Live one half-hour behind")):
        pairs = [(mw, pv[k + offset * HALF_HOUR]) for k, mw in neso.items() if k + offset * HALF_HOUR in pv]
        print(f"\n{label}: {len(pairs)} half-hours")
        for floor in (1000, 1500, 2000, 2500, 3000, 3500, 4000):
            trips = sum(1 for n, p in pairs if abs(n - p) > max(ge.SOLAR_CROSSCHECK_TOL * p, floor))
            mark = "  <- in force" if floor == ge.SOLAR_CROSSCHECK_MIN_GAP_MW else ""
            print(f"  gap > 50% and > {floor} MW: {trips:4d} trip ({trips / len(pairs):.2%}){mark}")


if __name__ == "__main__":
    main()
