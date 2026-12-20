"""Parse the newest snapshot per window, validate it, and load it into DuckDB `raw.*` tables.

Validation is strict on purpose: a schema break stops the build with a message naming the
source and window, instead of quietly producing a shorter series.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Callable
from datetime import date
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from flood_mobility import schemas
from flood_mobility.ingest import coops
from flood_mobility.snapshots import ManifestRow, latest, read_manifest, verify

LOCAL_TZ = "America/New_York"


class LoadError(RuntimeError):
    pass


# ---------------------------------------------------------------------------- parsers


def parse_coops(content: bytes, source: str) -> pd.DataFrame:
    product = coops.PRODUCTS[source]
    rows = coops.parse(content, product)
    df = pd.DataFrame(rows, columns=list(product.header))
    out = pd.DataFrame(
        {
            "ts_utc": pd.to_datetime(df["Date Time"], format="%Y-%m-%d %H:%M"),
            "water_level_ft": pd.to_numeric(df["Water Level"].replace("", None)),
        }
    )
    if source == "coops_hilo":
        out["tide_type"] = df["TY"].str.strip()
    if source == "coops_6min":
        out["quality"] = df["Quality"].str.strip()
    return out


_MONTHS = {
    name: i
    for i, name in enumerate(
        (
            "January",
            "February",
            "March",
            "April",
            "May",
            "June",
            "July",
            "August",
            "September",
            "October",
            "November",
            "December",
        ),
        start=1,
    )
}


def parse_nws_events(content: bytes) -> pd.DataFrame:
    """The NWS CSV spells months out ("September") and ends with blank rows."""
    df = pd.read_csv(io.BytesIO(content), dtype=str, encoding="utf-8-sig")
    df.columns = [c.strip() for c in df.columns]
    df = df.dropna(how="all")
    df = df[df["Year"].notna() & (df["Year"].str.strip() != "")]
    return pd.DataFrame(
        {
            "year": df["Year"].astype(int),
            "month": df["Month"].str.strip().map(_MONTHS),
            "day": df["Day"].astype(int),
            "time_local": df["Time (LST/LDT)"].str.strip(),
            "tide_ft": pd.to_numeric(df["Tide"]),
        }
    ).reset_index(drop=True)


IEM_KEEP = (
    "valid",
    "lon",
    "lat",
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
)
_IEM_NUMERIC = ("lon", "lat", "sknt", "gust", "p01i", "vsby", "skyl1", "skyl2", "skyl3", "skyl4")


def parse_iem(content: bytes) -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False)
    missing = [c for c in IEM_KEEP if c not in df.columns]
    if missing:
        raise LoadError(f"IEM: missing columns {missing}")
    df = df[list(IEM_KEEP)].copy()
    df = df.replace({"M": None})
    df.loc[df["p01i"] == "T", "p01i"] = "0"  # trace (< 0.01 in) counts as zero rain
    out = pd.DataFrame({"valid_utc": pd.to_datetime(df["valid"], format="%Y-%m-%d %H:%M")})
    for c in _IEM_NUMERIC:
        out[c] = pd.to_numeric(df[c])
    for c in ("skyc1", "skyc2", "skyc3", "skyc4", "wxcodes", "metar"):
        out[c] = df[c].astype("string")
    return out


def parse_hurdat2(content: bytes) -> pd.DataFrame:
    """One row per best-track fix. 34-kt radii are nautical miles by quadrant; -999 = missing."""
    records: list[dict[str, object]] = []
    storm_id = name = ""
    for raw in content.decode("utf-8").splitlines():
        parts = [p.strip() for p in raw.split(",")]
        if not parts or not parts[0]:
            continue
        if parts[0].startswith("AL"):
            storm_id, name = parts[0], parts[1]
            continue
        if len(parts) < 12:
            raise LoadError(f"HURDAT2: short data line for {storm_id}: {raw!r}")
        lat = float(parts[4][:-1]) * (1 if parts[4].endswith("N") else -1)
        lon = float(parts[5][:-1]) * (1 if parts[5].endswith("E") else -1)
        radii = [int(p) for p in parts[8:12]]
        records.append(
            {
                "storm_id": storm_id,
                "storm_name": name,
                "ts_utc": pd.Timestamp(f"{parts[0]} {parts[1][:2]}:{parts[1][2:]}"),
                "record_id": parts[2],
                "status": parts[3],
                "lat": lat,
                "lon": lon,
                "vmax_kt": int(parts[6]),
                **{
                    f"r34_{q}": (None if r == -999 else r)
                    for q, r in zip(("ne", "se", "sw", "nw"), radii, strict=True)
                },
            }
        )
    df = pd.DataFrame.from_records(records)
    for q in ("ne", "se", "sw", "nw"):
        df[f"r34_{q}"] = df[f"r34_{q}"].astype("Float64")
    return df


def _local_hhmm_to_utc(day: pd.Series, hhmm: pd.Series) -> pd.Series:
    """Local scheduled time (hhmm, 2400 = next midnight) on a local date -> naive UTC.

    Repeated fall-back hour: first occurrence (EDT). Non-existent spring-forward times shift
    forward. Both rules are in docs/analysis-plan.md section 4.
    """
    t = hhmm.astype(int)
    local = (
        pd.to_datetime(day)
        + pd.to_timedelta(t // 100, unit="h")
        + pd.to_timedelta(t % 100, unit="m")
    )
    aware = local.dt.tz_localize(
        LOCAL_TZ, ambiguous=np.ones(len(local), dtype=bool), nonexistent="shift_forward"
    )
    return aware.dt.tz_convert("UTC").dt.tz_localize(None)


def parse_bts(content: bytes, airport: str = "CHS") -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False)
    num = (
        "DepDelay",
        "DepDelayMinutes",
        "DepDel15",
        "ArrDelay",
        "ArrDelayMinutes",
        "ArrDel15",
        "Cancelled",
        "Diverted",
        "CarrierDelay",
        "WeatherDelay",
        "NASDelay",
        "SecurityDelay",
        "LateAircraftDelay",
        "TaxiOut",
        "TaxiIn",
    )
    out = pd.DataFrame(
        {
            "flight_date": pd.to_datetime(df["FlightDate"], format="%Y-%m-%d"),
            "airline": df["Reporting_Airline"],
            "flight_number": df["Flight_Number_Reporting_Airline"],
            "origin": df["Origin"],
            "dest": df["Dest"],
            "crs_dep_hhmm": pd.to_numeric(df["CRSDepTime"]).astype("Int64"),
            "crs_arr_hhmm": pd.to_numeric(df["CRSArrTime"]).astype("Int64"),
            "cancellation_code": df["CancellationCode"].replace("", None),
        }
    )
    for c in num:
        out[c.lower()] = pd.to_numeric(df[c].replace("", None))
    dep = out["origin"] == airport
    arr = out["dest"] == airport
    out["is_departure"] = dep
    out["is_arrival"] = arr
    out["sched_dep_utc"] = pd.NaT
    out["sched_arr_utc"] = pd.NaT
    if dep.any():
        out.loc[dep, "sched_dep_utc"] = _local_hhmm_to_utc(
            out.loc[dep, "flight_date"], out.loc[dep, "crs_dep_hhmm"]
        )
    if arr.any():
        # FlightDate is the scheduled departure date at the origin. An arrival time earlier
        # than the departure time means the flight lands the next local day (approximate:
        # the two times are in different zones for non-Eastern origins).
        next_day = (out["crs_arr_hhmm"] < out["crs_dep_hhmm"]).fillna(False)
        arr_day = out["flight_date"] + pd.to_timedelta(next_day.astype(int), unit="D")
        out.loc[arr, "sched_arr_utc"] = _local_hhmm_to_utc(
            arr_day[arr], out.loc[arr, "crs_arr_hhmm"]
        )
    out["sched_dep_utc"] = pd.to_datetime(out["sched_dep_utc"])
    out["sched_arr_utc"] = pd.to_datetime(out["sched_arr_utc"])
    return out


# ---------------------------------------------------------------------------- loading

Parser = Callable[[bytes], pd.DataFrame]

TABLES: dict[str, tuple[str, Parser]] = {
    "coops_hourly": ("coops_hourly", lambda b: parse_coops(b, "coops_hourly")),
    "coops_hilo": ("coops_hilo", lambda b: parse_coops(b, "coops_hilo")),
    "coops_6min": ("coops_6min", lambda b: parse_coops(b, "coops_6min")),
    "nws_events": ("nws_events", parse_nws_events),
    "iem_asos": ("iem_asos", parse_iem),
    "hurdat2": ("hurdat2_fixes", parse_hurdat2),
    "bts_chs": ("bts_flights", parse_bts),
}


def _frames(data_dir: Path, rows: list[ManifestRow], parser: Parser) -> pd.DataFrame:
    frames = []
    for row in sorted(rows, key=lambda r: r.window):
        if row.rows == 0:
            continue
        df = parser(verify(data_dir, row).read_bytes())
        df["snapshot_window"] = row.window
        frames.append(df)
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def newest_rows(data_dir: Path, source: str) -> list[ManifestRow]:
    rows = list(latest(read_manifest(data_dir / "manifest.csv"), source).values())
    if source == "hurdat2" and rows:
        # Each HURDAT2 release is a full reanalysis: use only the newest file.
        rows = [max(rows, key=lambda r: (r.fetched_at, r.window))]
    return rows


def load_all(
    data_dir: Path,
    db_path: Path,
    sources: tuple[str, ...] = tuple(TABLES),
    required: tuple[str, ...] = (),
) -> dict[str, int]:
    """(Re)create raw.<table> for each source with snapshots. Returns row counts."""
    counts: dict[str, int] = {}
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    try:
        con.execute("CREATE SCHEMA IF NOT EXISTS raw")
        for source in sources:
            table, parser = TABLES[source]
            rows = newest_rows(data_dir, source)
            if not rows:
                if source in required:
                    raise LoadError(f"no snapshots for required source {source}")
                continue
            df = _frames(data_dir, rows, parser)
            if df.empty:
                raise LoadError(f"{source}: snapshots hold no rows")
            df = schemas.validate(source, df)
            con.register("df_view", df)
            con.execute(f"CREATE OR REPLACE TABLE raw.{table} AS SELECT * FROM df_view")
            con.unregister("df_view")
            counts[table] = len(df)
    finally:
        con.close()
    return counts


def write_csv(df: pd.DataFrame, path: Path) -> None:
    """Small helper for committed result tables: stable float formatting, LF endings."""
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    df.to_csv(buf, index=False, lineterminator="\n", float_format="%.6g", quoting=csv.QUOTE_MINIMAL)
    path.write_text(buf.getvalue())


def today_utc() -> date:
    return pd.Timestamp.now("UTC").date()
