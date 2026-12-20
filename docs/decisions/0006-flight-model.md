# ADR-0006: Flight model: absorbed fixed effects, clustered errors, week-block bootstrap

- Status: accepted
- Date: 2026-12-20 (before any flight result was computed)

## Context
The pre-registered model (analysis plan section 5) regresses the hourly share of disrupted CHS departures on a tide flag, five weather flags and a holiday flag, with 168 local hour-of-week and roughly 275 year×month fixed effects, weighted by scheduled departures, clustered by ISO week, plus a 2,000-replicate week-block bootstrap. With ~130,000 hours, a dummy matrix is ~130,000 × 450: slow to fit once, far too slow 2,000 times.

## Decision
- **Absorb the fixed effects** with weighted alternating projections (Frisch-Waugh-Lovell): remove the weighted mean of each hour-of-week, then each year×month, and repeat until nothing changes. WLS on the demeaned data gives exactly the dummy regression's coefficients.
- **Standard errors** come from statsmodels' cluster-robust covariance on the demeaned data, rescaled so the small-sample correction counts the absorbed dummies. `tests/test_models.py` checks coefficients and standard errors against a statsmodels formula fit with explicit dummies.
- **Bootstrap** resamples ISO weeks with replacement. A week drawn twice is the same as doubling its weights, so each replicate is a reweighted fit; weeks drawn zero times drop out.
- **Unestimable terms** (a flag that never occurs in the rows a model uses) are reported as NaN, never dropped silently.
- **Decision rule** (plan section 6) uses the wider of the analytic and bootstrap 90% intervals.

## Alternatives rejected
- **linearmodels / pyfixest:** both absorb fixed effects well, but they add a dependency to do what 40 tested lines do, and the plan names statsmodels.
- **Logit per flight:** the plan's unit is the hour; a share regression keeps effects in percentage points, which is what an operations reader uses.

## Consequences
The main model fits in seconds; the bootstrap takes minutes, so it runs for the main and no-weather models only (logged in the plan's Deviations).
