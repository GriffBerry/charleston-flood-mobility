{{ config(tags=['flights']) }}
-- KCHS routine + special observations. Ceiling = lowest BKN, OVC or VV layer (analysis plan 3).
select
    valid_utc,
    date_trunc('hour', valid_utc) as hour_utc,
    sknt,
    gust,
    p01i,
    vsby,
    least(
        case when skyc1 in ('BKN', 'OVC', 'VV ', 'VV') then skyl1 end,
        case when skyc2 in ('BKN', 'OVC', 'VV ', 'VV') then skyl2 end,
        case when skyc3 in ('BKN', 'OVC', 'VV ', 'VV') then skyl3 end,
        case when skyc4 in ('BKN', 'OVC', 'VV ', 'VV') then skyl4 end
    ) as ceiling_ft,
    coalesce(wxcodes, '') as wxcodes
from {{ source('raw', 'iem_asos') }}
