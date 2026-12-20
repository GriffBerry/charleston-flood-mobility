"""NOAA CO-OPS water levels for Charleston Harbor (station 8665530). ADR-0003.

All requests use GMT, datum MLLW and feet. Limits verified 2026-12-20: hourly_height and
high_low accept a year per request, 6-minute water_level a month (31 days).
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import date, datetime

from flood_mobility.http import PoliteClient
from flood_mobility.ingest import Window, month_windows, needs_fetch, year_windows
from flood_mobility.snapshots import Manifest

API = "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter"
APPLICATION = "charleston-flood-mobility"
NO_DATA = "No data was found"


class CoopsError(RuntimeError):
    pass


@dataclass(frozen=True)
class Product:
    source: str  # snapshot source name
    product: str  # CO-OPS product
    first: date
    monthly: bool
    header: tuple[str, ...]


PRODUCTS = {
    "coops_hourly": Product(
        "coops_hourly",
        "hourly_height",
        date(1921, 1, 1),
        monthly=False,
        header=("Date Time", "Water Level", "Sigma", "I", "L"),
    ),
    "coops_hilo": Product(
        "coops_hilo",
        "high_low",
        date(1921, 1, 1),
        monthly=False,
        header=("Date Time", "Water Level", "TY", "I", "L"),
    ),
    "coops_6min": Product(
        "coops_6min",
        "water_level",
        date(1996, 1, 1),
        monthly=True,
        header=(
            "Date Time",
            "Water Level",
            "Sigma",
            "O or I (for verified)",
            "F",
            "R",
            "L",
            "Quality",
        ),
    ),
}


def params(product: Product, station: str, window: Window) -> dict[str, str]:
    return {
        "product": product.product,
        "station": station,
        "begin_date": window.start.strftime("%Y%m%d"),
        "end_date": window.end.strftime("%Y%m%d"),
        "datum": "MLLW",
        "units": "english",
        "time_zone": "gmt",
        "format": "csv",
        "application": APPLICATION,
    }


def parse(content: bytes, product: Product) -> list[dict[str, str]]:
    """Parse a CO-OPS CSV. Returns [] for a 'no data' answer; raises on any other error."""
    text = content.decode("utf-8")
    if "Error:" in text:
        if NO_DATA in text:
            return []
        raise CoopsError(text.strip()[:300])
    reader = csv.reader(io.StringIO(text))
    header = tuple(h.strip() for h in next(reader))
    if header != product.header:
        raise CoopsError(f"{product.product}: unexpected header {header}")
    return [dict(zip(header, (c.strip() for c in row), strict=True)) for row in reader if row]


def windows(product: Product, today: date) -> list[Window]:
    if product.monthly:
        return month_windows(product.first, today)
    return year_windows(product.first.year, today)


def fetch(
    client: PoliteClient,
    manifest: Manifest,
    source: str,
    station: str,
    today: date,
    now: datetime,
    open_days: int = 90,
    only: set[str] | None = None,
) -> int:
    """Fetch every window that needs it. Returns the number of requests made."""
    product = PRODUCTS[source]
    n = 0
    for w in windows(product, today):
        if only is not None and w.id not in only:
            continue
        if not needs_fetch(w, manifest.newest(source, w.id), today, open_days):
            continue
        p = params(product, station, w)
        content = client.get(API, p)
        rows = parse(content, product)
        manifest.record(
            source=source,
            window=w.id,
            filename=f"{station}_{product.product}_{w.id}.csv",
            content=content,
            rows=len(rows),
            url=f"{API}?" + "&".join(f"{k}={v}" for k, v in p.items()),
            fetched=now,
            note="" if rows else "no data for window",
        )
        n += 1
    return n
