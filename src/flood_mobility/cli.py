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
    args = parser.parse_args(argv)

    if args.command == "check-thresholds":
        cfg = load_station_config(args.config)
        implied = verify_against_metadata(cfg, load_metadata(args.metadata))
        for name, value in implied.items():
            print(f"{name:<9} config {cfg.threshold(name).ft_mllw:.2f}  NOAA {value:.2f} ft MLLW")
    return 0
