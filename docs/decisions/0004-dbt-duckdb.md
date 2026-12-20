# ADR-0004: dbt-duckdb for transforms

- Status: accepted
- Date: 2026-12-20

## Context
The joins are simple but easy to get subtly wrong. Tides, weather and flights must line up on one UTC hourly spine, and each source has its own time zone, cadence and gaps. Reviewers should be able to see lineage and tests for every mart.

## Decision
- Use dbt-duckdb with three layers:
  - `staging` (one model per source, typed and renamed)
  - `intermediate` (the hourly spine, per-source hourly aggregates, event flags)
  - `marts` (yearly exposure, the NWS comparison, the flight analysis panel)
- Generic tests cover `unique` and `not_null` on spine keys plus accepted ranges. Singular tests cover the hard cases: no duplicate UTC hours across DST, and a spine with no gaps.
- CI runs `dbt build` against committed fixtures. dbt's docs give the lineage graph.

## Alternatives rejected
- **Plain SQL files run by Python.** Lighter, but we would rebuild dbt's dependency order, tests and docs by hand.
- **pandas only.** Fine for the analysis, but the warehouse joins are easier to review as SQL with tests next to them.

## Cost
dbt is one more tool to learn and pin. It earned its place in the sister project (ai-labor-signal, ADR-0004), and reusing it keeps both repos consistent.
