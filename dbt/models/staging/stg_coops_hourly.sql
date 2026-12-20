-- Complete UTC hourly grid from the first exposure year to the last reading. CO-OPS omits
-- some missing hours entirely (e.g. 1990-11-23 to 1990-12-31) instead of returning blanks, so
-- readings are joined onto a calendar spine: a missing hour is a NULL row, never an absent one.
with bounds as (
    select
        make_timestamp({{ var('exposure_first_year') }}, 1, 1, 0, 0, 0) as first_hour,
        max(ts_utc) as last_hour
    from {{ source('raw', 'coops_hourly') }}
),
spine as (
    select unnest(generate_series(first_hour, last_hour, interval 1 hour)) as ts_utc from bounds
)
select
    s.ts_utc,
    r.water_level_ft,
    year(s.ts_utc) as year_utc
from spine s
left join {{ source('raw', 'coops_hourly') }} r on r.ts_utc = s.ts_utc
