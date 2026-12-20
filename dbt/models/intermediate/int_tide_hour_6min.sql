-- One row per UTC clock hour with 6-minute data: the hour's maximum and the minutes spent at
-- or above each threshold. Feeds the resolution-bias range (analysis plan sections 8.3, 9).
select
    hour_utc,
    count(water_level_ft) as n_obs,
    max(water_level_ft) as max_ft,
    6 * count(*) filter (where water_level_ft >= {{ var('thr_minor') }}) as minutes_minor,
    6 * count(*) filter (where water_level_ft >= {{ var('thr_moderate') }}) as minutes_moderate,
    6 * count(*) filter (where water_level_ft >= {{ var('thr_major') }}) as minutes_major
from {{ ref('stg_coops_6min') }}
group by hour_utc
