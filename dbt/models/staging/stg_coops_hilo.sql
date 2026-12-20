-- NWS counts events by local (LST/LDT) date, so local time is derived here for the comparison.
select
    ts_utc,
    timezone('America/New_York', timezone('UTC', ts_utc)) as ts_local,
    water_level_ft,
    tide_type,
    tide_type in ('H', 'HH') as is_high
from {{ source('raw', 'coops_hilo') }}
