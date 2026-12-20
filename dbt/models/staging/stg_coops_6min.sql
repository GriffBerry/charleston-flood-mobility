select
    ts_utc,
    water_level_ft,
    quality,
    date_trunc('hour', ts_utc) as hour_utc
from {{ source('raw', 'coops_6min') }}
