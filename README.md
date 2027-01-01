<div align="center">

<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.png">
    <img alt="GB Grid Margin — Britain's electricity grid reliability, live" src="docs/assets/hero-light.png" width="900">
  </picture>
</h1>

**A live public monitor reading Great Britain's electricity grid for reliability — not how clean the power is, but whether you can count on it.<br>Every figure traces directly to Elexon, NESO, or DUKES. Nothing is modelled.**

[![Live Site](https://img.shields.io/badge/live-gridmargin.co.uk-8F2427?style=flat-square)](https://gridmargin.co.uk)
[![Python](https://img.shields.io/badge/python-3.12%2B-141413?style=flat-square&logo=python&logoColor=white)](pyproject.toml)
[![Data Sources](https://img.shields.io/badge/data-Elexon%20%C2%B7%20NESO%20%C2%B7%20DUKES-1C3554?style=flat-square)](engine/NOTES.md)

**[Live Monitor](https://gridmargin.co.uk) · [Methodology](https://gridmargin.co.uk/methodology) · [Engine Notes](engine/NOTES.md)**

[How it works](#how-it-works) · [Quickstart](#quickstart) · [Data sources](#data-sources) · [What it does not do](#what-it-does-not-do) · [About](#about)

<code>uv sync && uv run python -m engine.grid_engine</code>

<br><br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/gb-grid-margin-architecture-dark.png">
  <img src="docs/assets/gb-grid-margin-architecture-light.png" alt="GB Grid Margin hybrid architecture: Elexon BMRS and NESO/DUKES feeding a daily settled FUELHH history store alongside direct 5-minute in-browser CORS fetches of FUELINST" width="900">
</picture>

</div>

<br>

## How it works

GB Grid Margin separates **firm, dispatchable power** (gas, nuclear, biomass — available regardless of the weather) from **weather-dependent supply and interruptible imports** (wind, solar, interconnectors — which fall away together during a cold, still European anticyclone).

It runs on a two-layer hybrid architecture with zero backend proxy:

- **History layer (daily settled):** A scheduled job pulls settled half-hourly generation (`FUELHH`), interconnector flows, and demand from Elexon, appends to an immutable annual store (`data/history/fuelhh_YYYY.csv`, back to 2016-01-01), validates against `known_gaps.csv`, and writes static JSON for the dashboard.
- **Live layer (in-browser, ~5 min):** Because Elexon's BMRS Insights API (`data.elexon.co.uk`) sends `Access-Control-Allow-Origin: *`, the browser fetches 5-minute `FUELINST` generation and `SYSWARN` scarcity notices directly — falling back to build-written `latest.json` if the feed stalls.

---

## Quickstart

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync                                   # create the environment
uv run python -m engine.grid_engine       # print the live grid verdict
uv run python -m engine.history append    # append newly-settled half-hours to the store
uv run python -m engine.history validate  # verify counts, known gaps, and zero duplicates
uv run pytest                             # run methodology guards and tests
```

---

## Data sources

| Feed / dataset | Layer | Purpose |
|---|---|---|
| **Elexon `FUELINST`** | Live (~5 min) | Real-time transmission generation by fuel type and interconnector (`INT*`) |
| **Elexon `SYSWARN`** | Live | Active Electricity Margin Notice (EMN) and Capacity Market Notice (CMN) lamp |
| **Elexon `FUELHH`** | Daily settled | Append-only half-hourly generation history back to 2016-01-01 |
| **NESO embedded solar** | Live & daily | Embedded solar estimate (cross-checked at build time against Sheffield Solar PV_Live) |
| **DUKES Table 6.2** | Reference | Installed wind and solar nameplate capacity (`data/nameplate.json`, `data/nameplate_series.json`) |

---

## What it does not do

- **Zero modelling or forecasting.** Every figure on [gridmargin.co.uk](https://gridmargin.co.uk) is measured from official feeds; forward system stress-testing lives in **[GridSim](https://gridsim.co.uk)**.
- **No silent bad pulls.** Build-time checks reject implausible values and unexpected gaps rather than publishing broken snapshots. Open methodology notes live in [`engine/NOTES.md`](engine/NOTES.md).

---

## About

Built by **Richard Lyon** — energy economist, former energy executive, and author of [*The Energy Trap*](https://richardlyon.net/).

GB Grid Margin is part of an open-model suite on the GB electricity system alongside **[The Subsidy Clock](https://subsidyclock.co.uk)** (policy cost), **[GridSim](https://gridsim.co.uk)** (40-year system simulator), and the **[Affordable Energy Report Series](https://richardlyon.net/programmes/affordable-energy/)**.

Published research and essays live at **[richardlyon.net](https://richardlyon.net/)**. For speaking or independent advisory enquiries, see **[richardlyon.net/consulting](https://richardlyon.net/consulting/)**.
