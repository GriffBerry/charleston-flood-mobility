-- H2: our yearly tide-event counts vs the NWS Charleston database, by local year.
with nws as (
    select year, count(*) as nws_events
    from {{ ref('stg_nws_events') }}
    where tide_ft >= {{ var('thr_minor') }}
    group by 1
),
hilo as (
    select year(ts_local) as year, count(*) as hilo_events
    from {{ ref('stg_coops_hilo') }}
    where is_high and water_level_ft >= {{ var('thr_minor') }}
    group by 1
),
hilo_years as (
    select distinct year(ts_local) as year from {{ ref('stg_coops_hilo') }}
),
peaks as (
    select year(ts_local) as year, count(*) as hourly_peak_events
    from {{ ref('int_hourly_peaks') }}
    where water_level_ft >= {{ var('thr_minor') }}
    group by 1
),
sixmin as (
    select year(ts_local) as year, count(*) filter (where sixmin_peak_ft >= {{ var('thr_minor') }}) as sixmin_peak_events
    from {{ ref('int_hilo_6min_peak') }}
    group by 1
),
years as (
    select distinct year(ts_local) as year from {{ ref('int_hourly_peaks') }}
)
select
    y.year,
    coalesce(n.nws_events, 0) as nws_events,
    case when hy.year is not null then coalesce(h.hilo_events, 0) end as hilo_events,
    coalesce(p.hourly_peak_events, 0) as hourly_peak_events,
    case when hy.year is not null then coalesce(h.hilo_events, 0)
         else coalesce(p.hourly_peak_events, 0) end as our_events,
    case when hy.year is not null then 'co-ops high/low' else 'hourly peaks' end as our_method,
    -- Diagnostic only (not the registered comparison): high tides whose raw 6-minute peak
    -- reaches the threshold. NULL before full 6-minute coverage.
    case when y.year >= 1996 then sx.sixmin_peak_events end as sixmin_peak_events,
    case
        when y.year < 1980 then 'NWS: hourly heights'
        when y.year < 1996 then 'NWS: high/low'
        else 'NWS: 6-minute'
    end as nws_era
from years y
left join nws n using (year)
left join hilo h using (year)
left join hilo_years hy using (year)
left join peaks p using (year)
left join sixmin sx using (year)
where y.year >= {{ var('exposure_first_year') }}
order by y.year
