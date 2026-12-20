"""Stages that `make all` runs: load snapshots -> derived tables -> dbt build -> analysis."""

from __future__ import annotations

from pathlib import Path

from flood_mobility.build import dbt_vars, run_dbt
from flood_mobility.load import load_all

EXPOSURE_SOURCES = ("coops_hourly", "coops_hilo", "coops_6min", "nws_events")
FLIGHT_SOURCES = ("iem_asos", "hurdat2", "bts_chs")


def build(
    data_dir: Path, db_path: Path, dbt_dir: Path, config_dir: Path, with_flights: bool = True
) -> dict[str, int]:
    sources = EXPOSURE_SOURCES + (FLIGHT_SOURCES if with_flights else ())
    counts = load_all(data_dir, db_path, sources=sources, required=sources)
    if with_flights:
        from flood_mobility import derived

        counts.update(derived.build_derived(db_path, config_dir / "events.toml"))
    variables = dbt_vars(config_dir / "thresholds.toml", config_dir / "events.toml", with_flights)
    selector = [] if with_flights else ["--exclude", "tag:flights"]
    run_dbt(["build", *selector], dbt_dir, db_path, variables)
    return counts
