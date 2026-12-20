"""BTS On-Time Reporting (Marketing Carrier On-Time Performance, 1987-present) for CHS.

Each monthly zip (~28 MB) is streamed to a temporary file, filtered to flights with
`Origin == CHS` or `Dest == CHS`, and only that extract is snapshotted. The source zip's
name, size and sha256 go in the manifest note; the zip itself is deleted (ADR-0002, decision 5).
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from flood_mobility.http import PoliteClient
from flood_mobility.ingest import Window, month_end, needs_fetch
from flood_mobility.snapshots import Manifest, sha256_file

SOURCE = "bts_chs"
INDEX = "https://transtats.bts.gov/PREZIP/"
PREFIX = "On_Time_Reporting_Carrier_On_Time_Performance_1987_present"
_ZIP_RE = re.compile(rf"{PREFIX}_(\d{{4}})_(\d{{1,2}})\.zip")

# Column names as documented in the readme.html shipped inside each zip (checked 2026-12-20).
KEEP = (
    "FlightDate",
    "Reporting_Airline",
    "Flight_Number_Reporting_Airline",
    "Tail_Number",
    "Origin",
    "Dest",
    "CRSDepTime",
    "DepTime",
    "DepDelay",
    "DepDelayMinutes",
    "DepDel15",
    "CRSArrTime",
    "ArrTime",
    "ArrDelay",
    "ArrDelayMinutes",
    "ArrDel15",
    "Cancelled",
    "CancellationCode",
    "Diverted",
    "CarrierDelay",
    "WeatherDelay",
    "NASDelay",
    "SecurityDelay",
    "LateAircraftDelay",
    "TaxiOut",
    "TaxiIn",
    "WheelsOff",
    "WheelsOn",
)


class BtsError(RuntimeError):
    pass


def available_months(index_html: str) -> list[tuple[int, int]]:
    return sorted({(int(y), int(m)) for y, m in _ZIP_RE.findall(index_html)})


def zip_name(year: int, month: int) -> str:
    return f"{PREFIX}_{year}_{month}.zip"


def extract_airport(zip_path: Path, airport: str) -> tuple[bytes, int, int]:
    """Return (CSV bytes of the airport's flights, kept rows, total rows)."""
    with zipfile.ZipFile(zip_path) as zf:
        members = [n for n in zf.namelist() if n.lower().endswith(".csv")]
        if len(members) != 1:
            raise BtsError(f"{zip_path.name}: expected one CSV, found {members}")
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(KEEP)
        kept = total = 0
        with zf.open(members[0]) as raw:
            reader = csv.reader(io.TextIOWrapper(raw, encoding="utf-8", newline=""))
            header = next(reader)
            missing = [c for c in KEEP if c not in header]
            if missing:
                raise BtsError(f"{zip_path.name}: missing columns {missing}")
            idx = [header.index(c) for c in KEEP]
            i_org, i_dst = header.index("Origin"), header.index("Dest")
            for row in reader:
                total += 1
                if row[i_org] == airport or row[i_dst] == airport:
                    writer.writerow([row[i] for i in idx])
                    kept += 1
    return out.getvalue().encode("utf-8"), kept, total


@dataclass(frozen=True)
class MonthResult:
    window: Window
    name: str
    content: bytes
    kept: int
    total: int
    size: int
    digest: str


def _download_month(client: PoliteClient, cache_dir: Path, airport: str, w: Window) -> MonthResult:
    y, m = w.start.year, w.start.month
    name = zip_name(y, m)
    zpath = cache_dir / name
    size = client.download(INDEX + name, zpath)
    digest = sha256_file(zpath)
    content, kept, total = extract_airport(zpath, airport)
    zpath.unlink()
    if kept == 0:
        raise BtsError(f"{name}: no {airport} flights among {total} rows")
    return MonthResult(w, name, content, kept, total, size, digest)


def fetch(
    client: PoliteClient,
    manifest: Manifest,
    cache_dir: Path,
    airport: str,
    first: date,
    today: date,
    now: datetime,
    limit: int | None = None,
    log: bool = False,
    workers: int = 2,
    client_factory: Callable[[], PoliteClient] | None = None,
) -> int:
    """Fetch missing months. Up to `workers` downloads run at once (BTS serves ~240 KB/s per
    connection); snapshots are recorded on the calling thread."""
    months = available_months(client.get(INDEX).decode("utf-8", "replace"))
    if not months:
        raise BtsError("no monthly zips found in the BTS PREZIP index")
    todo: list[Window] = []
    for y, m in months:
        if (y, m) < (first.year, first.month):
            continue
        w = Window(f"{y:04d}-{m:02d}", date(y, m, 1), month_end(y, m))
        if needs_fetch(w, manifest.newest(SOURCE, w.id), today, open_days=0):
            todo.append(w)
    if limit is not None:
        todo = todo[:limit]
    clients = [client] + [
        (client_factory or PoliteClient)() for _ in range(max(0, min(workers, len(todo)) - 1))
    ]
    n = 0
    try:
        with ThreadPoolExecutor(max_workers=len(clients)) as pool:
            futures = [
                pool.submit(_download_month, clients[i % len(clients)], cache_dir, airport, w)
                for i, w in enumerate(todo)
            ]
            for fut in futures:
                try:
                    r = fut.result()
                except Exception:
                    for other in futures:
                        other.cancel()
                    raise
                manifest.record(
                    source=SOURCE,
                    window=r.window.id,
                    filename=f"{airport}_{r.window.id.replace('-', '_')}.csv",
                    content=r.content,
                    rows=r.kept,
                    url=INDEX + r.name,
                    fetched=now,
                    note=(
                        f"source_zip_sha256={r.digest}; source_zip_bytes={r.size}; "
                        f"source_rows={r.total}"
                    ),
                )
                n += 1
                if log:
                    print(f"bts {r.window.id}: {r.kept} {airport} flights of {r.total}", flush=True)
    finally:
        for c in clients[1:]:
            c.close()
    return n
