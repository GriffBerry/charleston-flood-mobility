-- Diagnostic for H2: CO-OPS high/low values come from a curve fitted to the 6-minute data,
-- while NWS counts tides from the 6-minute readings themselves (1996+). For each CO-OPS high
-- tide, take the highest raw 6-minute reading within 60 minutes of it.
select
    h.ts_utc,
    h.ts_local,
    h.water_level_ft as hilo_ft,
    max(s.water_level_ft) as sixmin_peak_ft
from {{ ref('stg_coops_hilo') }} h
join {{ ref('stg_coops_6min') }} s
  on s.ts_utc between h.ts_utc - interval 60 minute and h.ts_utc + interval 60 minute
where h.is_high
group by 1, 2, 3
