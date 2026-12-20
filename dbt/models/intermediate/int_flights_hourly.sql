{{ config(tags=['flights']) }}
-- Outcomes per UTC hour of scheduled time (analysis plan section 4).
-- Disrupted = 15+ min late (DepDel15/ArrDel15), cancelled, or diverted.
with dep as (
    select
        date_trunc('hour', sched_dep_utc) as hour_utc,
        count(*) as dep_scheduled,
        count(*) filter (where coalesce(depdel15, 0) = 1 or cancelled or diverted) as dep_disrupted,
        count(*) filter (where cancelled) as dep_cancelled,
        avg(depdelayminutes) filter (where not cancelled) as dep_mean_delay_min
    from {{ ref('stg_bts_flights') }}
    where is_departure
    group by 1
),
arr as (
    select
        date_trunc('hour', sched_arr_utc) as hour_utc,
        count(*) as arr_scheduled,
        count(*) filter (where coalesce(arrdel15, 0) = 1 or cancelled or diverted) as arr_disrupted
    from {{ ref('stg_bts_flights') }}
    where is_arrival
    group by 1
)
select
    coalesce(dep.hour_utc, arr.hour_utc) as hour_utc,
    coalesce(dep_scheduled, 0) as dep_scheduled,
    coalesce(dep_disrupted, 0) as dep_disrupted,
    coalesce(dep_cancelled, 0) as dep_cancelled,
    dep_mean_delay_min,
    coalesce(arr_scheduled, 0) as arr_scheduled,
    coalesce(arr_disrupted, 0) as arr_disrupted
from dep
full outer join arr on dep.hour_utc = arr.hour_utc
