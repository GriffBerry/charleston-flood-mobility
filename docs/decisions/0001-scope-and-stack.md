# ADR-0001: Scope and stack

- Status: accepted
- Date: 2026-12-20

## Context
The question is how much coastal flooding disrupts Charleston's transportation, and how fast that exposure is growing. Framed as risk = exposure × sensitivity.

Recon on 2026-12-20 found:
- **Tides are robust.** NOAA CO-OPS 8665530 has verified hourly heights from 1921-10-01, 6-minute data from the mid-1990s, and keyless JSON/CSV endpoints.
- **Flights are available.** BTS on-time files come monthly (latest: Oct 2026). Charleston (CHS) is a small slice of each file.
- **Roads are blocked for automation.** SCDOT's hourly counts sit behind a portal whose robots.txt disallows everything except two map pages. A data request to SCDOT is planned, and yearly AADT is the documented fallback (ADR-0008, P5).

Data size: about 1M hourly tide rows, about 2.6M 6-minute rows, about 1M CHS flight rows across 2004–2026, and about 200k hourly weather rows. That is a few hundred MB after filtering, so laptop-sized.

## Decision
- **Tier 1 scope:** exposure (P1), flights (P2), site and README memo (P3), and scheduled refresh (P4). Roads, port, and the combined disruption estimate are Tier 2. Sea-level-rise scenarios, compounding, and storm pages are Tier 3.
- **Stack:**
  - Python 3.12, managed by `uv` (lockfile)
  - DuckDB as the warehouse file
  - dbt-duckdb for transforms (ADR-0004)
  - pandera for validation
  - statsmodels for regression
  - plain HTML with Vega-Lite for the site (ADR-0005)
  - GitHub Actions for CI and refresh
- **Quality bar:** ruff, mypy (strict on `src/`), pytest with a 90% coverage floor, and pre-commit. CI never touches the network; it runs on committed fixtures.

## Alternatives rejected
- **Spark, Airflow, a cloud warehouse:** the data fits in memory many times over. They would add operating cost and prove nothing.
- **A notebook-only analysis:** untestable. Notebooks here only call tested functions in `src/`.
