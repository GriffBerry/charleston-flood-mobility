"""Fetchers for each upstream source. Each writes immutable snapshots via `Manifest.record`."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from flood_mobility.snapshots import ManifestRow


@dataclass(frozen=True)
class Window:
    """One request window: an id used in snapshot paths, and its inclusive date range."""

    id: str
    start: date
    end: date


def year_windows(first: int, today: date) -> list[Window]:
    return [Window(str(y), date(y, 1, 1), date(y, 12, 31)) for y in range(first, today.year + 1)]


def month_end(y: int, m: int) -> date:
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    return nxt - timedelta(days=1)


def month_windows(first: date, today: date) -> list[Window]:
    out: list[Window] = []
    y, m = first.year, first.month
    while (y, m) <= (today.year, today.month):
        out.append(Window(f"{y:04d}-{m:02d}", date(y, m, 1), month_end(y, m)))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def needs_fetch(window: Window, newest: ManifestRow | None, today: date, open_days: int) -> bool:
    """Fetch if never fetched, or if the window is still 'open' and not fetched today.

    A window stays open for `open_days` after it ends, because upstream keeps revising recent
    data (NOAA verifies preliminary water levels; IEM adds late reports).
    """
    if newest is None:
        return True
    still_open = window.end >= today - timedelta(days=open_days)
    return still_open and newest.fetched_date < today
