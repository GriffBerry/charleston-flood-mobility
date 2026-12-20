"""Write the committed result tables (results/*.csv, *.json) from the warehouse.

Results are committed so a reviewer can read them without rebuilding, and so CI can check that
a rebuild reproduces them (floats are rounded to 6 significant digits for stable diffs).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from flood_mobility import exposure, flights
from flood_mobility.config import load_events_config
from flood_mobility.load import write_csv


def _round(obj: Any) -> Any:
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return float(f"{obj:.6g}")
    if isinstance(obj, dict):
        return {k: _round(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_round(v) for v in obj]
    return obj


def write_json(obj: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_round(obj), indent=2, sort_keys=True) + "\n")


def run_exposure(db_path: Path, config_dir: Path, out: Path) -> dict[str, Any]:
    cfg = load_events_config(config_dir / "events.toml")
    res = exposure.run(db_path, cfg.bootstrap_replicates, cfg.bootstrap_seed)
    write_csv(res.yearly, out / "exposure_yearly.csv")
    write_csv(res.decades, out / "exposure_decades.csv")
    write_csv(res.nws, out / "nws_comparison.csv")
    write_json(res.summary, out / "exposure_summary.json")
    return res.summary


def run_flights(
    db_path: Path, config_dir: Path, out: Path, reps: int | None = None
) -> dict[str, Any]:
    cfg = load_events_config(config_dir / "events.toml")
    panel = flights.prepare(flights.read_panel(db_path), cfg)
    table, _ = flights.run_models(panel, cfg, reps=reps)
    es = flights.event_study(
        panel,
        ("tide_flood", *flights.WEATHER),
        reps or cfg.bootstrap_replicates,
        cfg.bootstrap_seed,
    )
    causes = flights.delay_causes(db_path, cfg.flood_ft)
    summary = flights.summarize(table, es, panel, cfg)
    write_csv(table, out / "flight_models.csv")
    write_csv(es, out / "event_study.csv")
    write_csv(causes, out / "delay_causes.csv")
    write_json(summary, out / "flights_summary.json")
    return summary
