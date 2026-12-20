import io
import zipfile
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest
from tests.conftest import FIXTURE_DATA

from flood_mobility import cli, fetch
from flood_mobility.http import PoliteClient
from flood_mobility.ingest import bts, coops, simple
from flood_mobility.snapshots import latest, read_manifest

NOW = datetime(2005, 1, 10, 12, 0, tzinfo=UTC)


def fixture_bytes(source: str, window: str) -> bytes:
    row = latest(read_manifest(FIXTURE_DATA / "manifest.csv"))[(source, window)]
    return (FIXTURE_DATA / row.path).read_bytes()


def bts_zip(rows_csv: bytes) -> bytes:
    text = rows_csv.decode()
    header, *body = text.splitlines()
    full = "Extra," + header + "\n" + "".join(f"x,{line}\n" for line in body)
    full += "x," + ",".join(["2004-09-01", "AA", "1", "N1", "ATL", "ORD"] + [""] * 22) + "\n"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("On_Time.csv", full)
    return buf.getvalue()


def upstream(req: httpx.Request) -> httpx.Response:
    url = str(req.url)
    if url.startswith(coops.API):
        product = req.url.params["product"]
        if req.url.params["begin_date"].startswith("1950"):
            return httpx.Response(200, content=b"Error: No data was found. This product may not")
        source = {"hourly_height": "coops_hourly", "high_low": "coops_hilo"}.get(product)
        if source:
            return httpx.Response(200, content=fixture_bytes(source, "2004"))
        return httpx.Response(200, content=fixture_bytes("coops_6min", "2004-10"))
    if url == simple.NWS_EVENTS_URL:
        return httpx.Response(200, content=fixture_bytes("nws_events", "all"))
    if url.startswith(simple.IEM_URL):
        return httpx.Response(200, content=fixture_bytes("iem_asos", "2004"))
    if url == simple.HURDAT_INDEX:
        html = (
            '<a href="hurdat2-1851-2024-040225.txt">a</a> '
            '<a href="hurdat2-1851-2025-092326.txt">b</a>'
        )
        return httpx.Response(200, text=html)
    if url.startswith(simple.HURDAT_INDEX):
        return httpx.Response(200, content=fixture_bytes("hurdat2", "hurdat2-1851-2025-092326"))
    if url == bts.INDEX:
        return httpx.Response(200, text=f'<a href="{bts.zip_name(2004, 9)}">x</a>')
    if url.startswith(bts.INDEX):
        return httpx.Response(200, content=bts_zip(fixture_bytes("bts_chs", "2004-09")))
    return httpx.Response(404)


def fake_client() -> PoliteClient:
    return PoliteClient(transport=httpx.MockTransport(upstream), sleep=lambda s: None)


def test_fetch_all_sources_into_snapshots(tmp_path: Path) -> None:
    res = fetch.run(tmp_path, fetch.ALL_SOURCES, client=fake_client(), now=NOW, log=True)
    assert res.requests["coops_hourly"] == 85  # 1921..2005
    assert res.requests["coops_6min"] == 109  # 1996-01..2005-01
    assert res.requests["iem_asos"] == 2
    assert res.requests["hurdat2"] == 1
    assert res.requests["bts_chs"] == 1
    rows = read_manifest(tmp_path / "manifest.csv")
    empty = [r for r in rows if r.rows == 0]
    assert {r.window for r in empty} == {"1950"}
    bts_row = next(r for r in rows if r.source == "bts_chs")
    assert bts_row.rows == 2420 and "source_rows=2421" in bts_row.note
    # A second run on the same day fetches nothing new.
    again = fetch.run(
        tmp_path, ("coops_hourly", "hurdat2", "bts_chs"), client=fake_client(), now=NOW
    )
    assert again.requests == {"coops_hourly": 0, "hurdat2": 0, "bts_chs": 0}


def test_unknown_source_and_bad_answers(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unknown source"):
        fetch.run(tmp_path, ["nope"], client=fake_client(), now=NOW)
    with pytest.raises(coops.CoopsError):
        coops.parse(b"Error: something else broke", coops.PRODUCTS["coops_hourly"])
    with pytest.raises(coops.CoopsError, match="header"):
        coops.parse(b"a,b\n1,2\n", coops.PRODUCTS["coops_hourly"])
    with pytest.raises(simple.SourceError):
        simple.newest_hurdat("<html></html>")
    assert bts.available_months(f"{bts.zip_name(2004, 1)} {bts.zip_name(2003, 12)}") == [
        (2003, 12),
        (2004, 1),
    ]


def test_bts_rejects_missing_columns(tmp_path: Path) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("x.csv", "FlightDate,Origin,Dest\n2004-01-01,CHS,ATL\n")
    path = tmp_path / "z.zip"
    path.write_bytes(buf.getvalue())
    with pytest.raises(bts.BtsError, match="missing columns"):
        bts.extract_airport(path, "CHS")


def test_hurdat_release_order() -> None:
    html = (
        "hurdat2-1851-2025-02272026.txt hurdat2-1851-2025-092326.txt hurdat2-1851-2024-040425.txt"
    )
    assert simple.newest_hurdat(html) == "hurdat2-1851-2025-092326.txt"
    assert date(2026, 9, 23) > date(2026, 2, 27)


def test_cli_fetch_uses_default_client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(fetch, "PoliteClient", fake_client)
    monkeypatch.setattr(fetch, "utc_now", lambda: NOW)
    assert cli.main(["fetch", "hurdat2", "--data-dir", str(tmp_path)]) == 0
    assert (tmp_path / "manifest.csv").exists()
