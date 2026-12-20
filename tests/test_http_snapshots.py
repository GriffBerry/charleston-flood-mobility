from datetime import UTC, date, datetime
from pathlib import Path, PurePosixPath

import httpx
import pytest

from flood_mobility.http import FetchError, PoliteClient
from flood_mobility.ingest import Window, month_windows, needs_fetch, year_windows
from flood_mobility.snapshots import (
    Manifest,
    SnapshotError,
    read_manifest,
    verify,
    write_snapshot,
)

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)


def client(handler: httpx.MockTransport, sleeps: list[float]) -> PoliteClient:
    return PoliteClient(transport=handler, sleep=sleeps.append, clock=lambda: 0.0, max_retries=2)


def test_retries_then_succeeds_and_waits_between_requests(tmp_path: Path) -> None:
    calls = {"n": 0}

    def handle(req: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        assert "charleston-flood-mobility" in req.headers["User-Agent"]
        return httpx.Response(503 if calls["n"] == 1 else 200, content=b"ok")

    sleeps: list[float] = []
    with client(httpx.MockTransport(handle), sleeps) as c:
        assert c.get("https://example.test/a") == b"ok"
        assert c.download("https://example.test/b", tmp_path / "f.bin") == 2
    assert (tmp_path / "f.bin").read_bytes() == b"ok"
    assert 2.0 in sleeps  # backoff after the 503
    assert 1.0 in sleeps  # 1 s gap between requests to the same host


def test_gives_up_on_404_and_network_errors() -> None:
    sleeps: list[float] = []
    c = client(httpx.MockTransport(lambda r: httpx.Response(404)), sleeps)
    with pytest.raises(FetchError, match="HTTP 404"):
        c.get("https://example.test/x")

    def boom(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=req)

    c = client(httpx.MockTransport(boom), sleeps)
    with pytest.raises(FetchError, match="network error"):
        c.get("https://example.test/x")


def test_windows_and_fetch_policy() -> None:
    today = date(2026, 12, 20)
    years = year_windows(2024, today)
    assert [w.id for w in years] == ["2024", "2025", "2026"]
    months = month_windows(date(2026, 11, 1), today)
    assert [(w.id, w.end) for w in months] == [
        ("2026-11", date(2026, 11, 30)),
        ("2026-12", date(2026, 12, 31)),
    ]
    old = Window("2020", date(2020, 1, 1), date(2020, 12, 31))
    assert needs_fetch(old, None, today, 90)
    m = Manifest(Path("/nonexistent"))
    assert m.rows == []


def test_manifest_records_revisions_and_is_write_once(tmp_path: Path) -> None:
    m = Manifest(tmp_path)
    kw = dict(source="s", window="2024", filename="f.csv", rows=1, url="u", fetched=NOW)
    first = m.record(content=b"a\n1\n", **kw)  # type: ignore[arg-type]
    assert first is not None
    assert m.record(content=b"a\n1\n", **kw) is None  # type: ignore[arg-type]
    second = m.record(content=b"a\n2\n", **kw)  # type: ignore[arg-type]
    assert second is not None and second.path != first.path
    assert len(m.revisions) == 1
    rows = read_manifest(tmp_path / "manifest.csv")
    assert len(rows) == 2
    assert verify(tmp_path, rows[0]).exists()
    w = Window("2024", date(2024, 1, 1), date(2024, 12, 31))
    assert not needs_fetch(w, first, date(2026, 12, 20), 90)
    with pytest.raises(SnapshotError):
        write_snapshot(tmp_path, PurePosixPath(first.path), b"different")
    (tmp_path / "manifest.csv").write_text("bad,header\n")
    with pytest.raises(SnapshotError):
        read_manifest(tmp_path / "manifest.csv")


def test_verify_detects_missing_and_altered(tmp_path: Path) -> None:
    m = Manifest(tmp_path)
    row = m.record(source="s", window="w", filename="f", content=b"x", rows=1, url="u", fetched=NOW)
    assert row is not None
    target = tmp_path / row.path
    target.chmod(0o644)
    target.write_bytes(b"y")
    with pytest.raises(SnapshotError, match="hash"):
        verify(tmp_path, row)
    target.unlink()
    with pytest.raises(SnapshotError, match="missing"):
        verify(tmp_path, row)
