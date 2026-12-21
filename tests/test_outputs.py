import io
import json
import tarfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from tests.conftest import FIXTURE_DATA, ROOT

from flood_mobility import analyze, automation, charts, cli, readme, release, report, site
from flood_mobility.fetch import FetchResult
from flood_mobility.snapshots import Manifest, SnapshotError, read_manifest


@pytest.fixture(scope="module")
def results(built_warehouse: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("results")
    analyze.run_exposure(built_warehouse, ROOT / "config", out)
    analyze.run_flights(built_warehouse, ROOT / "config", out, reps=20)
    return out


def test_report_and_templates_are_deterministic(results: Path) -> None:
    r = report.load(results)
    assert r.headline.startswith("Charleston Harbor spent")
    assert len(r.findings) == 3
    assert any("tidal flood hours" in x for x in r.limits)
    assert readme.render(results, FIXTURE_DATA) == readme.render(results, FIXTURE_DATA)


@pytest.mark.parametrize("verdict", ["effect", "no effect", "inconclusive"])
def test_every_verdict_has_a_sentence(results: Path, verdict: str) -> None:
    fl = json.loads((results / "flights_summary.json").read_text())
    fl["h3_verdict"] = verdict
    assert "90%" in report.flights_sentence(fl) or "interval" in report.flights_sentence(fl)
    assert report.flights_headline(fl).endswith(".")


def test_site_builds_all_pages_and_specs_render(results: Path, tmp_path: Path) -> None:
    pages = site.build(results, tmp_path / "site", FIXTURE_DATA, built=datetime(2026, 12, 20))
    names = {p.name for p in pages}
    assert names == {"index.html", "exposure.html", "flights.html", "method.html"}
    html = (tmp_path / "site" / "flights.html").read_text()
    assert "integrity=" in html and "Pre-registered verdict" in html
    r = report.load(results)
    specs, tables = site.flight_specs_tables(r)
    for spec in [charts.exposure_spec(r.yearly), charts.nws_spec(r.nws), *specs.values()]:
        assert charts.render_svg(spec).startswith("<svg")
    assert tables["main"].rows
    # Coefficient x-axis titles stay inside a narrow (phone) plot: anchored at the axis end.
    x_enc = specs["main"]["layer"][2]["layer"][0]["encoding"]["x"]
    assert x_enc["axis"]["titleAnchor"] == "end"


def test_site_without_flight_results(results: Path, tmp_path: Path) -> None:
    partial = tmp_path / "res"
    partial.mkdir()
    for f in results.iterdir():
        if not f.name.startswith(("flight", "event", "delay")):
            (partial / f.name).write_bytes(f.read_bytes())
    pages = site.build(partial, tmp_path / "s", FIXTURE_DATA)
    assert "flights.html" not in {p.name for p in pages}
    assert "pending" in report.load(partial).findings[-1]


def test_cli_site_writes_readme_and_figure(results: Path, tmp_path: Path) -> None:
    args = [
        "site",
        "--results",
        str(results),
        "--data-dir",
        str(FIXTURE_DATA),
        "--out",
        str(tmp_path / "s"),
        "--readme",
        str(tmp_path / "README.md"),
        "--figure",
        str(tmp_path / "f.svg"),
    ]
    assert cli.main(args) == 0
    text = (tmp_path / "README.md").read_text()
    assert text.startswith("# Charleston flooding")
    assert "github.com/GriffBerry/charleston-flood-mobility/actions" in text
    assert readme.write(results, FIXTURE_DATA, tmp_path / "README.md") is False


def test_release_pack_extract_restore(tmp_path: Path) -> None:
    rows = read_manifest(FIXTURE_DATA / "manifest.csv")
    assets = release.pack(FIXTURE_DATA, rows, tmp_path / "rel")
    assert len(assets) == len({r.source for r in rows})
    data = tmp_path / "data"
    data.mkdir()
    (data / "manifest.csv").write_bytes((FIXTURE_DATA / "manifest.csv").read_bytes())

    def fake_gh(args: Any) -> str:
        if args[1] == "list":
            return json.dumps([{"tagName": "data-1"}, {"tagName": "other"}])
        dest = Path(args[args.index("--dir") + 1])
        for a in assets:
            (dest / a.name).write_bytes(a.read_bytes())
        return ""

    assert release.restore(data, run=fake_gh) == len(rows)
    assert release.restore(data, run=fake_gh) == 0  # already there
    (data / "manifest.csv").write_text(
        (data / "manifest.csv").read_text() + "x,w,snapshots/x/missing.csv,ab,1,1,t,u,\n"
    )
    with pytest.raises(SnapshotError, match="not restored"):
        release.restore(data, run=fake_gh)


def test_extract_refuses_paths_outside_snapshots(tmp_path: Path) -> None:
    bad = tmp_path / "bad.tar.gz"
    with tarfile.open(bad, "w:gz") as tf:
        info = tarfile.TarInfo("../evil.txt")
        info.size = 1
        tf.addfile(info, io.BytesIO(b"x"))
    with pytest.raises(SnapshotError, match="unexpected member"):
        release.extract(bad, tmp_path)


def test_refresh_outcomes(tmp_path: Path) -> None:
    m = Manifest(tmp_path)
    row = m.record(
        source="s",
        window="w",
        filename="f",
        content=b"x",
        rows=1,
        url="u",
        fetched=datetime(2026, 12, 20, tzinfo=UTC),
    )
    assert row is not None
    res = FetchResult(added=[row], revisions=[(row, row)])
    ok = automation.refresh(tmp_path / "r", [("fetch", lambda: res), ("build", lambda: None)])
    assert ok.status == "ok" and ok.new_snapshots == [row.path] and len(ok.revisions) == 1
    assert (tmp_path / "r" / "issue.md").read_text() == ""

    def boom() -> None:
        raise ValueError("schema broke")

    bad = automation.refresh(tmp_path / "r", [("fetch", lambda: res), ("build", boom)])
    assert bad.status == "failed" and bad.stage == "build"
    assert "schema broke" in (tmp_path / "r" / "issue.md").read_text()
    sim = automation.refresh(tmp_path / "r", [], simulate_failure=True)
    assert sim.stage == "simulated"
    assert json.loads((tmp_path / "r" / "outcome.json").read_text())["status"] == "failed"


def test_cli_release_assets_and_refresh(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    outcome = tmp_path / "outcome.json"
    first = read_manifest(FIXTURE_DATA / "manifest.csv")[0]
    outcome.write_text(json.dumps({"new_snapshots": [first.path]}))
    assert (
        cli.main(
            [
                "release-assets",
                "--data-dir",
                str(FIXTURE_DATA),
                "--out",
                str(tmp_path / "rel"),
                "--outcome",
                str(outcome),
            ]
        )
        == 0
    )
    assert len(list((tmp_path / "rel").glob("*.tar.gz"))) == 1
    names = [name for name, _ in cli.weekly_stages(tmp_path)]
    assert names == ["thresholds", "fetch", "build", "analyze", "site"]
    monkeypatch.setattr(cli, "weekly_stages", lambda d: [("noop", lambda: None)])
    assert cli.main(["refresh", "--data-dir", str(tmp_path / "d")]) == 0
    monkeypatch.setattr(release, "restore", lambda d: 3)
    assert cli.main(["restore", "--data-dir", str(tmp_path)]) == 0
