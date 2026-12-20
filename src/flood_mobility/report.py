"""Deterministic headline and findings, filled from results/ (no language model anywhere).

Every sentence is a fixed template; which template is used depends only on the pre-registered
decision rules (analysis plan section 6). Numbers always come with their range.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

# Noun phrases that read after "hours with".
WEATHER_LABELS = {
    "heavy_rain": "heavy rain (> 0.30 in/h)",
    "high_wind": "high wind (gusts ≥ 35 kt or sustained ≥ 27 kt)",
    "ifr": "low ceiling or visibility (IFR)",
    "thunder": "thunderstorms",
    "tropical": "tropical-storm-force winds (inside a HURDAT2 34-kt radius)",
}


def pp(x: float, signed: bool = True) -> str:
    return f"{x:+.1f}" if signed else f"{x:.1f}"


def ci(lo: float, hi: float) -> str:
    return f"{lo:+.1f} to {hi:+.1f}"


def wider(a: list[float], b: list[float] | None) -> list[float]:
    """The wider of the analytic and bootstrap intervals (analysis plan section 9)."""
    if b is None or any(x != x for x in b) or b[1] - b[0] <= a[1] - a[0]:
        return a
    return b


@dataclass
class Report:
    headline: str
    findings: list[str]
    exposure: dict[str, Any]
    flights: dict[str, Any] | None
    decades: pd.DataFrame
    yearly: pd.DataFrame
    nws: pd.DataFrame
    models: pd.DataFrame | None = None
    event_study: pd.DataFrame | None = None
    causes: pd.DataFrame | None = None
    limits: list[str] = field(default_factory=list)


def exposure_sentence(ex: dict[str, Any]) -> str:
    return (
        f"Charleston Harbor spent {ex['latest_minor_lower']:.0f}–{ex['latest_minor_upper']:.0f} "
        f"hours at or above the NWS minor flood line (7.0 ft MLLW) in {ex['last_full_year']}, "
        f"{ex['multiple_low']:.0f}–{ex['multiple_high']:.0f} times the 1980s average."
    )


def flights_sentence(fl: dict[str, Any]) -> str:
    lo, hi = fl["tide_main_ci_used_pp"]
    verdict = fl["h3_verdict"]
    if verdict == "no effect":
        return (
            "Flood tides did not measurably disrupt flights at Charleston International once "
            f"weather is accounted for: the effect on the share of disrupted departures is "
            f"{ci(lo, hi)} percentage points (90% interval), inside the pre-registered "
            f"±{fl['band_pp']:.0f}-point no-effect band."
        )
    if verdict == "effect":
        return (
            "Flood-tide hours changed the share of disrupted departures at Charleston "
            f"International by {pp(fl['tide_main_coef_pp'])} percentage points (90% interval "
            f"{ci(lo, hi)}) even after weather controls, contrary to the pre-registered "
            "expectation of no effect."
        )
    return (
        "The data cannot rule out a tide effect on Charleston flights larger than "
        f"±{fl['band_pp']:.0f} points: the 90% interval is {ci(lo, hi)} percentage points, "
        "so the pre-registered test is inconclusive."
    )


def flights_headline(fl: dict[str, Any]) -> str:
    lo, hi = fl["tide_main_ci_used_pp"]
    short = {
        "no effect": "Flights at the inland airport show no tide effect once weather is "
        f"accounted for ({ci(lo, hi)} points).",
        "effect": "Flights at the airport show a tide effect even after weather controls "
        f"({ci(lo, hi)} points).",
        "inconclusive": "Whether tides affect flights at the airport is inconclusive "
        f"({ci(lo, hi)} points).",
    }
    return short[fl["h3_verdict"]]


def findings(ex: dict[str, Any], decades: pd.DataFrame, fl: dict[str, Any] | None) -> list[str]:
    d = decades.set_index("decade")
    first, last = d.iloc[0], d.iloc[-1]
    out = [
        (
            f"Flood hours rose from {first['minor_mean']:.1f} a year in the {first['label']} "
            f"(90% interval {first['minor_ci_lo']:.1f}–{first['minor_ci_hi']:.1f}) and "
            f"{ex['eighties_minor_mean']:.0f} in the 1980s "
            f"({ex['eighties_minor_ci'][0]:.0f}–{ex['eighties_minor_ci'][1]:.0f}) to "
            f"{last['minor_mean']:.0f} a year in {last['label']} "
            f"({last['minor_ci_lo']:.0f}–{last['minor_ci_hi']:.0f}), counting hourly readings. "
            "Counting any 6-minute reading over the line raises that by "
            f"{100 * (last['minor_upper_mean'] / last['minor_mean'] - 1):.0f}% "
            f"({last['minor_upper_mean']:.0f} a year in {last['label']})."
        )
    ]
    if fl is None:
        out.append("Flight results are pending (BTS data still loading).")
        return out
    nlo, nhi = fl["tide_no_weather_ci_used_pp"]
    shift = fl["tide_main_coef_pp"] - fl["tide_no_weather_coef_pp"]
    out.append(
        flights_sentence(fl)
        + f" Without weather controls the tide estimate is {pp(fl['tide_no_weather_coef_pp'])} "
        f"points ({ci(nlo, nhi)}); adding them moves it by {pp(shift)} points."
    )
    w = fl["weather"]
    ranked = sorted(
        (k for k in w if w[k]["coef_pp"] is not None), key=lambda k: w[k]["coef_pp"], reverse=True
    )
    if len(ranked) < 2:
        out.append("Too few weather hours to rank weather effects.")
        return out
    top, second = ranked[0], ranked[1]
    top_ci = wider(w[top]["ci_pp"], w[top].get("boot_pp"))
    second_ci = wider(w[second]["ci_pp"], w[second].get("boot_pp"))
    out.append(
        f"The largest weather estimates: hours with {WEATHER_LABELS[top]} change the disrupted "
        f"share by {pp(w[top]['coef_pp'])} points ({ci(*top_ci)}), and hours with "
        f"{WEATHER_LABELS[second]} by {pp(w[second]['coef_pp'])} ({ci(*second_ci)}), "
        f"against a baseline of {fl['baseline_disrupted_pct']:.0f}% of departures disrupted "
        "(90% intervals)."
    )
    return out


LIMITS = [
    "Flights are the only transport outcome so far. Port traffic (NOAA's ship-position data) "
    "isn't analyzed yet, and road sensitivity needs data that isn't openly downloadable: "
    "SCDOT shows its hourly traffic counts online but its site doesn't allow automated "
    "downloads.",
    "The airport sits inland, about 10 m up, so the flight result says nothing about downtown "
    "streets, which flood at these same tide levels.",
    "The flight models are associations with fixed effects and weather controls, not a "
    "randomized design. Weather is measured at one station (KCHS).",
    "Flood hours count readings at one gauge. Local flooding also depends on rain, drainage "
    "and wind, which a tide gauge doesn't see.",
]


def limits(fl: dict[str, Any] | None) -> list[str]:
    out = list(LIMITS)
    if fl is not None:
        out.append(
            f"Rare events rest on few hours: {fl['weather']['tropical']['hours']:,} departure "
            f"hours inside a tropical-storm wind field and {fl['tide_flood_hours_in_model']:,} "
            "tidal flood hours, so those two estimates are the least certain."
        )
    return out


def load(results: Path) -> Report:
    ex = json.loads((results / "exposure_summary.json").read_text())
    fl_path = results / "flights_summary.json"
    fl = json.loads(fl_path.read_text()) if fl_path.exists() else None
    decades = pd.read_csv(results / "exposure_decades.csv")
    headline = exposure_sentence(ex)
    if fl is not None:
        headline += " " + flights_headline(fl)
    rep = Report(
        headline=headline,
        findings=findings(ex, decades, fl),
        exposure=ex,
        flights=fl,
        decades=decades,
        yearly=pd.read_csv(results / "exposure_yearly.csv"),
        nws=pd.read_csv(results / "nws_comparison.csv"),
        limits=limits(fl),
    )
    if fl is not None:
        rep.models = pd.read_csv(results / "flight_models.csv")
        rep.event_study = pd.read_csv(results / "event_study.csv")
        rep.causes = pd.read_csv(results / "delay_causes.csv")
    return rep
