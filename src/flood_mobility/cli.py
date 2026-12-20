"""Command-line entry point. More subcommands arrive with each phase."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from flood_mobility.config import load_metadata, load_station_config, verify_against_metadata


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="flood-mobility")
    sub = parser.add_subparsers(dest="command", required=True)
    chk = sub.add_parser("check-thresholds", help="compare config thresholds to NOAA metadata")
    chk.add_argument("--config", type=Path, default=Path("config/thresholds.toml"))
    chk.add_argument("--metadata", type=Path, required=True, help="CO-OPS station JSON")
    fet = sub.add_parser("fetch", help="fetch upstream windows that need it into snapshots")
    fet.add_argument("sources", nargs="*", help="sources to fetch (default: all)")
    fet.add_argument("--data-dir", type=Path, default=Path("data"))
    fet.add_argument("--limit", type=int, default=None, help="max BTS months this run")
    bld = sub.add_parser("build", help="load snapshots into DuckDB and run dbt build")
    bld.add_argument("--data-dir", type=Path, default=Path("data"))
    bld.add_argument("--db", type=Path, default=Path("data/warehouse.duckdb"))
    bld.add_argument("--dbt-dir", type=Path, default=Path("dbt"))
    bld.add_argument("--config-dir", type=Path, default=Path("config"))
    bld.add_argument("--exposure-only", action="store_true", help="skip weather and flights")
    ana = sub.add_parser("analyze", help="write results/ from the warehouse")
    ana.add_argument("--db", type=Path, default=Path("data/warehouse.duckdb"))
    ana.add_argument("--config-dir", type=Path, default=Path("config"))
    ana.add_argument("--out", type=Path, default=Path("results"))
    ana.add_argument("--exposure-only", action="store_true")
    ana.add_argument("--reps", type=int, default=None, help="override bootstrap replicates")
    args = parser.parse_args(argv)

    if args.command == "check-thresholds":
        cfg = load_station_config(args.config)
        implied = verify_against_metadata(cfg, load_metadata(args.metadata))
        for name, value in implied.items():
            print(f"{name:<9} config {cfg.threshold(name).ft_mllw:.2f}  NOAA {value:.2f} ft MLLW")
    elif args.command == "fetch":
        from flood_mobility import fetch

        res = fetch.run(
            args.data_dir, args.sources or fetch.ALL_SOURCES, limit=args.limit, log=True
        )
        print(f"{len(res.added)} new snapshots, {len(res.revisions)} upstream revisions")
    elif args.command == "build":
        from flood_mobility import pipeline

        counts = pipeline.build(
            args.data_dir,
            args.db,
            args.dbt_dir,
            args.config_dir,
            with_flights=not args.exposure_only,
        )
        for table, n in counts.items():
            print(f"raw.{table}: {n:,} rows")
    elif args.command == "analyze":
        from flood_mobility import analyze

        summary = analyze.run_exposure(args.db, args.config_dir, args.out)
        print(f"exposure: last full year {summary['last_full_year']}")
        if not args.exposure_only:
            fl = analyze.run_flights(args.db, args.config_dir, args.out, reps=args.reps)
            print(f"flights: H3 verdict = {fl['h3_verdict']}")
    return 0
