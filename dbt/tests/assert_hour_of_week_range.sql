{{ config(tags=['flights']) }}
select hour_utc from {{ ref('mart_flight_panel') }}
where local_hour_of_week not between 0 and 167
