"""Command-line entry point. More subcommands arrive with each phase."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable, Sequence
from pathlib import Path

from flood_mobility.config import load_metadata, load_station_config, verify_against_metadata


def weekly_stages(data_dir: Path) -> list[tuple[str, Callable[[], object]]]:
    """The refresh, stage by stage. Each raises on failure (see automation.refresh)."""
    from flood_mobility import analyze, fetch, http, pipeline

    cfg_dir, db = Path("config"), data_dir / "warehouse.duckdb"

    def thresholds() -> object:
        with http.PoliteClient() as c:
            meta = json.loads(c.get(load_station_config(cfg_dir / "thresholds.toml").metadata_url))
        return verify_against_metadata(load_station_config(cfg_dir / "thresholds.toml"), meta)

    def site() -> object:
        return main(["site", "--data-dir", str(data_dir)])

    return [
        ("thresholds", thresholds),
        ("fetch", lambda: fetch.run(data_dir, fetch.ALL_SOURCES, log=True)),
        ("build", lambda: pipeline.build(data_dir, db, Path("dbt"), cfg_dir)),
        (
            "analyze",
            lambda: (
                analyze.run_exposure(db, cfg_dir, Path("results")),
                analyze.run_flights(db, cfg_dir, Path("results")),
            ),
        ),
        ("site", site),
    ]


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
    st = sub.add_parser("site", help="build the static site and README from results/")
    st.add_argument("--results", type=Path, default=Path("results"))
    st.add_argument("--data-dir", type=Path, default=Path("data"))
    st.add_argument("--out", type=Path, default=Path("build/site"))
    st.add_argument("--readme", type=Path, default=Path("README.md"))
    st.add_argument("--figure", type=Path, default=Path("docs/img/flood_hours.svg"))
    rs = sub.add_parser("restore", help="download released snapshots and verify the manifest")
    rs.add_argument("--data-dir", type=Path, default=Path("data"))
    ra = sub.add_parser("release-assets", help="pack snapshots as Release assets")
    ra.add_argument("--data-dir", type=Path, default=Path("data"))
    ra.add_argument("--out", type=Path, default=Path("build/release"))
    ra.add_argument("--outcome", type=Path, default=None, help="only the refresh's new files")
    rf = sub.add_parser("refresh", help="weekly: fetch, check, build, analyze, site")
    rf.add_argument("--data-dir", type=Path, default=Path("data"))
    rf.add_argument("--simulate-failure", action="store_true")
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
    elif args.command == "site":
        import pandas as pd

        from flood_mobility import charts, readme, site

        args.figure.parent.mkdir(parents=True, exist_ok=True)
        yearly = pd.read_csv(args.results / "exposure_yearly.csv")
        args.figure.write_text(charts.render_svg(charts.exposure_spec(yearly)))
        pages = site.build(args.results, args.out, args.data_dir)
        changed = readme.write(args.results, args.data_dir, args.readme)
        state = "updated" if changed else "unchanged"
        print(f"site: {len(pages)} pages in {args.out}; README {state}")
    elif args.command == "restore":
        from flood_mobility import release

        print(f"restored {release.restore(args.data_dir)} snapshot files")
    elif args.command == "release-assets":
        from flood_mobility import release
        from flood_mobility.snapshots import read_manifest

        rows = read_manifest(args.data_dir / "manifest.csv")
        if args.outcome is not None:
            wanted = set(json.loads(args.outcome.read_text())["new_snapshots"])
            rows = [r for r in rows if r.path in wanted]
        written = release.pack(args.data_dir, rows, args.out) if rows else []
        print(f"{len(written)} assets in {args.out}")
    elif args.command == "refresh":
        from flood_mobility import automation

        out = automation.refresh(
            args.data_dir / "reports",
            weekly_stages(args.data_dir),
            simulate_failure=args.simulate_failure,
        )
        print(f"refresh: {out.status} {out.stage}")
    return 0
