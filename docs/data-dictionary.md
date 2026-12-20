# Data dictionary

All timestamps are UTC unless a column says `_local` (America/New_York). Water levels are feet above MLLW (station 8665530).

## mart_exposure_yearly (one row per UTC year)
| Column | Meaning |
|---|---|
| year | UTC calendar year |
| hours_possible | hours in the year (to the last reading for the running year) |
| hours_observed | hours with an hourly reading |
| hours_minor / _moderate / _major | hourly readings ≥ 7.0 / 7.5 / 8.0 ft |
| annual_max_ft | highest hourly reading |
| sixmin_hours_observed | clock hours with ≥ 8 of 10 six-minute readings (1996+) |
| sixmin_hours_minor / _moderate / _major | of those, hours whose 6-minute maximum reaches the line |
| sixmin_time_above_minor_h | total time at or above 7.0 ft from 6-minute readings, hours |

## mart_nws_comparison (one row per local year)
| Column | Meaning |
|---|---|
| nws_events | rows in the NWS Charleston database with tide ≥ 7.0 ft |
| hilo_events | CO-OPS high tides (H, HH) ≥ 7.0 ft; null if no high/low data that year |
| hourly_peak_events | local maxima of the hourly series ≥ 7.0 ft |
| our_events / our_method | the registered comparison: high/low where available, else hourly peaks |
| sixmin_peak_events | diagnostic: high tides whose raw 6-minute peak (±60 min) ≥ 7.0 ft (1996+) |
| nws_era | NWS's own data source for that year |

## mart_flight_panel (one row per UTC hour, 2004 to the last scheduled flight)
| Column | Meaning |
|---|---|
| dep_scheduled / dep_disrupted / dep_cancelled | CHS departures scheduled in the hour; of those 15+ min late, cancelled or diverted; cancelled |
| dep_mean_delay_min | mean departure delay (minutes, early = 0) among operated flights |
| arr_scheduled / arr_disrupted | the same for CHS arrivals, by scheduled arrival hour |
| wx_obs | KCHS observations in the hour (null = none) |
| heavy_rain, high_wind, ifr, lifr, thunder, heavy_rain_metar | weather flags (analysis plan section 3) |
| tropical / tropical_window | KCHS inside a 34-kt radius / within ±24 h of such an hour |
| tide_ft, tide_6min_max_ft, tide_6min_obs | hourly reading at h:00; 6-minute max in the hour and its reading count |
| tide_ft_minus_364d / _plus_364d / _lead_48h | placebo series |
| hour_local, local_hour_of_week (0 = Monday 00:00), year_month, iso_week | fixed-effect and cluster keys (local clock) |
| holiday | local date within ±1 day of a federal holiday or observed weekday |
