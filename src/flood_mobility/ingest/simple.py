"""Single-file and yearly sources: the NWS event database, IEM ASOS weather, NHC HURDAT2."""

from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime
from urllib.parse import urlencode

from flood_mobility.http import PoliteClient
from flood_mobility.ingest import Window, needs_fetch, year_windows
from flood_mobility.snapshots import Manifest

NWS_EVENTS_URL = "https://www.weather.gov/source/chs/charleston_tide_events.csv"
NWS_HEADER = ("Year", "Month", "Day", "Time (LST/LDT)", "Tide")

IEM_URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
IEM_FIRST_COLUMNS = ("station", "valid", "lon", "lat", "elevation")

HURDAT_INDEX = "https://www.nhc.noaa.gov/data/hurdat/"
_HURDAT_RE = re.compile(r"hurdat2-1851-(\d{4})-(\d{6}|\d{8})\.txt")


class SourceError(RuntimeError):
    pass


def count_csv_rows(content: bytes) -> int:
    rows = list(csv.reader(io.StringIO(content.decode("utf-8", "replace"))))
    return sum(1 for r in rows[1:] if any(c.strip() for c in r))


def fetch_nws_events(client: PoliteClient, manifest: Manifest, today: date, now: datetime) -> int:
    w = Window("all", date(1921, 1, 1), today)
    if not needs_fetch(w, manifest.newest("nws_events", w.id), today, open_days=0):
        return 0
    content = client.get(NWS_EVENTS_URL)
    header = tuple(h.strip() for h in content.decode("utf-8-sig").splitlines()[0].split(","))
    if header[: len(NWS_HEADER)] != NWS_HEADER:
        raise SourceError(f"NWS events CSV: unexpected header {header}")
    manifest.record(
        source="nws_events",
        window=w.id,
        filename="charleston_tide_events.csv",
        content=content,
        rows=count_csv_rows(content),
        url=NWS_EVENTS_URL,
        fetched=now,
    )
    return 1


def iem_params(station: str, w: Window) -> list[tuple[str, str]]:
    return [
        ("station", station),
        ("data", "all"),
        ("year1", str(w.start.year)),
        ("month1", str(w.start.month)),
        ("day1", str(w.start.day)),
        # IEM's end date is exclusive: ask for Jan 1 of the next year.
        ("year2", str(w.end.year + 1)),
        ("month2", "1"),
        ("day2", "1"),
        ("tz", "Etc/UTC"),
        ("format", "onlycomma"),
        ("latlon", "yes"),
        ("elev", "yes"),
        ("missing", "M"),
        ("trace", "T"),
        ("direct", "no"),
        ("report_type", "3"),  # routine
        ("report_type", "4"),  # specials
    ]


def fetch_iem(
    client: PoliteClient,
    manifest: Manifest,
    station: str,
    first_year: int,
    today: date,
    now: datetime,
) -> int:
    n = 0
    for w in year_windows(first_year, today):
        if not needs_fetch(w, manifest.newest("iem_asos", w.id), today, open_days=10):
            continue
        query = urlencode(iem_params(station, w))
        url = f"{IEM_URL}?{query}"
        content = client.get(url)
        header = tuple(content.decode("utf-8").splitlines()[0].split(","))
        if header[: len(IEM_FIRST_COLUMNS)] != IEM_FIRST_COLUMNS:
            raise SourceError(f"IEM {w.id}: unexpected header {header[:8]}")
        rows = count_csv_rows(content)
        if rows == 0:
            raise SourceError(f"IEM {w.id}: no observations returned")
        manifest.record(
            source="iem_asos",
            window=w.id,
            filename=f"{station}_{w.id}.csv",
            content=content,
            rows=rows,
            url=url,
            fetched=now,
        )
        n += 1
    return n


def _release_key(m: tuple[str, str]) -> tuple[int, date]:
    last_year, stamp = m
    if len(stamp) == 6:  # MMDDYY
        rel = date(2000 + int(stamp[4:]), int(stamp[:2]), int(stamp[2:4]))
    else:  # MMDDYYYY
        rel = date(int(stamp[4:]), int(stamp[:2]), int(stamp[2:4]))
    return int(last_year), rel


def newest_hurdat(index_html: str) -> str:
    found = set(_HURDAT_RE.findall(index_html))
    if not found:
        raise SourceError("no Atlantic HURDAT2 files in the NHC index")
    last_year, stamp = max(found, key=_release_key)
    return f"hurdat2-1851-{last_year}-{stamp}.txt"


def fetch_hurdat(client: PoliteClient, manifest: Manifest, now: datetime) -> int:
    name = newest_hurdat(client.get(HURDAT_INDEX).decode("utf-8", "replace"))
    window = name.removesuffix(".txt")
    if manifest.newest("hurdat2", window) is not None:
        return 0
    content = client.get(HURDAT_INDEX + name)
    headers = sum(1 for line in content.decode("utf-8").splitlines() if line.startswith("AL"))
    if headers == 0:
        raise SourceError(f"{name}: no storm header lines")
    manifest.record(
        source="hurdat2",
        window=window,
        filename=name,
        content=content,
        rows=headers,
        url=HURDAT_INDEX + name,
        fetched=now,
        note="rows = storms",
    )
    return 1
