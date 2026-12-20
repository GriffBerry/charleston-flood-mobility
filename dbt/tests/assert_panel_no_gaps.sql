{{ config(tags=['flights']) }}
-- The flight panel is a gap-free UTC hourly spine (no DST holes or duplicates).
select hour_utc
from (
    select hour_utc, lead(hour_utc) over (order by hour_utc) as nxt
    from {{ ref('mart_flight_panel') }}
)
where nxt is not null and nxt - hour_utc <> interval 1 hour
