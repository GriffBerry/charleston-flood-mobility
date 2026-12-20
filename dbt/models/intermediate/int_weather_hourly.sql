{{ config(tags=['flights']) }}
-- Weather flags per UTC hour: a flag is on if ANY observation in the hour meets the cutoff
-- (analysis plan section 3). Cutoffs come from config/events.toml via dbt vars.
select
    hour_utc,
    count(*) as n_obs,
    coalesce(max(p01i) > {{ var('heavy_rain_in') }}, false) as heavy_rain,
    coalesce(max(gust) >= {{ var('gust_kt') }}, false)
        or coalesce(max(sknt) >= {{ var('sustained_kt') }}, false) as high_wind,
    coalesce(min(ceiling_ft) < {{ var('ifr_ceiling_ft') }}, false)
        or coalesce(min(vsby) < {{ var('ifr_visibility_mi') }}, false) as ifr,
    coalesce(min(ceiling_ft) < {{ var('lifr_ceiling_ft') }}, false)
        or coalesce(min(vsby) < {{ var('lifr_visibility_mi') }}, false) as lifr,
    bool_or(contains(wxcodes, '{{ var("thunder_token") }}')) as thunder,
    -- Robustness 4: heavy rain from METAR intensity tokens instead of the gauge.
    bool_or(list_has_any(string_split(wxcodes, ' '), ['+RA', '+SHRA', '+TSRA'])) as heavy_rain_metar,
    max(p01i) as max_p01i,
    max(gust) as max_gust_kt,
    min(vsby) as min_vsby_mi,
    min(ceiling_ft) as min_ceiling_ft
from {{ ref('stg_iem_asos') }}
group by hour_utc
