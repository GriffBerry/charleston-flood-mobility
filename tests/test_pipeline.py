import json
from pathlib import Path

import duckdb
import pandas as pd
import pytest
from tests.conftest import ROOT

from flood_mobility import analyze, cli, flights
from flood_mobility.config import load_events_config

CFG = load_events_config(ROOT / "config" / "events.toml")


def test_marts_have_expected_shape(built_warehouse: Path) -> None:
    con = duckdb.connect(str(built_warehouse))
    years = con.execute(
        "select year, hours_observed, hours_possible from mart_exposure_yearly "
        "where year in (1989, 2004) order by year"
    ).fetchall()
    assert years[1] == (2004, 8784, 8784)
    nws = dict(con.execute("select year, nws_events from mart_nws_comparison").fetchall())
    assert set(nws) >= {1989, 2004}
    panel = con.execute(
        "select count(*), sum(dep_scheduled), count(*) filter (where tropical), "
        "max(hour_utc) from mart_flight_panel"
    ).fetchone()
    con.close()
    assert panel is not None
    # 2004-01-01 00:00 UTC to the last scheduled flight (Oct 31 local = Nov 1 UTC), no gaps.
    assert str(panel[3]).startswith("2004-11-01")
    assert panel[0] == 24 * 305 + panel[3].hour + 1
    assert panel[1] > 2000
    assert panel[2] > 0  # Frances / Jeanne put KCHS inside a 34-kt radius


def test_exposure_and_flights_results(built_warehouse: Path, tmp_path: Path) -> None:
    ex = analyze.run_exposure(built_warehouse, ROOT / "config", tmp_path)
    assert ex["last_full_year"] == 2004
    assert ex["eighties_minor_mean"] == 10.0  # 1989: 10 hourly readings >= 7.0 ft
    fl = analyze.run_flights(built_warehouse, ROOT / "config", tmp_path, reps=20)
    assert fl["h3_verdict"] in {"effect", "no effect", "inconclusive"}
    assert fl["hours_in_main_model"] > 500
    for name in (
        "exposure_yearly.csv",
        "nws_comparison.csv",
        "flight_models.csv",
        "event_study.csv",
        "delay_causes.csv",
        "flights_summary.json",
    ):
        assert (tmp_path / name).exists(), name
    table = pd.read_csv(tmp_path / "flight_models.csv")
    assert set(table["model"]) >= {"main", "no_weather", "dose", "placebo_lead_48h", "rob_hac"}
    main = table[table["model"] == "main"].set_index("term")
    assert main.loc["tide_flood", ["coef", "boot_lo", "boot_hi"]].notna().all()
    # Two months of fixture data: some flags never occur, so they are reported as NaN.
    assert main["coef"].isna().sum() < len(main)
    summary = json.loads((tmp_path / "flights_summary.json").read_text())
    assert summary["band_pp"] == 2.0


def test_prepare_flags_follow_config(built_warehouse: Path) -> None:
    panel = flights.prepare(flights.read_panel(built_warehouse), CFG)
    hit = panel.dropna(subset=["tide_ft"])
    assert ((hit["tide_ft"] >= 7.0) == (hit["tide_flood"] == 1)).all()
    bins = [c for c, _, _ in flights.dose_terms(CFG.dose_bins_ft)]
    assert bins[0] == "tide_6.00_6.50" and bins[-1] == "tide_8.00_up"
    assert len(flights.rows_for(panel, "no_covid")) == len(panel)


def test_cli_build_and_analyze(built_warehouse: Path, tmp_path: Path) -> None:
    out = tmp_path / "res"
    assert (
        cli.main(["analyze", "--db", str(built_warehouse), "--out", str(out), "--exposure-only"])
        == 0
    )
    assert (out / "exposure_summary.json").exists()


@pytest.mark.parametrize("year", [2004])
def test_holidays_seed_matches_generator(year: int) -> None:
    from flood_mobility.holidays import seed_csv

    assert (ROOT / "dbt" / "seeds" / "us_federal_holidays.csv").read_text() == seed_csv()
    assert "2004-07-05,Independence Day (observed),true" in seed_csv()
