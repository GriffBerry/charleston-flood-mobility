-- The hourly staging table is a complete grid: consecutive rows are exactly one hour apart
-- (missing readings are NULL rows, not absent rows). Catches DST or window-join bugs.
select ts_utc
from (
    select ts_utc, lead(ts_utc) over (order by ts_utc) as nxt
    from {{ ref('stg_coops_hourly') }}
)
where nxt is not null and nxt - ts_utc <> interval 1 hour
