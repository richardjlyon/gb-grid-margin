# Margin call: data and scripts

The daily tables and the scripts behind the paper *Margin call: the rising cost of keeping Britain's lights on* (Richard Lyon, preprint, 30 November 2026): https://richardlyon.net/research/margin-call/

Every figure in the paper is measured or published, from public Elexon, NESO, ONS and EMR Delivery Body data. The paper's "How this was done" section gives the method; this folder lets anyone check it. The source data stay under their publishers' own terms (Elexon's BMRS licence, the NESO Open Data Licence, the Open Government Licence); the scripts are under this repository's MIT licence. NESO's annual transmission performance reports, also used, are published documents and are not copied here.

Run everything from this folder (`papers/margin-call/`) with `uv run --with pandas python scripts/<group>/<script>.py`. Large downloads go to `data/raw/`, which is not kept here (the REMIT notices alone are 340 MB).

## Where each of the paper's figures comes from

| In the paper | Script | Table |
|---|---|---|
| Balancing cost per MWh in 2026 prices (£3.28 in 2018, £15.99 in 2026), the constraint share (80% to 92%), thermal constraint volume, the power moved around the bottlenecks (3.4 to 13.9 TWh), NESO inertia (250 to 171 GVA.s) | `reliability/costs.py` | `daily_layers.csv`, `ons_cpi_d7bt.csv` |
| Frequency dips and spikes by year, winter and month; 22 December 2023 | `reliability/freq_summary.py`, `reliability/freq_by_month.py` | `freq_daily_v2.csv`, `freq_by_year.csv`, `freq_by_winter.csv`, `freq_by_month.csv`, `freq-2023-12-22-1308-1314.csv` |
| Gas available on summer weekday evenings (78-81% in 2018-20, about 65% in 2026; about 89% in winter) | `gas-availability/analyse.py` | `evening_peak_monthly.csv` |
| Gas available each evening of 2026 (the notices chart) | `gas-availability/evening_daily.py` | `gas-available-evening-daily-2026.csv` |
| The margin-notice days: shortfall, excluded generation, gas out, units running | `gas-availability/analyse.py`, `analyse_units.py`, `analyse_mix.py` | `notice_days.csv`, `notice_days_units.csv`, `notice_days_mix.csv`, `summers_compared.csv` |
| Notices by day and their stated figures; none from May 2023 to the end of 2024 | `margin-notices/table.py`, `margin-notices/charts.py` | `warnings_all.json`, `notice_figures.csv`, `daily.csv` |
| Evenings with a boundary flow more than 4,000 MW over its limit, 1 October to 27 November (8 in 2024, 20 in 2026) | `margin-notices/boundary_count.py` | `daily.csv` |
| Interconnector trading limits | `margin-notices/cap.py` | `ic_req.csv` |
| Capacity contracts: 9.7 GW with no agreement for 2029-30; in the 2029-30 auction 30 of 34 gas agreements, 16.3 of 18.1 GW, for one year | `capacity/cm_horizon.py` | `cm_register_cmu.csv` |
| Maintenance booked a year ahead (9.2, 7.9 and 12.3 GW for June 2025, 2026 and 2027) | `gas-availability/booked_ahead.py` | REMIT notices (`data/raw/`) |

## The tables (`data/`)

- `daily_layers.csv`: one row per day, April 2017 to November 2026: NESO outturn inertia (mean and minimum), balancing costs by category, constraint costs and volumes by type, demand (Elexon outturn). Built by `reliability/build_daily.py` from the NESO datasets that `reliability/fetch_neso.py` downloads, and this repository's `data/history/`.
- `ons_cpi_d7bt.csv`: ONS consumer price index, D7BT.
- `freq_daily_v2.csv`: one row per day, January 2018 to October 2026, from NESO's one-second System Frequency files (listed in `freq_resources.json`): seconds below 49.8 Hz and above 50.2 Hz, dips and spikes (each counted, however short), standard deviation, faulty readings. Built by `reliability/run_freq.py` with `freq.py` (early files' UK-local offsets converted to UTC; readings outside 45-55 Hz dropped).
- `freq_by_year.csv`, `freq_by_winter.csv` (November to February): the daily measures by year and winter, from `reliability/freq_summary.py`. `freq_by_month.csv`: dips and spikes per day, averaged by month, from `reliability/freq_by_month.py`.
- `freq-2023-12-22-1308-1314.csv`: one-second frequency, 13:08 to 13:14 UTC on 22 December 2023, from NESO System Frequency.
- `evening_peak_monthly.csv`: share of gas (CCGT) capacity declared available on weekday evenings, 17:00-20:00, by month, with planned, overrun and breakdown outages. From the REMIT rebuild (below), by `gas-availability/analyse.py`.
- `gas-available-evening-daily-2026.csv`: gas declared available at 17:00-20:00 each day from 1 June 2026, by `gas-availability/evening_daily.py`.
- `notice_days.csv`, `notice_days_units.csv`, `notice_days_mix.csv`, `summers_compared.csv`: each 2026 margin-notice day (shortfall, excluded generation, gas out by cause, wind, demand), every gas unit's state that evening, the generation mix, and summer evenings compared by year. By `gas-availability/analyse.py`, `analyse_units.py` and `analyse_mix.py`.
- `warnings_all.json`: Elexon's record of system warnings, downloaded by `margin-notices/fetch_hist.py`. `notice_figures.csv`: each margin notice's stated shortfall and excluded generation, by `margin-notices/charts.py`.
- `daily.csv`: one row per day from 9 May 2023: peak demand, the evening's minimum net interconnector flow and mean wind, the largest evening excess of NESO's day-ahead boundary flow over its limit, NESO's surplus forecast two days ahead, and whether a notice was issued. By `margin-notices/table.py` from `merged_nov.csv`, this repository's `data/history/` and two downloads made by `fetch_hist.py` (NESO Day Ahead Constraint Flows and Limits; Elexon OCNMFD).
- `merged_nov.csv`: Elexon generation and demand for November 2026, by `margin-notices/analyse.py`.
- `ic_req.csv`: NESO's interconnector trading requirements and auction results, downloaded by `margin-notices/fetch_hist.py`.
- `cm_register_cmu.csv`, `cm_derating.csv`: the Capacity Market Register (CMU file of 25 November 2026) and de-rating factors, from the EMR Delivery Body.
- `fuelhh_2026-11-26_29.csv`: generation by fuel for the days after this repository's store ended at the time, by `gas-availability/fetch_recent_mix.py`.

## The REMIT rebuild

`gas-availability/fetch_remit.py` downloads every gas REMIT revision, August 2017 to November 2026 (`latestRevisionOnly=false`). `gas-availability/rebuild.py` then gives each unit's declared availability as it stood at each moment: each revision counts from when it was published, withdrawn notices until they were withdrawn, small hot-weather reductions and mothballed periods left out. This reading follows the rules published in Kathryn Porter's *Retirement risks in the GB CCGT fleet* (Watt-Logic, November 2026); `compare.py` sets the result against her station figures. `booked_ahead.py` reads the same notices as they stood on 29 November of the year before.

## Tests

`uv run --with pandas --with pytest python -m pytest -q tests` inside `scripts/reliability/` and `scripts/gas-availability/`.
