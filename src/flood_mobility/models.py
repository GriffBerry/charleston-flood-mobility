"""Flight-disruption models (analysis plan sections 5-9).

The main model has two sets of fixed effects: 168 local hour-of-week and ~275 year x month
dummies. Rather than building a 130k x 450 dummy matrix, we absorb them: weighted alternating
projections remove each set's group means until nothing changes (Frisch-Waugh-Lovell). WLS on
the demeaned data gives exactly the same coefficients as the full dummy regression; the
cluster-robust covariance is rescaled so its small-sample correction counts the absorbed
dummies. `tests/test_models.py` checks both against a statsmodels formula fit.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats

FE_COLUMNS = ("local_hour_of_week", "year_month")
CLUSTER = "iso_week"


@dataclass(frozen=True)
class Design:
    """The rows and arrays one model uses, after dropping incomplete rows."""

    y: np.ndarray
    x: np.ndarray
    w: np.ndarray
    fe: list[np.ndarray]
    clusters: np.ndarray
    names: list[str]
    n_fe_levels: int
    index: pd.Index


@dataclass
class Fit:
    name: str
    outcome: str
    names: list[str]
    coef: np.ndarray
    se: np.ndarray
    ci_lo: np.ndarray
    ci_hi: np.ndarray
    pvalue: np.ndarray
    n: int
    clusters: int
    level: float
    cov_type: str
    boot_lo: np.ndarray | None = None
    boot_hi: np.ndarray | None = None
    extra: dict[str, float] = field(default_factory=dict)

    def table(self) -> pd.DataFrame:
        df = pd.DataFrame(
            {
                "model": self.name,
                "outcome": self.outcome,
                "term": self.names,
                "coef": self.coef,
                "se": self.se,
                "ci_lo": self.ci_lo,
                "ci_hi": self.ci_hi,
                "p": self.pvalue,
                "n_hours": self.n,
                "n_clusters": self.clusters,
                "cov": self.cov_type,
            }
        )
        df["boot_lo"] = self.boot_lo if self.boot_lo is not None else np.nan
        df["boot_hi"] = self.boot_hi if self.boot_hi is not None else np.nan
        return df


def codes(s: pd.Series) -> np.ndarray:
    out: np.ndarray = pd.factorize(s, sort=True)[0]
    return out


def demean(
    a: np.ndarray, fe: Sequence[np.ndarray], w: np.ndarray, tol: float = 1e-10, max_iter: int = 500
) -> np.ndarray:
    """Remove weighted group means for every FE set, alternating until convergence.

    a: (n, k). Each fe[j]: integer codes 0..G_j-1. Returns the residualized copy.
    """
    out = a.astype(float).copy()
    wsum = [np.bincount(g, weights=w) for g in fe]
    for _ in range(max_iter):
        biggest = 0.0
        for g, ws in zip(fe, wsum, strict=True):
            safe = np.where(ws > 0, ws, 1.0)
            for j in range(out.shape[1]):
                means = np.bincount(g, weights=w * out[:, j], minlength=len(ws)) / safe
                step = means[g]
                out[:, j] -= step
                biggest = max(biggest, float(np.max(np.abs(step))))
        if biggest < tol:
            return out
    raise RuntimeError("fixed-effect demeaning did not converge")


def design(
    panel: pd.DataFrame,
    outcome: str,
    regressors: Sequence[str],
    weight: str,
    fe_columns: Sequence[str] = FE_COLUMNS,
    cluster: str = CLUSTER,
) -> Design:
    cols = [outcome, *regressors, weight, *fe_columns, cluster]
    df = panel[cols].dropna()
    df = df[df[weight] > 0]
    fe = [codes(df[c]) for c in fe_columns]
    return Design(
        y=df[outcome].to_numpy(float),
        x=df[list(regressors)].to_numpy(float),
        w=df[weight].to_numpy(float),
        fe=fe,
        clusters=codes(df[cluster]),
        names=list(regressors),
        n_fe_levels=sum(int(g.max()) + 1 for g in fe if len(g)) - max(len(fe) - 1, 0),
        index=df.index,
    )


def _solve(d: Design, w: np.ndarray) -> np.ndarray:
    a = demean(np.column_stack([d.y, d.x]), d.fe, w)
    sw = np.sqrt(w)[:, None]
    beta, *_ = np.linalg.lstsq(a[:, 1:] * sw, a[:, 0] * sw[:, 0], rcond=None)
    out: np.ndarray = beta
    return out


MIN_ROWS = 30


def _empty(name: str, outcome: str, names: list[str], n: int, level: float, cov: str) -> Fit:
    nan = np.full(len(names), np.nan)
    return Fit(name, outcome, names, nan, nan, nan, nan, nan, n, 0, level, cov)


def fit(
    name: str,
    panel: pd.DataFrame,
    outcome: str,
    regressors: Sequence[str],
    weight: str,
    level: float = 0.90,
    cov: str = "cluster",
    hac_lags: int = 48,
) -> Fit:
    """Fit one model. Terms with no variation left after the fixed effects (a flag that never
    occurs in the rows used) can't be estimated: they are reported as NaN, not dropped silently.
    """
    d = design(panel, outcome, regressors, weight)
    names = list(regressors)
    if len(d.y) < MIN_ROWS:
        return _empty(name, outcome, names, len(d.y), level, cov)
    a = demean(np.column_stack([d.y, d.x]), d.fe, d.w)
    est = np.abs(a[:, 1:]).max(axis=0) > 1e-9
    if not est.any():
        return _empty(name, outcome, names, len(d.y), level, cov)
    model = sm.WLS(a[:, 0], a[:, 1:][:, est], weights=d.w)
    n, k = len(d.y), int(est.sum())
    if cov == "cluster":
        res = model.fit(cov_type="cluster", cov_kwds={"groups": d.clusters})
        # statsmodels' correction uses K = k; the dummy regression has K = k + absorbed levels.
        k_full = k + d.n_fe_levels
        scale = (n - k) / (n - k_full)
        g = int(d.clusters.max()) + 1
        dof = g - 1
    else:  # Newey-West HAC on the time-ordered rows (robustness 5)
        res = model.fit(cov_type="HAC", cov_kwds={"maxlags": hac_lags})
        scale, g, dof = 1.0, 0, n - k - d.n_fe_levels
    params = np.full(len(names), np.nan)
    se = np.full(len(names), np.nan)
    params[est] = np.asarray(res.params)
    se[est] = np.sqrt(np.diag(np.asarray(res.cov_params())) * scale)
    t = stats.t.ppf(0.5 + level / 2, dof)
    with np.errstate(invalid="ignore", divide="ignore"):
        pval = 2 * stats.t.sf(np.abs(params / se), dof)
    return Fit(
        name=name,
        outcome=outcome,
        names=names,
        coef=params,
        se=se,
        ci_lo=params - t * se,
        ci_hi=params + t * se,
        pvalue=pval,
        n=n,
        clusters=g,
        level=level,
        cov_type=cov,
    )


def bootstrap(
    f: Fit,
    panel: pd.DataFrame,
    regressors: Sequence[str],
    weight: str,
    reps: int,
    seed: int,
) -> Fit:
    """Week-block (pairs cluster) bootstrap: resample ISO weeks with replacement. Drawing a
    week twice is the same as doubling its weights, so each replicate is a reweighted fit."""
    d = design(panel, f.outcome, regressors, weight)
    est = ~np.isnan(f.coef)
    if f.n < MIN_ROWS or not est.any():
        return f
    d = Design(d.y, d.x[:, est], d.w, d.fe, d.clusters, d.names, d.n_fe_levels, d.index)
    g = int(d.clusters.max()) + 1
    rng = np.random.default_rng(seed)
    draws = np.empty((reps, int(est.sum())))
    for r in range(reps):
        counts = np.bincount(rng.integers(0, g, size=g), minlength=g)
        w = d.w * counts[d.clusters]
        keep = w > 0
        sub = Design(
            y=d.y[keep],
            x=d.x[keep],
            w=w[keep],
            fe=[codes(pd.Series(fe[keep])) for fe in d.fe],
            clusters=d.clusters[keep],
            names=d.names,
            n_fe_levels=0,
            index=d.index[keep],
        )
        draws[r] = _solve(sub, sub.w)
    a = (1 - f.level) / 2
    f.boot_lo = np.full(len(f.names), np.nan)
    f.boot_hi = np.full(len(f.names), np.nan)
    f.boot_lo[est] = np.quantile(draws, a, axis=0)
    f.boot_hi[est] = np.quantile(draws, 1 - a, axis=0)
    return f


def holm(p: Sequence[float]) -> np.ndarray:
    """Holm-Bonferroni adjusted p-values."""
    arr = np.asarray(p, float)
    order = np.argsort(arr)
    m = len(arr)
    adj = np.empty(m)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * arr[i]))
        adj[i] = running
    return adj


def verdict(lo: float, hi: float, band: float) -> str:
    """Decision rule, analysis plan section 6 (band in outcome units)."""
    if lo > 0 or hi < 0:
        return "effect"
    if lo >= -band and hi <= band:
        return "no effect"
    return "inconclusive"
