{{ config(tags=['flights']) }}
select
    flight_date,
    airline,
    flight_number,
    origin,
    dest,
    is_departure,
    is_arrival,
    sched_dep_utc,
    sched_arr_utc,
    cancelled = 1 as cancelled,
    diverted = 1 as diverted,
    depdel15,
    arrdel15,
    depdelayminutes,
    arrdelayminutes,
    cancellation_code,
    carrierdelay,
    weatherdelay,
    nasdelay,
    securitydelay,
    lateaircraftdelay
from {{ source('raw', 'bts_flights') }}
where flight_date >= cast('{{ var("flights_start") }}' as date)
