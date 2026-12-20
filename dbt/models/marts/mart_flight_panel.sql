{{ config(tags=['flights']) }}
-- One row per UTC hour from the flight start to the last scheduled CHS flight: outcomes,
-- weather and tide flags, placebo series and fixed-effect keys. The Python models read this.
with bounds as (
    select
        cast('{{ var("flights_start") }}' as timestamp) as first_hour,
        date_trunc('hour', greatest(max(sched_dep_utc), max(sched_arr_utc))) as last_hour
    from {{ ref('stg_bts_flights') }}
),
spine as (
    select unnest(generate_series(first_hour, last_hour, interval 1 hour)) as hour_utc
    from bounds
),
tide as (
    select ts_utc, water_level_ft from {{ ref('stg_coops_hourly') }}
),
trop as (
    select distinct hour_utc, true as tropical from {{ source('derived', 'tropical_hours') }}
),
hol as (
    select distinct cast(holiday_date as date) + cast(d as integer) as local_date
    from {{ ref('us_federal_holidays') }},
         range(-{{ var('holiday_pad_days') }}, {{ var('holiday_pad_days') }} + 1) as r(d)
),
base as (
    select
        s.hour_utc,
        timezone('America/New_York', timezone('UTC', s.hour_utc)) as hour_local,
        f.dep_scheduled,
        f.dep_disrupted,
        f.dep_cancelled,
        f.dep_mean_delay_min,
        f.arr_scheduled,
        f.arr_disrupted,
        w.n_obs as wx_obs,
        w.heavy_rain,
        w.high_wind,
        w.ifr,
        w.lifr,
        w.thunder,
        w.heavy_rain_metar,
        coalesce(tr.tropical, false) as tropical,
        t0.water_level_ft as tide_ft,
        x.max_ft as tide_6min_max_ft,
        x.n_obs as tide_6min_obs,
        tm.water_level_ft as tide_ft_minus_364d,
        tp.water_level_ft as tide_ft_plus_364d,
        tl.water_level_ft as tide_ft_lead_48h
    from spine s
    left join {{ ref('int_flights_hourly') }} f on f.hour_utc = s.hour_utc
    left join {{ ref('int_weather_hourly') }} w on w.hour_utc = s.hour_utc
    left join trop tr on tr.hour_utc = s.hour_utc
    left join tide t0 on t0.ts_utc = s.hour_utc
    left join {{ ref('int_tide_hour_6min') }} x on x.hour_utc = s.hour_utc
    left join tide tm on tm.ts_utc = s.hour_utc - interval 364 day
    left join tide tp on tp.ts_utc = s.hour_utc + interval 364 day
    left join tide tl on tl.ts_utc = s.hour_utc + interval 48 hour
)
select
    b.*,
    -- Fixed-effect and clustering keys, all on the local clock.
    isodow(hour_local) * 24 + hour(hour_local) - 24 as local_hour_of_week,
    strftime(hour_local, '%Y-%m') as year_month,
    cast(isoyear(hour_local) as varchar) || '-W' || lpad(cast(week(hour_local) as varchar), 2, '0')
        as iso_week,
    exists (select 1 from hol where hol.local_date = cast(b.hour_local as date)) as holiday,
    max(b.tropical) over (
        order by b.hour_utc range between interval 24 hour preceding and interval 24 hour following
    ) as tropical_window
from base b
order by b.hour_utc
