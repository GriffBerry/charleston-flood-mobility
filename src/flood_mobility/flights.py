"""H3 and H4: do tidal flood hours disrupt CHS flights once weather is controlled for?

Every model here is listed in docs/analysis-plan.md (sections 5-8). Shares are modelled on
the 0-1 scale and reported in percentage points (x100); mean delay stays in minutes.
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from flood_mobility import models
from flood_mobility.config import EventsConfig

WEATHER = ("heavy_rain", "high_wind", "ifr", "thunder", "tropical")
MAIN = ("tide_flood", *WEATHER, "holiday")
COVID = (pd.Timestamp("2020-03-01"), pd.Timestamp("2021-07-01"))


@dataclass(frozen=True)
class Spec:
    name: str
    outcome: str
    terms: tuple[str, ...]
    weight: str
    label: str
    rows: str = "all"  # all | no_tropical_window | no_covid
    cov: str = "cluster"
    bootstrap: bool = False
    tide_term: str = "tide_flood"


def dose_terms(bins: Sequence[float]) -> list[tuple[str, float, float]]:
    """Dummy names and [lo, hi) edges for the dose-response bins; below bins[0] is reference."""
    edges = [*bins, float("inf")]
    return [
        (f"tide_{lo:.2f}_{'up' if hi == float('inf') else f'{hi:.2f}'}", lo, hi)
        for lo, hi in itertools.pairwise(edges)
    ]


def prepare(panel: pd.DataFrame, cfg: EventsConfig) -> pd.DataFrame:
    df = panel.copy()
    df["hour_utc"] = pd.to_datetime(df["hour_utc"])
    has_dep = df["dep_scheduled"].fillna(0) > 0
    df["dep_share"] = np.where(has_dep, df["dep_disrupted"] / df["dep_scheduled"], np.nan)
    df["cancel_share"] = np.where(has_dep, df["dep_cancelled"] / df["dep_scheduled"], np.nan)
    has_arr = df["arr_scheduled"].fillna(0) > 0
    df["arr_share"] = np.where(has_arr, df["arr_disrupted"] / df["arr_scheduled"], np.nan)
    df["dep_operated"] = df["dep_scheduled"].fillna(0) - df["dep_cancelled"].fillna(0)

    def flag(level: pd.Series, lo: float, hi: float = float("inf")) -> pd.Series:
        out = ((level >= lo) & (level < hi)).astype(float)
        return out.where(level.notna())

    df["tide_flood"] = flag(df["tide_ft"], cfg.flood_ft)
    df["tide_flood_minus_364d"] = flag(df["tide_ft_minus_364d"], cfg.flood_ft)
    df["tide_flood_plus_364d"] = flag(df["tide_ft_plus_364d"], cfg.flood_ft)
    df["tide_flood_lead_48h"] = flag(df["tide_ft_lead_48h"], cfg.flood_ft)
    lo, hi = cfg.placebo_subflood_ft
    df["tide_subflood"] = flag(df["tide_ft"], lo, hi)
    six = df["tide_6min_max_ft"].where(df["tide_6min_obs"].fillna(0) >= 8)
    df["tide_flood_6min"] = flag(six, cfg.flood_ft)
    for name, b_lo, b_hi in dose_terms(cfg.dose_bins_ft):
        df[name] = flag(df["tide_ft"], b_lo, b_hi)
    no_wx = df["wx_obs"].isna()
    for c in (*WEATHER, "heavy_rain_metar", "lifr"):
        if c == "tropical":
            df[c] = df[c].astype(float)  # from HURDAT2, defined for every hour
        else:
            df[c] = df[c].astype(float).where(~no_wx)
    df["holiday"] = df["holiday"].astype(float)
    return df


def specs(cfg: EventsConfig) -> list[Spec]:
    main = MAIN
    dose = tuple(t for t, _, _ in dose_terms(cfg.dose_bins_ft))

    def swap(old: str, new: str, terms: tuple[str, ...] = main) -> tuple[str, ...]:
        return tuple(new if t == old else t for t in terms)

    w = "dep_scheduled"
    return [
        Spec("main", "dep_share", main, w, "Main model (weather controls)", bootstrap=True),
        Spec(
            "no_weather",
            "dep_share",
            ("tide_flood", "holiday"),
            w,
            "Same, without weather controls",
            bootstrap=True,
        ),
        Spec("dose", "dep_share", (*dose, *WEATHER, "holiday"), w, "Dose-response (tide bins)"),
        Spec(
            "placebo_minus_364d",
            "dep_share",
            swap("tide_flood", "tide_flood_minus_364d"),
            w,
            "Placebo: tide from 364 days earlier",
            tide_term="tide_flood_minus_364d",
        ),
        Spec(
            "placebo_plus_364d",
            "dep_share",
            swap("tide_flood", "tide_flood_plus_364d"),
            w,
            "Placebo: tide from 364 days later",
            tide_term="tide_flood_plus_364d",
        ),
        Spec(
            "placebo_subflood",
            "dep_share",
            swap("tide_flood", "tide_subflood"),
            w,
            "Placebo: sub-flood high water (6.0-6.9 ft)",
            tide_term="tide_subflood",
        ),
        Spec(
            "placebo_lead_48h",
            "dep_share",
            swap("tide_flood", "tide_flood_lead_48h"),
            w,
            "Placebo: tide 48 h in the future",
            tide_term="tide_flood_lead_48h",
        ),
        Spec(
            "rob_drop_tropical",
            "dep_share",
            tuple(t for t in main if t != "tropical"),
            w,
            "Robustness: drop hours within 24 h of a tropical system",
            rows="no_tropical_window",
        ),
        Spec(
            "rob_6min",
            "dep_share",
            swap("tide_flood", "tide_flood_6min"),
            w,
            "Robustness: 6-minute maximum in the hour",
            tide_term="tide_flood_6min",
        ),
        Spec(
            "rob_metar_rain",
            "dep_share",
            swap("heavy_rain", "heavy_rain_metar"),
            w,
            "Robustness: heavy rain from METAR intensity",
        ),
        Spec("rob_hac", "dep_share", main, w, "Robustness: Newey-West HAC (48 lags)", cov="hac"),
        Spec(
            "rob_no_covid",
            "dep_share",
            main,
            w,
            "Robustness: exclude Mar 2020 - Jun 2021",
            rows="no_covid",
        ),
        Spec("arrivals", "arr_share", main, "arr_scheduled", "Secondary: arrivals disrupted"),
        Spec("cancellations", "cancel_share", main, w, "Secondary: departures cancelled"),
        Spec(
            "mean_delay",
            "dep_mean_delay_min",
            main,
            "dep_operated",
            "Secondary: mean departure delay (min)",
        ),
    ]


def rows_for(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    if rule == "no_tropical_window":
        return df[~df["tropical_window"].astype(bool)]
    if rule == "no_covid":
        return df[(df["hour_utc"] < COVID[0]) | (df["hour_utc"] >= COVID[1])]
    return df


def run_models(
    df: pd.DataFrame, cfg: EventsConfig, reps: int | None = None
) -> tuple[pd.DataFrame, dict[str, models.Fit]]:
    fits: dict[str, models.Fit] = {}
    tables = []
    for s in specs(cfg):
        data = rows_for(df, s.rows)
        f = models.fit(s.name, data, s.outcome, s.terms, s.weight, cfg.ci_level, cov=s.cov)
        if s.bootstrap:
            models.bootstrap(
                f, data, s.terms, s.weight, reps or cfg.bootstrap_replicates, cfg.bootstrap_seed
            )
        fits[s.name] = f
        t = f.table()
        t["label"] = s.label
        t["tide_term"] = s.tide_term
        tables.append(t)
    out = pd.concat(tables, ignore_index=True)
    scale = np.where(out["outcome"] == "dep_mean_delay_min", 1.0, 100.0)
    for c in ("coef", "se", "ci_lo", "ci_hi", "boot_lo", "boot_hi"):
        out[c] = out[c] * scale
    out["units"] = np.where(scale == 1.0, "minutes", "pp")
    is_main_wx = (out["model"] == "main") & out["term"].isin(WEATHER)
    out["p_holm"] = np.nan
    out.loc[is_main_wx, "p_holm"] = models.holm(out.loc[is_main_wx, "p"].tolist())
    return out, fits


def event_study(df: pd.DataFrame, flags: Sequence[str], reps: int, seed: int) -> pd.DataFrame:
    """Each flagged hour vs the same local hour-of-week 1 and 2 weeks before and after, using
    only comparison hours without that flag and without a holiday (analysis plan section 5).

    The panel is a gap-free UTC hourly spine (a dbt test checks it), so "one week earlier" is
    168 rows back; across a DST change the local hour-of-week drifts by one, so we also try the
    neighbouring row and keep the one whose local hour-of-week matches.
    """
    d = df.sort_values("hour_utc").reset_index(drop=True)
    n = len(d)
    how = d["local_hour_of_week"].to_numpy()
    hol = d["holiday"].to_numpy(float)
    y = d["dep_share"].to_numpy(float)
    sched = d["dep_scheduled"].fillna(0).to_numpy(float)
    week = models.codes(d["iso_week"])
    rows = []
    for flag in flags:
        fl = d[flag].to_numpy(float)
        ev = np.flatnonzero((fl == 1) & (hol == 0) & (sched > 0))
        ctrl_sum = np.zeros(len(ev))
        ctrl_n = np.zeros(len(ev))
        for k in (-2, -1, 1, 2):
            found = np.full(len(ev), -1)
            for adj in (0, -1, 1):
                c = ev + 168 * k + adj
                ok = (found < 0) & (c >= 0) & (c < n)
                cc = np.clip(c, 0, n - 1)
                match = ok & (how[cc] == how[ev])
                found = np.where(match, cc, found)
            fc = np.clip(found, 0, n - 1)
            valid = (found >= 0) & (fl[fc] == 0) & (hol[fc] == 0) & ~np.isnan(y[fc])
            ctrl_sum += np.where(valid, y[fc], 0.0)
            ctrl_n += valid
        keep = ctrl_n >= 2
        if not keep.any():
            continue
        e = ev[keep]
        dd = y[e] - ctrl_sum[keep] / ctrl_n[keep]
        ww = sched[e]
        wk = models.codes(pd.Series(week[e]))
        g = int(wk.max()) + 1
        rng = np.random.default_rng(seed)
        draws = np.empty(reps)
        for i in range(reps):
            cnt = np.bincount(rng.integers(0, g, size=g), minlength=g)[wk]
            draws[i] = np.average(dd, weights=ww * cnt)
        lo, hi = np.quantile(draws, [0.05, 0.95])
        rows.append(
            {
                "flag": flag,
                "event_hours": len(dd),
                "weeks": g,
                "diff_pp": 100 * float(np.average(dd, weights=ww)),
                "ci_lo_pp": 100 * float(lo),
                "ci_hi_pp": 100 * float(hi),
            }
        )
    return pd.DataFrame(rows)


def delay_causes(db_path: Path, flood_ft: float) -> pd.DataFrame:
    """Delay minutes by BTS cause, all CHS departures vs those in tidal flood hours (described,
    not modelled: analysis plan section 4)."""
    con = duckdb.connect(str(db_path))
    try:
        return con.execute(
            f"""
            with f as (
                select b.*, coalesce(t.water_level_ft >= {flood_ft}, false) as tide_flood
                from main.stg_bts_flights b
                left join main.stg_coops_hourly t
                  on t.ts_utc = date_trunc('hour', b.sched_dep_utc)
                where b.is_departure
            )
            select
                case when tide_flood then 'tidal flood hours' else 'all other hours' end as hours,
                count(*) as departures,
                sum(carrierdelay) as carrier_min,
                sum(weatherdelay) as weather_min,
                sum(nasdelay) as nas_min,
                sum(securitydelay) as security_min,
                sum(lateaircraftdelay) as late_aircraft_min
            from f group by 1 order by 1
            """
        ).df()
    finally:
        con.close()


def summarize(
    table: pd.DataFrame, es: pd.DataFrame, df: pd.DataFrame, cfg: EventsConfig
) -> dict[str, Any]:
    band = cfg.no_effect_band_pp

    def row(model: str, term: str) -> pd.Series:
        return table[(table["model"] == model) & (table["term"] == term)].iloc[0]

    main = row("main", "tide_flood")
    analytic = (float(main["ci_lo"]), float(main["ci_hi"]))
    boot = (float(main["boot_lo"]), float(main["boot_hi"]))
    used = boot if boot[1] - boot[0] > analytic[1] - analytic[0] else analytic
    nw = row("no_weather", "tide_flood")
    used_nw = (
        (float(nw["boot_lo"]), float(nw["boot_hi"]))
        if nw["boot_hi"] - nw["boot_lo"] > nw["ci_hi"] - nw["ci_lo"]
        else (float(nw["ci_lo"]), float(nw["ci_hi"]))
    )
    d = df[df["dep_scheduled"].fillna(0) > 0]
    used_rows = d.dropna(subset=["dep_share", *MAIN])
    checks = {}
    for s in specs(cfg):
        if s.name in ("main", "no_weather", "dose") or s.outcome != "dep_share":
            continue
        r = row(s.name, s.tide_term)
        checks[s.name] = {
            "label": s.label,
            "coef_pp": float(r["coef"]),
            "ci_pp": [float(r["ci_lo"]), float(r["ci_hi"])],
            "verdict": models.verdict(float(r["ci_lo"]), float(r["ci_hi"]), band),
        }
    weather = {
        t: {
            "coef_pp": float(row("main", t)["coef"]),
            "ci_pp": [float(row("main", t)["ci_lo"]), float(row("main", t)["ci_hi"])],
            "boot_pp": [float(row("main", t)["boot_lo"]), float(row("main", t)["boot_hi"])],
            "p_holm": float(row("main", t)["p_holm"]),
            "hours": int(used_rows[t].sum()),
        }
        for t in WEATHER
    }
    return {
        "window": [str(d["hour_utc"].min().date()), str(d["hour_utc"].max().date())],
        "hours_with_departures": len(d),
        "hours_in_main_model": len(used_rows),
        "hours_dropped_no_weather": int(d["wx_obs"].isna().sum()),
        "hours_dropped_no_tide": int(d["tide_ft"].isna().sum()),
        "departures": int(d["dep_scheduled"].sum()),
        "baseline_disrupted_pct": float(100 * d["dep_disrupted"].sum() / d["dep_scheduled"].sum()),
        "tide_flood_hours_in_model": int(used_rows["tide_flood"].sum()),
        "tide_flood_departures_in_model": int(
            used_rows.loc[used_rows["tide_flood"] == 1, "dep_scheduled"].sum()
        ),
        "band_pp": band,
        "ci_level": cfg.ci_level,
        "tide_main_coef_pp": float(main["coef"]),
        "tide_main_ci_analytic_pp": list(analytic),
        "tide_main_ci_boot_pp": list(boot),
        "tide_main_ci_used_pp": list(used),
        "h3_verdict": models.verdict(used[0], used[1], band),
        "tide_no_weather_coef_pp": float(nw["coef"]),
        "tide_no_weather_ci_used_pp": list(used_nw),
        "tide_no_weather_verdict": models.verdict(used_nw[0], used_nw[1], band),
        "checks": checks,
        "weather": weather,
        "event_study": es.to_dict(orient="records"),
    }


def read_panel(db_path: Path) -> pd.DataFrame:
    con = duckdb.connect(str(db_path))
    try:
        return con.execute("select * from main.mart_flight_panel order by hour_utc").df()
    finally:
        con.close()
