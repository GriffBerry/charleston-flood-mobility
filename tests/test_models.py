import numpy as np
import pandas as pd
import pytest
import statsmodels.formula.api as smf

from flood_mobility import models


def synthetic(n_weeks: int = 60, seed: int = 1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    hours = pd.date_range("2020-01-06", periods=n_weeks * 168, freq="h")
    df = pd.DataFrame({"hour": hours})
    df["local_hour_of_week"] = df["hour"].dt.day_of_week * 24 + df["hour"].dt.hour
    df["year_month"] = df["hour"].dt.strftime("%Y-%m")
    df["iso_week"] = df["hour"].dt.strftime("%G-W%V")
    df["tide"] = (rng.random(len(df)) < 0.05).astype(float)
    df["rain"] = (rng.random(len(df)) < 0.1).astype(float)
    df["w"] = rng.integers(1, 6, len(df)).astype(float)
    how = df["local_hour_of_week"].to_numpy() / 168
    df["y"] = 0.1 + 0.2 * df["rain"] + 0.0 * df["tide"] + 0.1 * how + rng.normal(0, 0.1, len(df))
    return df


def test_absorbed_fe_matches_dummy_regression() -> None:
    df = synthetic()
    f = models.fit("t", df, "y", ["tide", "rain"], "w")
    full = smf.wls(
        "y ~ tide + rain + C(local_hour_of_week) + C(year_month)", data=df, weights=df["w"]
    ).fit(cov_type="cluster", cov_kwds={"groups": models.codes(df["iso_week"])})
    assert f.coef == pytest.approx(full.params[["tide", "rain"]].to_numpy(), abs=1e-8)
    assert f.se == pytest.approx(full.bse[["tide", "rain"]].to_numpy(), rel=1e-6)
    assert f.clusters == df["iso_week"].nunique()


def test_bootstrap_brackets_truth() -> None:
    df = synthetic(n_weeks=40)
    f = models.fit("t", df, "y", ["tide", "rain"], "w")
    models.bootstrap(f, df, ["tide", "rain"], "w", reps=60, seed=3)
    assert f.boot_lo is not None and f.boot_hi is not None
    assert f.boot_lo[1] < 0.2 < f.boot_hi[1]
    assert f.boot_lo[0] < 0.0 < f.boot_hi[0]


def test_hac_runs_and_is_positive() -> None:
    df = synthetic(n_weeks=10)
    f = models.fit("t", df, "y", ["tide", "rain"], "w", cov="hac", hac_lags=5)
    assert (f.se > 0).all()
    assert f.table()["cov"].iloc[0] == "hac"


def test_demean_raises_when_not_converging() -> None:
    a = np.arange(6, dtype=float).reshape(-1, 1)
    fe = [np.array([0, 0, 1, 1, 2, 2]), np.array([0, 1, 0, 1, 0, 1])]
    with pytest.raises(RuntimeError):
        models.demean(a, fe, np.ones(6), tol=-1.0, max_iter=2)


def test_holm() -> None:
    adj = models.holm([0.01, 0.04, 0.03, 0.5])
    assert adj.tolist() == pytest.approx([0.04, 0.09, 0.09, 0.5])


@pytest.mark.parametrize(
    ("lo", "hi", "expected"),
    [
        (0.001, 0.02, "effect"),
        (-0.03, -0.001, "effect"),
        (-0.01, 0.015, "no effect"),
        (-0.01, 0.03, "inconclusive"),
    ],
)
def test_verdict(lo: float, hi: float, expected: str) -> None:
    assert models.verdict(lo, hi, 0.02) == expected
