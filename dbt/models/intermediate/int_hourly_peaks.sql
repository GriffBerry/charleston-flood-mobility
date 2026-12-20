-- Local maxima of the hourly series: an hour higher than each of the previous 6 hours and at
-- least as high as each of the next 6 (one tidal cycle is ~12.42 h). Used as the "tide event"
-- proxy for years without CO-OPS high/low data (analysis plan section 10).
with w as (
    select
        ts_utc,
        water_level_ft,
        max(water_level_ft) over (
            order by ts_utc rows between 6 preceding and 1 preceding
        ) as prev_max,
        max(water_level_ft) over (
            order by ts_utc rows between 1 following and 6 following
        ) as next_max
    from {{ ref('stg_coops_hourly') }}
    where water_level_ft is not null
)
select
    ts_utc,
    timezone('America/New_York', timezone('UTC', ts_utc)) as ts_local,
    water_level_ft
from w
where water_level_ft > coalesce(prev_max, -99) and water_level_ft >= coalesce(next_max, -99)
