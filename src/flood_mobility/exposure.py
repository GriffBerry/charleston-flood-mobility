"""Exposure (H1) and the NWS reproduction (H2), from the dbt marts.

Rules, fixed in docs/analysis-plan.md (sections 9-10 and the 2026-12-20 deviation entry):
- A year counts toward decade means only if at least 95% of its hours have a reading.
- Each year's flood hours are a range: hourly-height count (lower) to the count of clock hours
  whose 6-minute maximum reaches the threshold (upper, 1996+). Before 1996 the upper bound is
  the hourly count times the median upper/lower ratio of the 1996+ years, labelled extrapolated.
- Decade means carry a 90% bootstrap interval over the years in the decade.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

LEVELS = ("minor", "moderate", "major")
MIN_COMPLETENESS = 0.95
NWS_BAND = 2
NWS_PASS_SHARE = 0.90
NWS_YEARS = (1980, 2025)


@dataclass(frozen=True)
class ExposureResults:
    yearly: pd.DataFrame
    decades: pd.DataFrame
    nws: pd.DataFrame
    summary: dict[str, Any]


def read_marts(db_path: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    con = duckdb.connect(str(db_path))
    try:
        yearly = con.execute("select * from main.mart_exposure_yearly order by year").df()
        nws = con.execute("select * from main.mart_nws_comparison order by year").df()
    finally:
        con.close()
    return yearly, nws


def yearly_ranges(m: pd.DataFrame) -> pd.DataFrame:
    df = m.copy()
    df["completeness"] = df["hours_observed"] / df["hours_possible"]
    df["complete"] = df["completeness"] >= MIN_COMPLETENESS
    sixmin_ok = (df["sixmin_hours_observed"].fillna(0) / df["hours_possible"]) >= MIN_COMPLETENESS
    df["upper_method"] = np.where(sixmin_ok, "6-minute maximum", "extrapolated")
    overlap = df[sixmin_ok & df["complete"]]
    out = df[["year", "hours_possible", "hours_observed", "completeness", "complete"]].copy()
    out["upper_method"] = df["upper_method"]
    for lvl in LEVELS:
        lower = df[f"hours_{lvl}"].astype(float)
        upper6 = df[f"sixmin_hours_{lvl}"].astype(float)
        ok = overlap[f"hours_{lvl}"] > 0
        ratio = (
            float(
                np.median(overlap.loc[ok, f"sixmin_hours_{lvl}"] / overlap.loc[ok, f"hours_{lvl}"])
            )
            if ok.any()
            else 1.0
        )
        out[f"{lvl}_lower"] = lower
        out[f"{lvl}_upper"] = np.where(sixmin_ok, upper6, np.round(lower * ratio, 1))
        out[f"{lvl}_ratio_used"] = ratio
    out["annual_max_ft"] = df["annual_max_ft"]
    return out


def bootstrap_mean_ci(
    values: np.ndarray, reps: int, seed: int, level: float = 0.90
) -> tuple[float, float]:
    if len(values) == 0:
        return (float("nan"), float("nan"))
    rng = np.random.default_rng(seed)
    draws = rng.choice(values, size=(reps, len(values)), replace=True).mean(axis=1)
    a = (1 - level) / 2
    return float(np.quantile(draws, a)), float(np.quantile(draws, 1 - a))


def decade_table(yearly: pd.DataFrame, reps: int, seed: int, last_full_year: int) -> pd.DataFrame:
    df = yearly[yearly["complete"] & (yearly["year"] <= last_full_year)].copy()
    df["decade"] = (df["year"] // 10) * 10
    rows = []
    for key, g in df.groupby("decade"):
        decade = int(str(key))
        last = int(g["year"].max())
        row: dict[str, Any] = {
            "decade": decade,
            "label": f"{decade}s" if last >= decade + 9 else f"{decade}-{last % 100:02d}",
            "years": len(g),
        }
        for lvl in LEVELS:
            v = g[f"{lvl}_lower"].to_numpy(float)
            lo, hi = bootstrap_mean_ci(v, reps, seed)
            row[f"{lvl}_mean"] = float(v.mean())
            row[f"{lvl}_ci_lo"] = lo
            row[f"{lvl}_ci_hi"] = hi
            row[f"{lvl}_upper_mean"] = float(g[f"{lvl}_upper"].mean())
        rows.append(row)
    return pd.DataFrame(rows)


def nws_table(m: pd.DataFrame) -> pd.DataFrame:
    df = m.copy()
    df["diff"] = df["our_events"] - df["nws_events"]
    df["within_band"] = df["diff"].abs() <= NWS_BAND
    notes = []
    for r in df.itertuples():
        six = getattr(r, "sixmin_peak_events", None)
        if r.within_band:
            notes.append("")
        elif r.year in (1979, 1980, 1995, 1996):
            notes.append("NWS data-source change this year")
        elif r.our_method == "hourly peaks":
            notes.append("hourly peaks miss tops between readings (no CO-OPS high/low this year)")
        elif six is not None and not pd.isna(six) and abs(six - r.nws_events) <= NWS_BAND:
            notes.append(
                "CO-OPS high/low is a fitted curve; raw 6-minute peaks match NWS "
                f"({int(six)} vs {r.nws_events})"
            )
        else:
            notes.append("unexplained")
    df["note"] = notes
    return df


def summarize(
    yearly: pd.DataFrame, decades: pd.DataFrame, nws: pd.DataFrame, last_full_year: int
) -> dict[str, Any]:
    latest = yearly[yearly["year"] == last_full_year].iloc[0]
    eighties = decades[decades["decade"] == 1980].iloc[0]
    window = nws[(nws["year"] >= NWS_YEARS[0]) & (nws["year"] <= min(NWS_YEARS[1], last_full_year))]
    share = float(window["within_band"].mean())
    nws_2020s = nws[(nws["year"] >= 2020) & (nws["year"] <= last_full_year)]
    running = yearly[yearly["year"] == yearly["year"].max()].iloc[0]
    has_2020s = not nws_2020s.empty
    return {
        "last_full_year": int(last_full_year),
        "latest_minor_lower": float(latest["minor_lower"]),
        "latest_minor_upper": float(latest["minor_upper"]),
        "latest_upper_method": str(latest["upper_method"]),
        "eighties_minor_mean": float(eighties["minor_mean"]),
        "eighties_minor_ci": [float(eighties["minor_ci_lo"]), float(eighties["minor_ci_hi"])],
        "eighties_minor_upper_mean": float(eighties["minor_upper_mean"]),
        "multiple_low": float(latest["minor_lower"] / eighties["minor_upper_mean"]),
        "multiple_high": float(latest["minor_upper"] / eighties["minor_mean"]),
        "years_excluded_incomplete": [int(y) for y in yearly.loc[~yearly["complete"], "year"]],
        "nws_years": [int(window["year"].min()), int(window["year"].max())],
        "nws_share_within_band": share,
        "nws_pass": bool(share >= NWS_PASS_SHARE),
        "nws_unexplained_years": [
            int(y) for y in window.loc[window["note"] == "unexplained", "year"]
        ],
        "nws_missed_years": [int(y) for y in window.loc[~window["within_band"], "year"]],
        "nws_sixmin_share_within_band": float(
            ((window["sixmin_peak_events"] - window["nws_events"]).abs() <= NWS_BAND)[
                window["sixmin_peak_events"].notna()
            ].mean()
        ),
        "nws_2020s_mean_table": float(nws_2020s["nws_events"].mean()) if has_2020s else None,
        "nws_2020s_years": (
            [int(nws_2020s["year"].min()), int(nws_2020s["year"].max())] if has_2020s else None
        ),
        "ours_2020s_mean": float(nws_2020s["our_events"].mean()) if has_2020s else None,
        "running_year": int(running["year"]),
        "running_minor_lower": float(running["minor_lower"]),
    }


def run(db_path: Path, reps: int, seed: int) -> ExposureResults:
    marts, nws_m = read_marts(db_path)
    yearly = yearly_ranges(marts)
    full = yearly[yearly["hours_possible"] >= 8760]
    last_full_year = int(full["year"].max())
    decades = decade_table(yearly, reps, seed, last_full_year)
    nws = nws_table(nws_m)
    return ExposureResults(yearly, decades, nws, summarize(yearly, decades, nws, last_full_year))
