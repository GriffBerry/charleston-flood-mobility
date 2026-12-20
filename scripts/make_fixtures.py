"""Cut small real-data fixtures for tests and CI from local snapshots (run once, by hand).

Fixture windows: tides for 1989 and 2004 (full years), 6-minute tides for Oct 2004, NWS events
for 1989 and 2004, and KCHS weather + CHS flights for Sep-Oct 2004 (the 2004 hurricane
season: Frances, Ivan and Jeanne passed near Charleston). HURDAT2 keeps 2004 storms only.
All sources are US-government or public-domain data (see README, Sources).
"""

from __future__ import annotations

import csv
import io
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from flood_mobility.snapshots import Manifest, latest, read_manifest, verify

SRC = Path("data")
DST = Path("tests/fixtures/data")
FETCHED = datetime(2026, 12, 20, 0, 0, tzinfo=UTC)


def lines_where(content: bytes, keep) -> bytes:  # type: ignore[no-untyped-def]
    text = content.decode("utf-8-sig")
    rows = text.splitlines(keepends=True)
    return (rows[0] + "".join(r for r in rows[1:] if keep(r))).encode()


def main() -> None:
    if DST.exists():
        shutil.rmtree(DST, onerror=lambda f, p, e: (Path(p).chmod(0o644), Path(p).unlink()))
    DST.mkdir(parents=True)
    rows = read_manifest(SRC / "manifest.csv")
    newest = latest(rows)
    m = Manifest(DST)

    def add(source: str, window: str, content: bytes, n: int) -> None:
        row = newest[(source, window)]
        name = Path(row.path).name
        m.record(
            source=source,
            window=window,
            filename=name,
            content=content,
            rows=n,
            url=row.url,
            fetched=FETCHED,
            note="test fixture (sliced)",
        )

    def body(source: str, window: str) -> bytes:
        return verify(SRC, newest[(source, window)]).read_bytes()

    for w in ("1989", "2004"):
        for s in ("coops_hourly", "coops_hilo"):
            c = body(s, w)
            add(s, w, c, c.count(b"\n") - 1)
    c = body("coops_6min", "2004-10")
    add("coops_6min", "2004-10", c, c.count(b"\n") - 1)

    c = lines_where(body("nws_events", "all"), lambda r: r.startswith(("1989,", "2004,")))
    add("nws_events", "all", c, c.count(b"\n") - 1)

    raw = body("iem_asos", "2004").decode()
    rd = list(csv.DictReader(io.StringIO(raw)))
    keep_cols = [
        "station",
        "valid",
        "lon",
        "lat",
        "elevation",
        "sknt",
        "gust",
        "p01i",
        "vsby",
        "skyc1",
        "skyc2",
        "skyc3",
        "skyc4",
        "skyl1",
        "skyl2",
        "skyl3",
        "skyl4",
        "wxcodes",
        "metar",
    ]
    out = io.StringIO()
    wr = csv.DictWriter(out, fieldnames=keep_cols, extrasaction="ignore", lineterminator="\n")
    wr.writeheader()
    kept = [r for r in rd if r["valid"][:7] in ("2004-09", "2004-10")]
    wr.writerows(kept)
    add("iem_asos", "2004", out.getvalue().encode(), len(kept))

    hur_row = max((r for r in newest.values() if r.source == "hurdat2"), key=lambda r: r.window)
    text = verify(SRC, hur_row).read_text()
    keep_lines: list[str] = []
    take = False
    for line in text.splitlines(keepends=True):
        if line.startswith("AL"):
            take = line[4:8] == "2004"
        if take:
            keep_lines.append(line)
    c = "".join(keep_lines).encode()
    m.record(
        source="hurdat2",
        window=hur_row.window,
        filename=Path(hur_row.path).name,
        content=c,
        rows=sum(1 for x in keep_lines if x.startswith("AL")),
        url=hur_row.url,
        fetched=FETCHED,
        note="test fixture (2004 storms only)",
    )

    for w in ("2004-09", "2004-10"):
        c = body("bts_chs", w)
        add("bts_chs", w, c, c.count(b"\n") - 1)
    m.save()
    total = sum(p.stat().st_size for p in DST.rglob("*") if p.is_file())
    print(f"wrote {len(m.rows)} fixture snapshots, {total / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
