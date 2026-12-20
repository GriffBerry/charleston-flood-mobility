"""Derived tables computed in Python: KCHS inside a storm's 34-kt wind field.

HURDAT2 gives each fix's 34-kt wind radius by quadrant (NE, SE, SW, NW) in nautical miles.
Fixes and radii are linearly interpolated to each UTC hour; KCHS is "inside" when its distance
from the storm centre is within the radius of the quadrant it lies in (analysis plan section 3).
"""

from __future__ import annotations

import math
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from flood_mobility.config import load_events_config

EARTH_RADIUS_NM = 3440.065
RADII_START = pd.Timestamp("2004-01-01")
QUADRANTS = ("ne", "se", "sw", "nw")


def distance_bearing(
    lat1: np.ndarray, lon1: np.ndarray, lat2: float, lon2: float
) -> tuple[np.ndarray, np.ndarray]:
    """Great-circle distance (nm) and initial bearing (deg from north) from points 1 to point 2."""
    p1, p2 = np.radians(lat1), math.radians(lat2)
    dl = np.radians(lon2 - lon1)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * math.cos(p2) * np.sin(dl / 2) ** 2
    dist = 2 * EARTH_RADIUS_NM * np.arcsin(np.sqrt(np.clip(a, 0, 1)))
    y = np.sin(dl) * math.cos(p2)
    x = np.cos(p1) * math.sin(p2) - np.sin(p1) * math.cos(p2) * np.cos(dl)
    bearing = (np.degrees(np.arctan2(y, x)) + 360.0) % 360.0
    return dist, bearing


def quadrant_radius(bearing: np.ndarray, radii: np.ndarray) -> np.ndarray:
    """Pick the radius for the quadrant each bearing falls in. radii: (n, 4) NE, SE, SW, NW."""
    idx = np.minimum((bearing // 90).astype(int), 3)
    out: np.ndarray = radii[np.arange(len(idx)), idx]
    return out


def hourly_track(fixes: pd.DataFrame) -> pd.DataFrame:
    """Interpolate one storm's fixes to whole UTC hours. Hours between two fixes that both
    have all four 34-kt radii get interpolated radii; other hours get NaN radii."""
    f = fixes.sort_values("ts_utc").drop_duplicates("ts_utc")
    if len(f) < 2:
        return pd.DataFrame()
    t = f["ts_utc"].to_numpy(dtype="datetime64[s]").astype("int64")
    start = pd.Timestamp(f["ts_utc"].iloc[0]).ceil("h")
    end = pd.Timestamp(f["ts_utc"].iloc[-1]).floor("h")
    hours = pd.date_range(start, end, freq="h")
    if len(hours) == 0:
        return pd.DataFrame()
    th = hours.to_numpy(dtype="datetime64[s]").astype("int64")
    out = pd.DataFrame({"hour_utc": hours})
    out["lat"] = np.interp(th, t, f["lat"].to_numpy(float))
    out["lon"] = np.interp(th, t, f["lon"].to_numpy(float))
    radii = f[[f"r34_{q}" for q in QUADRANTS]].astype("float64").to_numpy()
    complete = ~np.isnan(radii).any(axis=1)
    # Index of the fix at or before each hour, and the one after it.
    left = np.clip(np.searchsorted(t, th, side="right") - 1, 0, len(t) - 1)
    right = np.clip(left + 1, 0, len(t) - 1)
    ok = complete[left] & complete[right]
    span = np.where(right > left, t[right] - t[left], 1)
    w = np.where(right > left, (th - t[left]) / span, 0.0)[:, None]
    r = radii[left] * (1 - w) + radii[right] * w
    r[~ok] = np.nan
    for i, q in enumerate(QUADRANTS):
        out[f"r34_{q}"] = r[:, i]
    return out


def tropical_hours(fixes: pd.DataFrame, lat: float, lon: float) -> pd.DataFrame:
    cols = ["hour_utc", "storm_id", "storm_name", "distance_nm", "radius_nm"]
    recent = fixes[fixes["ts_utc"] >= RADII_START - pd.Timedelta(days=1)]
    frames = []
    for (storm_id, name), g in recent.groupby(["storm_id", "storm_name"], sort=True):
        dist_fix, _ = distance_bearing(g["lat"].to_numpy(float), g["lon"].to_numpy(float), lat, lon)
        if dist_fix.min() > 900:  # no 34-kt field in HURDAT2 reaches this far
            continue
        tr = hourly_track(g)
        if tr.empty:
            continue
        dist, bearing = distance_bearing(tr["lat"].to_numpy(), tr["lon"].to_numpy(), lat, lon)
        radii = tr[[f"r34_{q}" for q in QUADRANTS]].to_numpy()
        rad = quadrant_radius(bearing, radii)
        inside = (rad > 0) & (dist <= rad)  # NaN radii compare False
        if inside.any():
            frames.append(
                pd.DataFrame(
                    {
                        "hour_utc": tr["hour_utc"][inside].to_numpy(),
                        "storm_id": storm_id,
                        "storm_name": name,
                        "distance_nm": dist[inside],
                        "radius_nm": rad[inside],
                    }
                )
            )
    if not frames:
        return pd.DataFrame(columns=cols)
    out = pd.concat(frames, ignore_index=True)
    return out[out["hour_utc"] >= RADII_START][cols].reset_index(drop=True)


def station_location(con: duckdb.DuckDBPyConnection) -> tuple[float, float]:
    """KCHS coordinates as reported in the IEM observations themselves."""
    row = con.execute("select median(lat), median(lon) from raw.iem_asos").fetchone()
    if row is None or row[0] is None:
        raise RuntimeError("no IEM observations to locate the station")
    return float(row[0]), float(row[1])


def build_derived(db_path: Path, events_path: Path) -> dict[str, int]:
    load_events_config(events_path)  # validates the file; radius choice is fixed to 34 kt
    con = duckdb.connect(str(db_path))
    try:
        lat, lon = station_location(con)
        fixes = con.execute("select * from raw.hurdat2_fixes").df()
        hours = tropical_hours(fixes, lat, lon)
        con.execute("create schema if not exists derived")
        con.register("hours_view", hours)
        con.execute("create or replace table derived.tropical_hours as select * from hours_view")
        con.unregister("hours_view")
    finally:
        con.close()
    return {"tropical_hours": len(hours)}
