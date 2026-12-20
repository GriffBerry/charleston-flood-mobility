"""Build the static site from results/ (ADR-0005). Charts render in the browser through
vega-embed loaded from a CDN at pinned versions with Subresource Integrity hashes."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from jinja2 import Environment, PackageLoader, StrictUndefined, select_autoescape

from flood_mobility import charts
from flood_mobility.report import WEATHER_LABELS, Report, load
from flood_mobility.snapshots import latest, read_manifest

REPO_URL = "https://github.com/GriffBerry/charleston-flood-mobility"


@dataclass(frozen=True)
class Script:
    src: str
    integrity: str


# Same pinned files and hashes as the sister project (computed from jsDelivr on 2026-12-20).
SCRIPTS = (
    Script(
        "https://cdn.jsdelivr.net/npm/vega@6.4.3/build/vega.min.js",
        "sha384-/yjQPSJPwDPzA24VSWHl5qESFghuFj7+I9o74WrfdltHFzDtjE5KfFcr4jQqVE2T",
    ),
    Script(
        "https://cdn.jsdelivr.net/npm/vega-lite@6.4.3/build/vega-lite.min.js",
        "sha384-9/70gNCfOu6G7xXvkdreMfuqAEsoaGJVXV2BN/JLRXkSmcGvnMqtsRx8HZtUWAvI",
    ),
    Script(
        "https://cdn.jsdelivr.net/npm/vega-embed@7.5.0/build/vega-embed.min.js",
        "sha384-knIuhlv6KXKTVw5eBsPAWjsdij+tLDTNHnXafdPuZwVJBUhXfdBcwGasaN2IwkF7",
    ),
)

TERM_LABELS = {
    "tide_flood": "Tidal flood hour (≥ 7.0 ft)",
    "holiday": "Federal holiday ± 1 day",
    **{k: v[0].upper() + v[1:] for k, v in WEATHER_LABELS.items()},
}

SHORT_LABELS = {
    "tide_flood": "Flood tide",
    "heavy_rain": "Heavy rain",
    "high_wind": "High wind",
    "ifr": "IFR",
    "thunder": "Thunderstorm",
    "tropical": "Tropical storm",
    "holiday": "Holiday",
    "main": "Main model",
    "no_weather": "No weather controls",
    "placebo_minus_364d": "Placebo: -364 days",
    "placebo_plus_364d": "Placebo: +364 days",
    "placebo_subflood": "Placebo: 6.0–6.9 ft",
    "placebo_lead_48h": "Placebo: 48 h lead",
    "rob_drop_tropical": "Drop tropical hours",
    "rob_6min": "6-minute maximum",
    "rob_metar_rain": "METAR rain",
    "rob_hac": "Newey-West errors",
    "rob_no_covid": "Drop COVID months",
}


@dataclass(frozen=True)
class Table:
    header: list[str]
    rows: list[list[str]]


def _rows(df: pd.DataFrame) -> Iterator[Any]:
    """Row tuples typed as Any: template cells are formatted, not computed on."""
    return iter(df.itertuples())


def _f(x: Any, fmt: str = "{:.1f}") -> str:
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return "–"
    return fmt.format(x)


def decades_table(r: Report) -> Table:
    return Table(
        ["Decade", "Years", "Mean hours (hourly)", "90% interval", "Mean upper bound"],
        [
            [
                str(d.label),
                str(d.years),
                _f(d.minor_mean),
                f"{_f(d.minor_ci_lo)}–{_f(d.minor_ci_hi)}",
                _f(d.minor_upper_mean),
            ]
            for d in _rows(r.decades)
        ],
    )


def yearly_table(r: Report) -> Table:
    y = r.yearly.sort_values("year", ascending=False)
    return Table(
        ["Year", ">= 7.0 ft (hourly)", "Upper bound", "Bound from", ">= 7.5", ">= 8.0", "Coverage"],
        [
            [
                str(int(t.year)),
                _f(t.minor_lower, "{:.0f}"),
                _f(t.minor_upper, "{:.0f}"),
                str(t.upper_method),
                _f(t.moderate_lower, "{:.0f}"),
                _f(t.major_lower, "{:.0f}"),
                _f(100 * t.completeness, "{:.0f}%"),
            ]
            for t in _rows(y)
        ],
    )


def nws_table(r: Report) -> Table:
    n = r.nws[r.nws["year"] >= 1980].sort_values("year", ascending=False)
    return Table(
        ["Year", "NWS", "Ours", "Diff", "Raw 6-min peaks", "Note"],
        [
            [
                str(t.year),
                str(t.nws_events),
                str(t.our_events),
                f"{t.diff:+d}",
                _f(t.sixmin_peak_events, "{:.0f}"),
                str(t.note) if isinstance(t.note, str) else "",
            ]
            for t in _rows(n)
        ],
    )


def coef_rows(m: pd.DataFrame, model: str, terms: list[str] | None = None) -> pd.DataFrame:
    d = m[m["model"] == model].copy()
    if terms is not None:
        d = d[d["term"].isin(terms)]
    use_boot = d["boot_lo"].notna() & ((d["boot_hi"] - d["boot_lo"]) > (d["ci_hi"] - d["ci_lo"]))
    d["lo"] = d["ci_lo"].where(~use_boot, d["boot_lo"])
    d["hi"] = d["ci_hi"].where(~use_boot, d["boot_hi"])
    return d


def model_table(d: pd.DataFrame, label_col: str = "label") -> Table:
    return Table(
        ["Term", "Estimate", "90% interval", "Holm p", "Hours"],
        [
            [
                str(getattr(t, label_col)),
                _f(t.coef, "{:+.2f}"),
                f"{_f(t.lo, '{:+.2f}')} to {_f(t.hi, '{:+.2f}')}",
                _f(t.p_holm, "{:.3f}"),
                f"{int(t.n_hours):,}",
            ]
            for t in _rows(d)
        ],
    )


def flight_specs_tables(r: Report) -> tuple[dict[str, Any], dict[str, Table]]:
    assert r.models is not None and r.flights is not None
    m = r.models
    band = float(r.flights["band_pp"])
    main = coef_rows(m, "main")
    main["label"] = main["term"].map(TERM_LABELS)
    main["short"] = main["term"].map(SHORT_LABELS)
    checks = []
    for name, info in r.flights["checks"].items():
        row = m[(m["model"] == name) & (m["tide_term"] == m["term"])]
        if row.empty:
            continue
        rr = coef_rows(row, name).iloc[0].copy()
        rr["label"] = info["label"]
        rr["short"] = SHORT_LABELS.get(name, info["label"])
        checks.append(rr)
    nw = coef_rows(m, "no_weather", ["tide_flood"]).iloc[0].copy()
    nw["label"] = "No weather controls"
    nw["short"] = SHORT_LABELS["no_weather"]
    mn = main[main["term"] == "tide_flood"].iloc[0].copy()
    mn["label"] = "Main model"
    mn["short"] = SHORT_LABELS["main"]
    checks_df = pd.DataFrame([mn, nw, *checks])
    dose = coef_rows(m, "dose")
    dose = dose[dose["term"].str.startswith("tide_")].copy()
    dose["label"] = dose["term"].str.replace("tide_", "").str.replace("_up", "+ ft")
    dose["label"] = dose["label"].str.replace("_", "–") + dose["label"].map(
        lambda s: "" if s.endswith("ft") else " ft"
    )
    sec = pd.concat(
        [coef_rows(m, k, ["tide_flood"]) for k in ("arrivals", "cancellations", "mean_delay")]
    )
    sec["label"] = sec["label"].where(sec["units"] == "minutes", sec["label"] + " (pp)")
    es = r.event_study if r.event_study is not None else pd.DataFrame()
    specs = {
        "main": charts.coef_spec(main, band, "Change in disrupted share (pp)"),
        "checks": charts.coef_spec(checks_df, band, "Tide coefficient (pp)"),
        "dose": charts.coef_spec(dose, band, "Change in disrupted share (pp)"),
    }
    causes = r.causes if r.causes is not None else pd.DataFrame()
    tables = {
        "main": model_table(main),
        "checks": Table(
            ["Check", "Estimate", "90% interval", "Verdict"],
            [
                [
                    str(t.label),
                    _f(t.coef, "{:+.2f}"),
                    f"{_f(t.lo, '{:+.2f}')} to {_f(t.hi, '{:+.2f}')}",
                    _verdict(t.lo, t.hi, band),
                ]
                for t in _rows(checks_df)
            ],
        ),
        "secondary": model_table(sec),
        "event_study": Table(
            ["Flag", "Event hours", "Weeks", "Difference (pp)", "90% interval"],
            [
                [
                    TERM_LABELS.get(str(t.flag), str(t.flag)),
                    f"{int(t.event_hours):,}",
                    str(int(t.weeks)),
                    _f(t.diff_pp, "{:+.2f}"),
                    f"{_f(t.ci_lo_pp, '{:+.2f}')} to {_f(t.ci_hi_pp, '{:+.2f}')}",
                ]
                for t in _rows(es)
            ],
        ),
        "causes": Table(
            ["Hours", "Departures", "Carrier", "Weather", "NAS", "Security", "Late aircraft"],
            [
                [str(t.hours), f"{int(t.departures):,}"]
                + [
                    _f(getattr(t, c) / t.departures, "{:.2f}")
                    for c in (
                        "carrier_min",
                        "weather_min",
                        "nas_min",
                        "security_min",
                        "late_aircraft_min",
                    )
                ]
                for t in _rows(causes)
            ],
        ),
    }
    return specs, tables


def _verdict(lo: float, hi: float, band: float) -> str:
    from flood_mobility.models import verdict

    if pd.isna(lo) or pd.isna(hi):
        return "not estimable"
    return verdict(float(lo), float(hi), band)


def data_counts(data_dir: Path) -> dict[str, str]:
    rows = list(latest(read_manifest(data_dir / "manifest.csv")).values())

    def total(src: str) -> str:
        return f"{sum(r.rows for r in rows if r.source == src):,}"

    return {
        "hourly": total("coops_hourly"),
        "sixmin": total("coops_6min"),
        "flights": total("bts_chs"),
    }


def build(results: Path, out: Path, data_dir: Path, built: datetime | None = None) -> list[Path]:
    r = load(results)
    env = Environment(
        loader=PackageLoader("flood_mobility", "templates"),
        autoescape=select_autoescape(["html", "j2"]),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    if out.exists():
        shutil.rmtree(out)
    (out / "assets").mkdir(parents=True)
    css = Path(__file__).parent / "templates" / "site.css"
    shutil.copy(css, out / "assets" / "site.css")
    pages = [("index.html", "Overview"), ("exposure.html", "Exposure")]
    specs: dict[str, Any] = {
        "exposure": charts.exposure_spec(r.yearly),
        "nws": charts.nws_spec(r.nws),
    }
    tables: dict[str, Table] = {
        "decades": decades_table(r),
        "yearly": yearly_table(r),
        "nws": nws_table(r),
    }
    if r.flights is not None:
        pages.append(("flights.html", "Flights"))
        fs, ft = flight_specs_tables(r)
        specs.update(fs)
        tables.update(ft)
    pages.append(("method.html", "Method & limits"))
    last_tide = r.yearly["year"].max()
    ctx = {
        "report": r,
        "ex": r.exposure,
        "fl": r.flights,
        "pages": pages,
        "specs": specs,
        "tables": tables,
        "scripts": SCRIPTS,
        "repo_url": REPO_URL,
        "counts": data_counts(data_dir),
        "tides_through": f"{last_tide} (verified hourly heights)",
        "flights_through": r.flights["window"][1] if r.flights else "pending",
        "built": (built or datetime.now(UTC)).strftime("%Y-%m-%d"),
    }
    written = []
    for file, _ in pages:
        html = env.get_template(file.replace(".html", ".html.j2")).render(current=file, **ctx)
        (out / file).write_text(html)
        written.append(out / file)
    return written
