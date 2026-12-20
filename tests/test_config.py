from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from flood_mobility.cli import main
from flood_mobility.config import (
    ThresholdMismatchError,
    load_metadata,
    load_station_config,
    mllw_above_stnd,
    stnd_to_mllw,
    verify_against_metadata,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "thresholds.toml"
META = ROOT / "tests" / "fixtures" / "coops_station_8665530.json"


@pytest.fixture
def meta() -> dict[str, Any]:
    return load_metadata(META)


def test_config_loads_three_increasing_thresholds() -> None:
    cfg = load_station_config(CONFIG)
    assert cfg.station_id == "8665530"
    assert [t.name for t in cfg.thresholds] == ["minor", "moderate", "major"]
    assert [t.ft_mllw for t in cfg.thresholds] == [7.0, 7.5, 8.0]
    assert cfg.threshold("major").metadata_key == "nws_major"
    with pytest.raises(KeyError):
        cfg.threshold("record")


def test_stnd_to_mllw() -> None:
    assert stnd_to_mllw(9.77, 2.76) == pytest.approx(7.01)


def test_metadata_matches_config(meta: dict[str, Any]) -> None:
    implied = verify_against_metadata(load_station_config(CONFIG), meta)
    assert implied == {"minor": 7.01, "moderate": 7.51, "major": 8.01}


def test_mismatch_fails_loudly(meta: dict[str, Any]) -> None:
    bad = copy.deepcopy(meta)
    bad["stations"][0]["floodlevels"]["nws_minor"] = 10.4  # a NOS value, not NWS
    with pytest.raises(ThresholdMismatchError, match="minor"):
        verify_against_metadata(load_station_config(CONFIG), bad)


def test_missing_level_fails(meta: dict[str, Any]) -> None:
    bad = copy.deepcopy(meta)
    del bad["stations"][0]["floodlevels"]["nws_major"]
    with pytest.raises(ThresholdMismatchError, match="missing"):
        verify_against_metadata(load_station_config(CONFIG), bad)


def test_epoch_change_fails(meta: dict[str, Any]) -> None:
    bad = copy.deepcopy(meta)
    bad["stations"][0]["datums"]["epoch"] = "2002-2020"
    with pytest.raises(ThresholdMismatchError, match="epoch"):
        verify_against_metadata(load_station_config(CONFIG), bad)


def test_wrong_station_fails(meta: dict[str, Any]) -> None:
    bad = copy.deepcopy(meta)
    bad["stations"][0]["id"] = "8670870"
    with pytest.raises(ThresholdMismatchError, match="station"):
        verify_against_metadata(load_station_config(CONFIG), bad)


def test_datum_units_and_presence(meta: dict[str, Any]) -> None:
    assert mllw_above_stnd(meta) == 2.76
    metres = copy.deepcopy(meta)
    metres["stations"][0]["datums"]["units"] = "meters"
    with pytest.raises(ValueError, match="feet"):
        mllw_above_stnd(metres)
    no_mllw = copy.deepcopy(meta)
    no_mllw["stations"][0]["datums"]["datums"] = []
    with pytest.raises(ValueError, match="MLLW"):
        mllw_above_stnd(no_mllw)
    two = copy.deepcopy(meta)
    two["stations"].append(two["stations"][0])
    with pytest.raises(ValueError, match="one station"):
        mllw_above_stnd(two)


def test_config_rejects_bad_files(tmp_path: Path) -> None:
    text = CONFIG.read_text(encoding="utf-8")
    metres = tmp_path / "m.toml"
    metres.write_text(text.replace('units = "ft"', 'units = "m"'), encoding="utf-8")
    with pytest.raises(ValueError, match="MLLW feet"):
        load_station_config(metres)
    unordered = tmp_path / "u.toml"
    unordered.write_text(text.replace("ft_mllw = 7.5", "ft_mllw = 8.5"), encoding="utf-8")
    with pytest.raises(ValueError, match="increasing"):
        load_station_config(unordered)


def test_cli_check_thresholds(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check-thresholds", "--config", str(CONFIG), "--metadata", str(META)]) == 0
    out = capsys.readouterr().out
    assert "minor" in out and "7.01" in out
