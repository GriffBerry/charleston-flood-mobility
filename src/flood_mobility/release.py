"""Snapshots as GitHub Release assets (ADR-0002, decision 5), and restoring them.

`pack` writes one `snapshots-<source>.tar.gz` per source holding the given snapshot files
(paths relative to the data dir) plus NOTES.md. `restore` downloads every `data-*` release
with the GitHub CLI, extracts it safely, and checks every manifest row against its sha256.
Large BTS zips are never re-hosted: only the CHS extracts are in the manifest.
"""

from __future__ import annotations

import json
import subprocess
import tarfile
import tempfile
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path, PurePosixPath

from flood_mobility.snapshots import ManifestRow, SnapshotError, read_manifest, verify

REPO = "GriffBerry/charleston-flood-mobility"
Runner = Callable[[Sequence[str]], str]


def gh(args: Sequence[str]) -> str:
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def pack(data_dir: Path, rows: Iterable[ManifestRow], out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    by_source: dict[str, list[ManifestRow]] = defaultdict(list)
    for r in rows:
        by_source[r.source].append(r)
    written = []
    lines = [
        "Dated snapshots used by this project, byte-for-byte as fetched. Each file's sha256 is",
        "in `data/manifest.csv` at the commit that added it.",
        "",
        "Sources: NOAA CO-OPS, NWS Charleston, Iowa Environmental Mesonet, NHC HURDAT2 and",
        "BTS On-Time Reporting (CHS rows only). US-government and public-domain data.",
        "",
        "| Asset | Snapshots |",
        "|---|---|",
    ]
    for source in sorted(by_source):
        name = f"snapshots-{source}.tar.gz"
        target = out_dir / name
        with tarfile.open(target, "w:gz") as tf:
            for r in sorted(by_source[source], key=lambda r: r.path):
                tf.add(verify(data_dir, r), arcname=r.path)
        written.append(target)
        lines.append(f"| {name} | {len(by_source[source])} |")
    (out_dir / "NOTES.md").write_text("\n".join(lines) + "\n")
    return written


def extract(archive: Path, data_dir: Path) -> int:
    """Extract snapshot files only; refuse anything outside snapshots/. Returns files added."""
    n = 0
    with tarfile.open(archive, "r:gz") as tf:
        for m in tf.getmembers():
            p = PurePosixPath(m.name)
            if not m.isfile() or p.is_absolute() or ".." in p.parts or p.parts[0] != "snapshots":
                raise SnapshotError(f"{archive.name}: unexpected member {m.name!r}")
            target = data_dir / Path(*p.parts)
            if target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            src = tf.extractfile(m)
            if src is None:  # pragma: no cover - isfile() guarantees a stream
                continue
            target.write_bytes(src.read())
            target.chmod(0o444)
            n += 1
    return n


def restore(data_dir: Path, repo: str = REPO, run: Runner = gh) -> int:
    tags = [
        t["tagName"]
        for t in json.loads(
            run(["release", "list", "--repo", repo, "--json", "tagName", "--limit", "500"])
        )
        if t["tagName"].startswith("data-")
    ]
    added = 0
    with tempfile.TemporaryDirectory() as tmp:
        for tag in sorted(tags):
            d = Path(tmp) / tag
            d.mkdir()
            run(
                [
                    "release",
                    "download",
                    tag,
                    "--repo",
                    repo,
                    "--dir",
                    str(d),
                    "--pattern",
                    "*.tar.gz",
                ]
            )
            for archive in sorted(d.glob("*.tar.gz")):
                added += extract(archive, data_dir)
    missing = []
    for row in read_manifest(data_dir / "manifest.csv"):
        try:
            verify(data_dir, row)
        except SnapshotError:
            missing.append(row.path)
    if missing:
        raise SnapshotError(f"{len(missing)} manifest snapshots not restored, e.g. {missing[0]}")
    return added
