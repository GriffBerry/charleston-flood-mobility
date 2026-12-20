-- Flood hours per UTC year at the three NWS thresholds (H1), with completeness and the
-- 6-minute comparison used to bound the hourly method's bias (1996+).
with hourly as (
    select
        year_utc as year,
        count(*) as hours_in_record,
        count(water_level_ft) as hours_observed,
        count(*) filter (where water_level_ft >= {{ var('thr_minor') }}) as hours_minor,
        count(*) filter (where water_level_ft >= {{ var('thr_moderate') }}) as hours_moderate,
        count(*) filter (where water_level_ft >= {{ var('thr_major') }}) as hours_major,
        max(water_level_ft) as annual_max_ft,
        max(ts_utc) as last_observed_utc
    from {{ ref('stg_coops_hourly') }}
    group by 1
),
sixmin as (
    select
        year(hour_utc) as year,
        count(*) filter (where n_obs >= 8) as sixmin_hours_observed,
        count(*) filter (where n_obs >= 8 and max_ft >= {{ var('thr_minor') }}) as sixmin_hours_minor,
        count(*) filter (where n_obs >= 8 and max_ft >= {{ var('thr_moderate') }}) as sixmin_hours_moderate,
        count(*) filter (where n_obs >= 8 and max_ft >= {{ var('thr_major') }}) as sixmin_hours_major,
        sum(minutes_minor) / 60.0 as sixmin_time_above_minor_h
    from {{ ref('int_tide_hour_6min') }}
    group by 1
)
select
    h.year,
    -- Hours in the calendar year; for the running (last) year, hours up to the last reading.
    case
        when h.year < max(h.year) over ()
            then datediff('hour', make_timestamp(h.year, 1, 1, 0, 0, 0), make_timestamp(h.year + 1, 1, 1, 0, 0, 0))
        else datediff('hour', make_timestamp(h.year, 1, 1, 0, 0, 0), h.last_observed_utc) + 1
    end as hours_possible,
    h.hours_observed,
    h.hours_minor,
    h.hours_moderate,
    h.hours_major,
    h.annual_max_ft,
    h.last_observed_utc,
    s.sixmin_hours_observed,
    s.sixmin_hours_minor,
    s.sixmin_hours_moderate,
    s.sixmin_hours_major,
    s.sixmin_time_above_minor_h
from hourly h
left join sixmin s using (year)
order by h.year
