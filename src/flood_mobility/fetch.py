"""Run the fetchers named on the command line against the data directory."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from flood_mobility.http import PoliteClient
from flood_mobility.ingest import bts, coops, simple
from flood_mobility.snapshots import Manifest, ManifestRow, utc_now

STATION = "8665530"
AIRPORT = "CHS"
FLIGHTS_START = date(2004, 1, 1)
ALL_SOURCES = (
    "coops_hourly",
    "coops_hilo",
    "coops_6min",
    "nws_events",
    "iem_asos",
    "hurdat2",
    "bts_chs",
)


@dataclass
class FetchResult:
    requests: dict[str, int] = field(default_factory=dict)
    added: list[ManifestRow] = field(default_factory=list)
    revisions: list[tuple[ManifestRow, ManifestRow]] = field(default_factory=list)


def run(
    data_dir: Path,
    sources: Iterable[str],
    client: PoliteClient | None = None,
    now: datetime | None = None,
    limit: int | None = None,
    log: bool = False,
) -> FetchResult:
    now = now or utc_now()
    today = now.date()
    manifest = Manifest(data_dir)
    own = client is None
    client = client or PoliteClient()
    result = FetchResult()
    try:
        for source in sources:
            if source.startswith("coops_"):
                n = coops.fetch(client, manifest, source, STATION, today, now)
            elif source == "nws_events":
                n = simple.fetch_nws_events(client, manifest, today, now)
            elif source == "iem_asos":
                n = simple.fetch_iem(client, manifest, AIRPORT, FLIGHTS_START.year, today, now)
            elif source == "hurdat2":
                n = simple.fetch_hurdat(client, manifest, now)
            elif source == "bts_chs":
                n = bts.fetch(
                    client,
                    manifest,
                    data_dir / "cache" / "bts",
                    AIRPORT,
                    FLIGHTS_START,
                    today,
                    now,
                    limit=limit,
                    log=log,
                )
            else:
                raise ValueError(f"unknown source {source!r}; choose from {ALL_SOURCES}")
            result.requests[source] = n
            if log:
                print(f"{source}: {n} windows fetched", flush=True)
    finally:
        if own:
            client.close()
    result.added = list(manifest.added)
    result.revisions = list(manifest.revisions)
    return result
