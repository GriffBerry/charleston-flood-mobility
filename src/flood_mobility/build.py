"""Run dbt with settings taken from the project config, so they live in one place."""

from __future__ import annotations

import json
import os
from pathlib import Path

from flood_mobility.config import load_events_config, load_station_config


class BuildError(RuntimeError):
    pass


def dbt_vars(thresholds_path: Path, events_path: Path, with_flights: bool) -> dict[str, object]:
    station = load_station_config(thresholds_path)
    events = load_events_config(events_path)
    return {
        "thr_minor": station.threshold("minor").ft_mllw,
        "thr_moderate": station.threshold("moderate").ft_mllw,
        "thr_major": station.threshold("major").ft_mllw,
        "exposure_first_year": 1922,
        "flights_start": events.flights_start.isoformat(),
        "with_flights": with_flights,
        **events.dbt_vars(),
    }


def run_dbt(command: list[str], dbt_dir: Path, db_path: Path, variables: dict[str, object]) -> None:
    """Invoke dbt in-process. Raises BuildError if any model or test fails."""
    from dbt.cli.main import dbtRunner  # imported lazily: dbt is slow to import

    os.environ["CFM_DUCKDB_PATH"] = str(db_path.resolve())
    os.environ.setdefault("DO_NOT_TRACK", "1")
    args = [
        *command,
        "--project-dir",
        str(dbt_dir),
        "--profiles-dir",
        str(dbt_dir),
        "--vars",
        json.dumps(variables),
    ]
    result = dbtRunner().invoke(args)
    if not result.success:
        raise BuildError(f"dbt {' '.join(command)} failed: {result.exception or 'see output'}")
