"""pandera schemas for every raw table. A failure names the source and stops the build."""

from __future__ import annotations

import pandas as pd
import pandera.pandas as pa
from pandera.errors import SchemaError, SchemaErrors


class ValidationError(RuntimeError):
    pass


_WL = pa.Check.in_range(-10.0, 20.0)  # ft MLLW; the record high at Charleston is ~12.5 ft

SCHEMAS: dict[str, pa.DataFrameSchema] = {
    "coops_hourly": pa.DataFrameSchema(
        {
            "ts_utc": pa.Column("datetime64[ns]", unique=True),
            "water_level_ft": pa.Column(float, _WL, nullable=True),
            "snapshot_window": pa.Column(str),
        },
        checks=pa.Check(lambda df: (df["ts_utc"].dt.minute == 0).all(), error="hourly on :00"),
    ),
    "coops_6min": pa.DataFrameSchema(
        {
            "ts_utc": pa.Column("datetime64[ns]", unique=True),
            "water_level_ft": pa.Column(float, _WL, nullable=True),
            "quality": pa.Column(str, pa.Check.isin(["v", "p"]), nullable=True),
            "snapshot_window": pa.Column(str),
        },
        checks=pa.Check(lambda df: (df["ts_utc"].dt.minute % 6 == 0).all(), error="6-min grid"),
    ),
    "coops_hilo": pa.DataFrameSchema(
        {
            "ts_utc": pa.Column("datetime64[ns]", unique=True),
            "water_level_ft": pa.Column(float, _WL),
            "tide_type": pa.Column(str, pa.Check.isin(["H", "HH", "L", "LL"])),
            "snapshot_window": pa.Column(str),
        }
    ),
    "nws_events": pa.DataFrameSchema(
        {
            "year": pa.Column(int, pa.Check.in_range(1900, 2100)),
            "month": pa.Column(int, pa.Check.in_range(1, 12)),
            "day": pa.Column(int, pa.Check.in_range(1, 31)),
            "time_local": pa.Column("string", nullable=True, coerce=True),
            "tide_ft": pa.Column(float, pa.Check.in_range(5.0, 20.0)),
            "snapshot_window": pa.Column(str),
        }
    ),
    "iem_asos": pa.DataFrameSchema(
        {
            "valid_utc": pa.Column("datetime64[ns]"),
            "lon": pa.Column(float, pa.Check.in_range(-80.2, -79.9)),
            "lat": pa.Column(float, pa.Check.in_range(32.8, 33.0)),
            "sknt": pa.Column(float, pa.Check.in_range(0, 150), nullable=True),
            "gust": pa.Column(float, pa.Check.in_range(0, 200), nullable=True),
            "p01i": pa.Column(float, pa.Check.in_range(0, 10), nullable=True),
            "vsby": pa.Column(float, pa.Check.in_range(0, 100), nullable=True),
            "skyl1": pa.Column(float, pa.Check.ge(0), nullable=True),
            "skyl2": pa.Column(float, pa.Check.ge(0), nullable=True),
            "skyl3": pa.Column(float, pa.Check.ge(0), nullable=True),
            "skyl4": pa.Column(float, pa.Check.ge(0), nullable=True),
            "snapshot_window": pa.Column(str),
        }
    ),
    "hurdat2": pa.DataFrameSchema(
        {
            "storm_id": pa.Column(str, pa.Check.str_matches(r"^AL\d{6}$")),
            "ts_utc": pa.Column("datetime64[ns]"),
            "lat": pa.Column(float, pa.Check.in_range(-90, 90)),  # remnants reach 83N
            "lon": pa.Column(float, pa.Check.in_range(-180, 180)),  # and 63E
            "vmax_kt": pa.Column(int),
            "r34_ne": pa.Column("Float64", pa.Check.ge(0), nullable=True),
            "r34_se": pa.Column("Float64", pa.Check.ge(0), nullable=True),
            "r34_sw": pa.Column("Float64", pa.Check.ge(0), nullable=True),
            "r34_nw": pa.Column("Float64", pa.Check.ge(0), nullable=True),
        },
        unique=["storm_id", "ts_utc", "record_id"],
    ),
    "bts_chs": pa.DataFrameSchema(
        {
            "flight_date": pa.Column("datetime64[ns]"),
            "origin": pa.Column(str),
            "dest": pa.Column(str),
            "cancelled": pa.Column(float, pa.Check.isin([0.0, 1.0])),
            "diverted": pa.Column(float, pa.Check.isin([0.0, 1.0])),
            "depdel15": pa.Column(float, pa.Check.isin([0.0, 1.0]), nullable=True),
            "arrdel15": pa.Column(float, pa.Check.isin([0.0, 1.0]), nullable=True),
            "depdelayminutes": pa.Column(float, pa.Check.ge(0), nullable=True),
            "sched_dep_utc": pa.Column("datetime64[ns]", nullable=True),
            "sched_arr_utc": pa.Column("datetime64[ns]", nullable=True),
        },
        checks=[
            pa.Check(
                lambda df: (df["is_departure"] | df["is_arrival"]).all(),
                error="every row touches the airport",
            ),
            pa.Check(
                lambda df: df.loc[df["is_departure"], "sched_dep_utc"].notna().all(),
                error="every departure has a scheduled UTC time",
            ),
        ],
    ),
}


def validate(source: str, df: pd.DataFrame) -> pd.DataFrame:
    schema = SCHEMAS[source]
    try:
        out: pd.DataFrame = schema.validate(df, lazy=True)
    except (SchemaError, SchemaErrors) as exc:
        raise ValidationError(f"{source}: schema validation failed\n{exc}") from exc
    return out
