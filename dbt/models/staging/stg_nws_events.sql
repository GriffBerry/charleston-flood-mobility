select
    year,
    month,
    day,
    time_local,
    tide_ft
from {{ source('raw', 'nws_events') }}
