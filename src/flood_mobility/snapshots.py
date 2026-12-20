"""Immutable dated snapshots and the committed manifest (ADR-0002).

A snapshot is keyed by source + request window + fetch date (UTC):
`snapshots/<source>/<window>/fetched=<YYYY-MM-DD>/<file>`. Files are written once and made
read-only. `data/manifest.csv` records every snapshot with its sha256; the build reads the
newest snapshot per (source, window).
"""

from __future__ import annotations

import csv
import fcntl
import hashlib
import stat
from dataclasses import asdict, dataclass, fields
from datetime import UTC, date, datetime
from pathlib import Path, PurePosixPath

MANIFEST_FIELDS = (
    "source",
    "window",
    "path",
    "sha256",
    "bytes",
    "rows",
    "fetched_at",
    "url",
    "note",
)


class SnapshotError(RuntimeError):
    """Raised when a snapshot is missing, altered, or would overwrite different bytes."""


@dataclass(frozen=True)
class ManifestRow:
    source: str
    window: str
    path: str  # relative to the data dir, POSIX style
    sha256: str
    bytes: int
    rows: int
    fetched_at: str  # ISO 8601 UTC, seconds
    url: str
    note: str = ""

    @property
    def fetched_date(self) -> date:
        return datetime.fromisoformat(self.fetched_at.replace("Z", "+00:00")).date()


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def utc_now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def iso_z(ts: datetime) -> str:
    return ts.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def snapshot_relpath(source: str, window: str, fetched: date, filename: str) -> PurePosixPath:
    return (
        PurePosixPath("snapshots") / source / window / f"fetched={fetched.isoformat()}" / filename
    )


def write_snapshot(data_dir: Path, rel: PurePosixPath, content: bytes) -> None:
    """Write once and make read-only. Same bytes already there is fine; different bytes stop."""
    target = data_dir / Path(rel)
    if target.exists():
        if sha256_file(target) != sha256_bytes(content):
            raise SnapshotError(f"refusing to overwrite {rel} with different bytes")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_bytes(content)
    tmp.replace(target)
    target.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)


def read_manifest(path: Path) -> list[ManifestRow]:
    if not path.exists():
        return []
    with path.open(newline="") as fh:
        reader = csv.DictReader(fh)
        if tuple(reader.fieldnames or ()) != MANIFEST_FIELDS:
            raise SnapshotError(f"{path} has unexpected columns {reader.fieldnames}")
        return [
            ManifestRow(
                source=r["source"],
                window=r["window"],
                path=r["path"],
                sha256=r["sha256"],
                bytes=int(r["bytes"]),
                rows=int(r["rows"]),
                fetched_at=r["fetched_at"],
                url=r["url"],
                note=r["note"],
            )
            for r in reader
        ]


def write_manifest(path: Path, rows: list[ManifestRow]) -> None:
    """Rewrite the manifest sorted by (source, window, fetched_at) so diffs stay small."""
    ordered = sorted(rows, key=lambda r: (r.source, r.window, r.fetched_at, r.path))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".csv.tmp")
    with tmp.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=[f.name for f in fields(ManifestRow)])
        writer.writeheader()
        for row in ordered:
            writer.writerow(asdict(row))
    tmp.replace(path)


def latest(
    rows: list[ManifestRow], source: str | None = None
) -> dict[tuple[str, str], ManifestRow]:
    """Newest snapshot per (source, window)."""
    out: dict[tuple[str, str], ManifestRow] = {}
    for row in rows:
        if source is not None and row.source != source:
            continue
        key = (row.source, row.window)
        if key not in out or row.fetched_at > out[key].fetched_at:
            out[key] = row
    return out


def verify(data_dir: Path, row: ManifestRow) -> Path:
    """Return the snapshot path after checking it exists and matches its recorded hash."""
    target = data_dir / Path(row.path)
    if not target.exists():
        raise SnapshotError(f"missing snapshot {row.path} (run `make data` or `make restore`)")
    if sha256_file(target) != row.sha256:
        raise SnapshotError(f"{row.path} does not match its manifest hash")
    return target


class Manifest:
    """The manifest plus the rule for recording a new fetch."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.path = data_dir / "manifest.csv"
        self.rows = read_manifest(self.path)
        self.added: list[ManifestRow] = []
        self.revisions: list[tuple[ManifestRow, ManifestRow]] = []

    def newest(self, source: str, window: str) -> ManifestRow | None:
        return latest(self.rows, source).get((source, window))

    def record(
        self,
        *,
        source: str,
        window: str,
        filename: str,
        content: bytes,
        rows: int,
        url: str,
        fetched: datetime,
        note: str = "",
    ) -> ManifestRow | None:
        """Store a fetch. Unchanged bytes add nothing; changed bytes add a dated revision."""
        digest = sha256_bytes(content)
        prev = self.newest(source, window)
        if prev is not None and prev.sha256 == digest:
            return None
        rel = snapshot_relpath(source, window, fetched.date(), filename)
        if prev is not None and prev.path == str(rel):
            # A second, different fetch on the same day: keep both by suffixing the time.
            rel = snapshot_relpath(source, window, fetched.date(), f"{fetched:%H%M%S}-{filename}")
        write_snapshot(self.data_dir, rel, content)
        row = ManifestRow(
            source=source,
            window=window,
            path=str(rel),
            sha256=digest,
            bytes=len(content),
            rows=rows,
            fetched_at=iso_z(fetched),
            url=url,
            note=note,
        )
        if prev is not None:
            self.revisions.append((prev, row))
        self.rows.append(row)
        self.added.append(row)
        self.save()
        return row

    def save(self) -> None:
        """Merge our rows into the on-disk manifest under a lock.

        Fetchers for different sources may run in parallel processes; each re-reads the file
        and adds what it is missing, so no process drops another's rows.
        """
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock = self.path.with_suffix(".lock")
        with lock.open("w") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            on_disk = read_manifest(self.path)
            known = {r.path for r in on_disk}
            merged = on_disk + [r for r in self.rows if r.path not in known]
            write_manifest(self.path, merged)
            self.rows = merged
