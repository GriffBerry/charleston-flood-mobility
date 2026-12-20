"""Flood-threshold configuration and its check against NOAA station metadata.

Thresholds live in ``config/thresholds.toml`` in feet above MLLW. CO-OPS publishes the same
NWS thresholds relative to *station datum* (STND), so we convert and compare. If NOAA ever
re-levels the gauge or adopts a new tidal datum epoch, this check fails loudly instead of
silently counting floods against a stale line.
"""

from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

DEFAULT_TOLERANCE_FT = 0.02


class ThresholdMismatchError(ValueError):
    """Configured thresholds disagree with the station metadata."""


@dataclass(frozen=True)
class Threshold:
    name: str
    ft_mllw: float
    metadata_key: str
    source: str


@dataclass(frozen=True)
class StationConfig:
    station_id: str
    name: str
    datum: str
    units: str
    datum_epoch: str
    metadata_url: str
    thresholds: tuple[Threshold, ...]

    def threshold(self, name: str) -> Threshold:
        for t in self.thresholds:
            if t.name == name:
                return t
        raise KeyError(name)


def load_station_config(path: Path) -> StationConfig:
    """Read and sanity-check ``thresholds.toml``."""
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    st = raw["station"]
    if st["datum"] != "MLLW" or st["units"] != "ft":
        raise ValueError(f"expected MLLW feet, got {st['datum']} {st['units']}")
    thresholds = tuple(
        Threshold(
            name=t["name"],
            ft_mllw=float(t["ft_mllw"]),
            metadata_key=t["metadata_key"],
            source=t["source"],
        )
        for t in raw["threshold"]
    )
    values = [t.ft_mllw for t in thresholds]
    if values != sorted(values) or len(set(values)) != len(values):
        raise ValueError(f"thresholds must be strictly increasing: {values}")
    return StationConfig(
        station_id=st["id"],
        name=st["name"],
        datum=st["datum"],
        units=st["units"],
        datum_epoch=st["datum_epoch"],
        metadata_url=st["metadata_url"],
        thresholds=thresholds,
    )


def stnd_to_mllw(value_stnd: float, mllw_stnd: float) -> float:
    """Convert a height above station datum to a height above MLLW (same units)."""
    return value_stnd - mllw_stnd


def _station(meta: dict[str, Any]) -> dict[str, Any]:
    stations = meta["stations"]
    if len(stations) != 1:
        raise ValueError(f"expected one station in metadata, got {len(stations)}")
    station: dict[str, Any] = stations[0]
    return station


def mllw_above_stnd(meta: dict[str, Any]) -> float:
    """MLLW's height above station datum, in feet, from CO-OPS ``datums`` metadata."""
    datums = _station(meta)["datums"]
    if datums.get("units") != "feet":
        raise ValueError(f"expected datums in feet, got {datums.get('units')}")
    for d in datums["datums"]:
        if d["name"] == "MLLW":
            return float(d["value"])
    raise ValueError("MLLW not found in station datums")


def verify_against_metadata(
    cfg: StationConfig, meta: dict[str, Any], tol_ft: float = DEFAULT_TOLERANCE_FT
) -> dict[str, float]:
    """Check each configured threshold against NOAA metadata.

    Returns the metadata-implied value (ft MLLW) per threshold name. Raises
    ``ThresholdMismatchError`` if any differs by more than ``tol_ft``, or if the datum epoch
    changed.
    """
    station = _station(meta)
    if str(station["id"]) != cfg.station_id:
        raise ThresholdMismatchError(f"metadata is for station {station['id']}")
    epoch = station["datums"].get("epoch")
    if epoch != cfg.datum_epoch:
        raise ThresholdMismatchError(f"datum epoch changed: config {cfg.datum_epoch}, NOAA {epoch}")
    mllw = mllw_above_stnd(meta)
    levels = station["floodlevels"]
    implied: dict[str, float] = {}
    problems: list[str] = []
    for t in cfg.thresholds:
        raw = levels.get(t.metadata_key)
        if raw is None:
            problems.append(f"{t.name}: {t.metadata_key} missing from metadata")
            continue
        value = round(stnd_to_mllw(float(raw), mllw), 3)
        implied[t.name] = value
        if abs(value - t.ft_mllw) > tol_ft:
            problems.append(f"{t.name}: config {t.ft_mllw} ft vs NOAA {value} ft MLLW")
    if problems:
        raise ThresholdMismatchError("; ".join(problems))
    return implied


def load_metadata(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


@dataclass(frozen=True)
class EventsConfig:
    """Event cutoffs and analysis settings from config/events.toml (analysis plan section 3)."""

    flood_ft: float
    moderate_ft: float
    major_ft: float
    dose_bins_ft: tuple[float, ...]
    placebo_subflood_ft: tuple[float, float]
    heavy_rain_in: float
    gust_kt: float
    sustained_kt: float
    ifr_ceiling_ft: float
    ifr_visibility_mi: float
    lifr_ceiling_ft: float
    lifr_visibility_mi: float
    thunder_token: str
    tropical_exclusion_h: int
    holiday_pad_days: int
    airport: str
    local_tz: str
    flights_start: date
    no_effect_band_pp: float
    ci_level: float
    bootstrap_replicates: int
    bootstrap_seed: int

    def dbt_vars(self) -> dict[str, object]:
        return {
            "heavy_rain_in": self.heavy_rain_in,
            "gust_kt": self.gust_kt,
            "sustained_kt": self.sustained_kt,
            "ifr_ceiling_ft": self.ifr_ceiling_ft,
            "ifr_visibility_mi": self.ifr_visibility_mi,
            "lifr_ceiling_ft": self.lifr_ceiling_ft,
            "lifr_visibility_mi": self.lifr_visibility_mi,
            "thunder_token": self.thunder_token,
            "holiday_pad_days": self.holiday_pad_days,
            "airport": self.airport,
        }


def load_events_config(path: Path) -> EventsConfig:
    with path.open("rb") as fh:
        raw = tomllib.load(fh)
    tide, wx, fl = raw["tide"], raw["weather"], raw["flights"]
    lo, hi = raw["tide"]["placebo_subflood_ft_mllw"]
    if not (tide["flood_ft_mllw"] < tide["moderate_ft_mllw"] < tide["major_ft_mllw"]):
        raise ValueError(f"{path}: tide thresholds must increase")
    if raw["bootstrap"]["block"] != "iso_week":
        raise ValueError(f"{path}: only iso_week bootstrap blocks are implemented")
    return EventsConfig(
        flood_ft=float(tide["flood_ft_mllw"]),
        moderate_ft=float(tide["moderate_ft_mllw"]),
        major_ft=float(tide["major_ft_mllw"]),
        dose_bins_ft=tuple(float(x) for x in tide["dose_bins_ft_mllw"]),
        placebo_subflood_ft=(float(lo), float(hi)),
        heavy_rain_in=float(wx["heavy_rain_in_per_hr"]),
        gust_kt=float(wx["gust_kt"]),
        sustained_kt=float(wx["sustained_kt"]),
        ifr_ceiling_ft=float(wx["ifr_ceiling_ft"]),
        ifr_visibility_mi=float(wx["ifr_visibility_mi"]),
        lifr_ceiling_ft=float(wx["lifr_ceiling_ft"]),
        lifr_visibility_mi=float(wx["lifr_visibility_mi"]),
        thunder_token=str(wx["thunder_token"]),
        tropical_exclusion_h=int(raw["tropical"]["exclusion_window_hours"]),
        holiday_pad_days=int(raw["holidays"]["pad_days"]),
        airport=str(fl["airport"]),
        local_tz=str(fl["local_tz"]),
        flights_start=date.fromisoformat(fl["start"]),
        no_effect_band_pp=float(fl["no_effect_band_pp"]),
        ci_level=float(fl["ci_level"]),
        bootstrap_replicates=int(raw["bootstrap"]["replicates"]),
        bootstrap_seed=int(raw["bootstrap"]["seed"]),
    )
