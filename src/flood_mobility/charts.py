"""Vega-Lite specs for the site and the README figure.

The same builders produce the static README SVG (rendered by vl-convert) and the interactive
site charts (rendered in the browser by pinned vega-embed). Colors are the validated default
categorical slots: slot 1 (blue) for this project's series, slot 2 (orange) for NWS.
"""

from __future__ import annotations

import math
from typing import Any

import pandas as pd

VEGA_LITE_VERSION = "6.4"
SCHEMA = "https://vega.github.io/schema/vega-lite/v6.json"
BLUE = "#257de0"
ORANGE = "#f47230"
INK = "#191919"
INK_2 = "#666666"
GRID = "#e7e7e7"
BAND = "#d9d9d9"

Spec = dict[str, Any]


def _config() -> Spec:
    return {
        "background": "#ffffff",
        "font": "system-ui, -apple-system, Segoe UI, sans-serif",
        "view": {"stroke": None},
        "axis": {
            "labelColor": INK_2,
            "titleColor": INK_2,
            "gridColor": GRID,
            "domainColor": GRID,
            "tickColor": GRID,
            "labelFontSize": 12,
            "titleFontSize": 12,
            "titleFontWeight": "normal",
        },
        "legend": {"labelColor": INK, "titleColor": INK_2, "orient": "top", "labelFontSize": 12},
    }


def _records(df: pd.DataFrame) -> list[dict[str, Any]]:
    out = []
    for rec in df.to_dict(orient="records"):
        clean: dict[str, Any] = {}
        for k, v in rec.items():
            if isinstance(v, float) and math.isnan(v):
                clean[str(k)] = None
            elif hasattr(v, "item"):
                clean[str(k)] = v.item()
            else:
                clean[str(k)] = v
        out.append(clean)
    return out


def exposure_spec(yearly: pd.DataFrame, width: int | str = "container", height: int = 300) -> Spec:
    """Flood hours >= 7.0 ft per year: bar = hourly count, whisker = upper bound."""
    df = yearly[["year", "minor_lower", "minor_upper", "upper_method", "complete"]].copy()
    df["status"] = df["complete"].map({True: "complete year", False: "incomplete (<95% of hours)"})
    last = int(df["year"].max())
    df.loc[df["year"] == last, "status"] = "year to date"
    df["x0"] = df["year"] + 0.1
    df["x1"] = df["year"] + 0.9
    df["xm"] = df["year"] + 0.5
    tooltip = [
        {"field": "year", "title": "Year"},
        {"field": "minor_lower", "title": "Hours (hourly readings)"},
        {"field": "minor_upper", "title": "Hours (upper bound)", "format": ".0f"},
        {"field": "upper_method", "title": "Upper bound from"},
        {"field": "status", "title": "Data"},
    ]
    x = {
        "field": "year",
        "type": "quantitative",
        "title": None,
        "axis": {"format": "d", "tickCount": 10},
        "scale": {"domain": [1922, last + 1], "nice": False},
    }
    return {
        "$schema": SCHEMA,
        "width": width,
        "height": height,
        "config": _config(),
        "data": {"values": _records(df)},
        "layer": [
            {
                "mark": {"type": "rule", "color": BLUE, "strokeWidth": 1.5, "opacity": 0.6},
                "encoding": {
                    "x": {**x, "field": "xm"},
                    "y": {"field": "minor_lower", "type": "quantitative"},
                    "y2": {"field": "minor_upper"},
                    "tooltip": tooltip,
                },
            },
            {
                "mark": {"type": "bar", "cornerRadiusTopLeft": 1, "cornerRadiusTopRight": 1},
                "encoding": {
                    "x": {**x, "field": "x0"},
                    "x2": {"field": "x1"},
                    "y": {
                        "field": "minor_lower",
                        "type": "quantitative",
                        "title": "Hours at or above 7.0 ft MLLW",
                    },
                    "y2": {"datum": 0},
                    "color": {
                        "field": "status",
                        "type": "nominal",
                        "title": None,
                        "scale": {
                            "domain": [
                                "complete year",
                                "incomplete (<95% of hours)",
                                "year to date",
                            ],
                            "range": [BLUE, "#b9d4f4", "#8fb9ec"],
                        },
                    },
                    "tooltip": tooltip,
                },
            },
        ],
    }


def nws_spec(nws: pd.DataFrame, first_year: int = 1980) -> Spec:
    df = nws[nws["year"] >= first_year][["year", "nws_events", "our_events", "diff", "note"]]
    long = df.melt(
        id_vars=["year", "diff", "note"],
        value_vars=["nws_events", "our_events"],
        var_name="series",
        value_name="events",
    )
    long["series"] = long["series"].map(
        {"nws_events": "NWS database", "our_events": "Reproduced from CO-OPS"}
    )
    return {
        "$schema": SCHEMA,
        "width": "container",
        "height": 260,
        "config": _config(),
        "data": {"values": _records(long)},
        "mark": {"type": "line", "strokeWidth": 2, "point": {"size": 30, "filled": True}},
        "encoding": {
            "x": {
                "field": "year",
                "type": "quantitative",
                "title": None,
                "axis": {"format": "d"},
                "scale": {"domain": [first_year, int(df["year"].max())], "nice": False},
            },
            "y": {"field": "events", "type": "quantitative", "title": "Tides at or above 7.0 ft"},
            "color": {
                "field": "series",
                "type": "nominal",
                "title": None,
                "scale": {
                    "domain": ["Reproduced from CO-OPS", "NWS database"],
                    "range": [BLUE, ORANGE],
                },
            },
            "strokeDash": {
                "field": "series",
                "type": "nominal",
                "title": None,
                "scale": {
                    "domain": ["Reproduced from CO-OPS", "NWS database"],
                    "range": [[1, 0], [4, 3]],
                },
            },
            "tooltip": [
                {"field": "year", "title": "Year"},
                {"field": "series", "title": "Series"},
                {"field": "events", "title": "Events"},
                {"field": "diff", "title": "Ours minus NWS"},
                {"field": "note", "title": "Note"},
            ],
        },
    }


def coef_spec(rows: pd.DataFrame, band: float, x_title: str) -> Spec:
    """Dot-and-whisker of coefficients (pp) with the pre-registered +/- band shaded."""
    df = rows[["label", "coef", "lo", "hi"]].copy()
    # Short axis labels keep the plot readable at phone width; the tooltip and the table
    # beside every chart carry the full label.
    df["short"] = rows["short"] if "short" in rows else rows["label"]
    order = list(df["short"])
    y = {
        "field": "short",
        "type": "nominal",
        "title": None,
        "sort": order,
        "axis": {"labelLimit": 120},
    }
    tooltip = [
        {"field": "label", "title": "Term"},
        {"field": "coef", "title": "Estimate (pp)", "format": ".2f"},
        {"field": "lo", "title": "90% CI low", "format": ".2f"},
        {"field": "hi", "title": "90% CI high", "format": ".2f"},
    ]
    return {
        "$schema": SCHEMA,
        "width": "container",
        "height": {"step": 30},
        "config": _config(),
        "layer": [
            {
                "data": {"values": [{"lo": -band, "hi": band}]},
                "mark": {"type": "rect", "color": BAND, "opacity": 0.45},
                "encoding": {
                    "x": {"field": "lo", "type": "quantitative"},
                    "x2": {"field": "hi"},
                },
            },
            {
                "data": {"values": [{"zero": 0}]},
                "mark": {"type": "rule", "color": INK_2, "strokeWidth": 1},
                "encoding": {"x": {"field": "zero", "type": "quantitative"}},
            },
            {
                "data": {"values": _records(df)},
                "layer": [
                    {
                        "mark": {"type": "rule", "color": BLUE, "strokeWidth": 2},
                        "encoding": {
                            "y": y,
                            "x": {
                                "field": "lo",
                                "type": "quantitative",
                                "title": x_title,
                                # End-anchored so a narrow plot can't push the title
                                # past the right edge; it spills left under the labels.
                                "axis": {"titleAnchor": "end"},
                            },
                            "x2": {"field": "hi"},
                            "tooltip": tooltip,
                        },
                    },
                    {
                        "mark": {
                            "type": "point",
                            "filled": True,
                            "size": 70,
                            "color": BLUE,
                            "stroke": "#ffffff",
                            "strokeWidth": 2,
                        },
                        "encoding": {
                            "y": y,
                            "x": {"field": "coef", "type": "quantitative"},
                            "tooltip": tooltip,
                        },
                    },
                ],
            },
        ],
    }


def render_svg(spec: Spec, width: int = 760) -> str:
    import vl_convert as vlc  # imported lazily: only needed for the README figure

    static = {**spec, "width": width}
    svg: str = vlc.vegalite_to_svg(static, vl_version=VEGA_LITE_VERSION)
    return svg if svg.endswith("\n") else svg + "\n"
