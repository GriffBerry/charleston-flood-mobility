# Pre-registered analysis plan

- **Status:** registered 2026-12-20. The commit that adds this file comes before any code that reads flight outcomes.
- **Rule:** nothing below changes silently. Every later change goes in [Deviations](#deviations-from-plan) with a date and reason.

## 0. What had been seen before this plan was written
Recon (2026-12-20) looked only at the items below.
- **Tide data (exposure side):** NOAA CO-OPS station metadata, plus a handful of sample rows to confirm formats (Jan 2024 hourly, Oct 2024 6-minute).
- **The validation target:** NWS Charleston's yearly coastal-flood event counts.
- **Weather:** two days of KCHS weather rows (2024-09-26/27), to confirm the IEM format.
- **BTS documentation only:** the `readme.html` inside one monthly zip, for column definitions. **No flight rows were read.** The flight outcome analysis below is therefore blind.

## 1. Questions and hypotheses
| ID | Question | Pre-registered expectation |
|---|---|---|
| H1 | How many hours a year is Charleston Harbor at or above each NWS threshold, and how has that changed since 1922? | Strong upward trend. |
| H2 | Can we reproduce NWS Charleston's yearly event counts from raw gauge data? | Close agreement where methods match; differences explained by method era. |
| H3 | **Primary.** Do tidal flood hours (≥ 7.0 ft MLLW) disrupt flights at CHS, after controlling for weather? | **No effect.** The airfield sits inland at about 10 m elevation, so tides don't touch it. Flood tides co-occur with nor'easters and tropical systems, so any raw association should come from weather. |
| H4 | How sensitive are CHS flights to heavy rain, high wind, low ceiling/visibility, thunderstorms and tropical systems? | Positive effects, largest for thunderstorms and tropical systems. |

## 2. Data and windows
| Source | Use | Window |
|---|---|---|
| NOAA CO-OPS 8665530 `hourly_height` (verified) | exposure (primary), flight regressor | 1922-01-01 to last complete month |
| CO-OPS `water_level` 6-min (verified) | resolution-bias check, robustness | 1996-01-01 to last complete month |
| CO-OPS `high_low` | NWS reproduction | as available |
| NWS Charleston event database CSV | validation target | 1922 to latest |
| BTS On-Time Reporting, `Origin == "CHS"` or `Dest == "CHS"` | outcomes | 2004-01-01 to latest released month |
| Iowa Environmental Mesonet ASOS, station CHS | weather flags | same as flights |
| NHC HURDAT2 Atlantic | tropical flags | 2004 onward (wind radii start in 2004) |

The flight window starts in 2004 because it is the first full year with both BTS delay-cause fields and HURDAT2 34-kt wind radii. The radii start is documented in the HURDAT2 format notes; the cause-field start date is to be confirmed from BTS documentation.

All timestamps are stored in UTC. The analysis unit is the **UTC clock hour** [h:00, h+1:00).

## 3. Event definitions (fixed; values also in `config/events.toml`)
Each weather flag applies to an hour if **any** KCHS observation (routine or special) time-stamped in that hour meets it.

| Flag | Definition | Source of the cutoff |
|---|---|---|
| `tide_flood` | CO-OPS hourly height at h:00 ≥ **7.0 ft MLLW** | NWS Charleston Coastal Flood Advisory criterion (weather.gov/chs/criteria) |
| `tide_moderate` / `tide_major` | ≥ 7.5 / ≥ 8.0 ft MLLW | NWS Charleston (weather.gov/chs/coastalflood; Coastal Flood Warning ≥ 8.0) |
| `heavy_rain` | `p01i` > **0.30 in** in the hour | FMH-1 (2019) Table 8-1: heavy rain is "more than 0.30 inch per hour" |
| `high_wind` | `gust` ≥ **35 kt** or `sknt` ≥ **27 kt** | NWS Charleston Wind Advisory: gusts 40–57 mph or sustained 30–39 mph. Converted to whole knots and rounded up (40 mph = 34.8 kt; 30 mph = 26.1 kt) |
| `ifr` | ceiling < **1,000 ft** AGL or `vsby` < **3 mi** | Aviation Weather Center flight categories (IFR and LIFR) |
| `lifr` | ceiling < **500 ft** AGL or `vsby` < **1 mi** | same |
| `thunder` | any `wxcodes` token containing `TS` (includes `VCTS`) | FMH-1 present-weather codes |
| `tropical` | KCHS inside the quadrant-specific **34-kt wind radius** of a HURDAT2 system, with fixes and radii linearly interpolated to the hour | HURDAT2 best-track 34-kt radii (tropical-storm-force wind extent) |

Ceiling is the lowest `BKN`, `OVC` or `VV` layer. The NWS wind criteria refer to non-convective winds sustained for an hour. We use the numbers as cutoffs on individual observations; thunderstorms are flagged separately.

**Holidays:** US federal holidays ±1 day, from a committed seed table.

## 4. Outcomes (flights)
- **Unit:** CHS departures, assigned by scheduled departure (`CRSDepTime`, CHS local time). CHS arrivals are assigned by scheduled arrival (`CRSArrTime`, CHS local time). Local times convert to UTC with `America/New_York`. For the repeated fall-back hour, the first occurrence (EDT) is used; this affects 1 hour a year.
- **Primary outcome:** per UTC hour, the share of scheduled **departures** that are *disrupted*: `DepDel15 == 1` or `Cancelled == 1` or `Diverted == 1`.
- **Secondary outcomes:**
  - the same share for arrivals (`ArrDel15`, `Cancelled`, `Diverted`)
  - cancellation share
  - mean `DepDelayMinutes` among operated departures
- Hours with no scheduled CHS departures are dropped.
- Delay-cause fields (`WeatherDelay`, `NASDelay`, ...) are described, not modelled. BTS's weather cause covers only extreme weather, and most weather delay is coded as NAS. The methodology will say so once that is confirmed from BTS documentation.

## 5. Main model
For hour *h*:

```
y_h = β_tide·tide_flood_h + β_rain·heavy_rain_h + β_wind·high_wind_h + β_ifr·ifr_h
      + β_ts·thunder_h + β_trop·tropical_h + γ·holiday_h
      + FE(local hour-of-week) + FE(year × month) + ε_h
```

- **Estimator:** weighted least squares, weights = scheduled departures in the hour, in **statsmodels** (`statsmodels.formula.api.wls`).
- **Standard errors:** cluster-robust by **ISO week**. Delays carry over from hour to hour, so errors are correlated within a week. Treating each week as one independent cluster is robust to any pattern of correlation inside it.
- **Year × month fixed effects** absorb schedule changes, carrier mix, COVID-era collapses and seasonality. The tide coefficient is identified from within-month variation.
- **Also reported, by design:**
  1. The same model **without weather controls**. This shows how much of any raw tide association weather explains.
  2. A **dose-response** version that replaces `tide_flood` with bins of hourly height: < 6.0 ft (reference), 6.0–6.49, 6.5–6.99, 7.0–7.49, 7.5–7.99, ≥ 8.0.

**Event study (descriptive companion):** for each event hour, compare the outcome with the mean outcome at the same local hour-of-week in the nearest two earlier and two later weeks that have no flag of that type and no holiday.

## 6. What counts as "no effect"
These decision rules apply to β_tide on the primary outcome (H3):
- **No effect:** the 90% confidence interval includes 0 **and** lies entirely within **±2 percentage points**.
- **Effect:** the 90% CI excludes 0.
- **Inconclusive:** the CI includes 0 but extends beyond ±2 pp.

Why ±2 pp: it is a judgment call about the smallest change an airport operations manager would act on, fixed before seeing any flight data. CHS hourly volumes and the baseline disrupted share are unknown to us at registration.

The five weather coefficients (H4) are secondary. They are reported with 90% CIs and Holm-adjusted p-values, and are never cherry-picked.

## 7. Placebo tests (each should show no effect)
1. **Fake dates:** shift the `tide_flood` series by ±364 days (same weekday) and re-estimate.
2. **Fake threshold:** replace `tide_flood` with sub-flood high water (6.0–6.9 ft), with weather controls.
3. **Lead:** `tide_flood` at h+48 h. A future tide cannot cause a delay now.

## 8. Robustness checks
1. **Alternative baseline:** compare the event-study matched-week estimate with the regression.
2. **Drop tropical windows:** exclude every hour within ±24 h of a `tropical` hour.
3. **Tide resolution:** use the 6-minute maximum in the hour instead of the h:00 reading (1996+).
4. **Weather definition:** define heavy rain by METAR intensity (`+RA`, `+SHRA`, `+TSRA`) instead of `p01i`. If NCEI Global Hourly (ISD) for USW00013880 is reachable, use it as a second weather source; otherwise log a deviation.
5. **Standard errors:** Newey-West HAC, 48 lags, on the contiguous hourly index.
6. **COVID:** exclude 2020-03-01 to 2021-06-30.

## 9. Uncertainty
- **Regression coefficients:** an analytic cluster-robust 90% CI, plus a **block bootstrap by ISO week** (2,000 replicates, seed 20261220, percentile 90% CI). If the two disagree materially, report the wider one.
- **Exposure:** yearly flood hours are counts, not samples. Their uncertainty is the measurement method, so each year is shown as a range: hourly-height count (lower) to 6-minute count (upper) for 1996+. The pre-1996 bias is extrapolated from the overlap and labelled as such.
- **Decade means:** reported with a 90% bootstrap interval over years within the decade.
- No single point value is ever published without a range.

## 10. NWS reproduction (H2) acceptance rule
- A **tide event** is a CO-OPS high tide (`high_low` product) ≥ threshold. Where `high_low` is unavailable, it is a local maximum of the hourly series within a 12.42-hour tidal cycle.
- Our yearly count is compared with the NWS CSV for **1980–2025**. Agreement means |ours − NWS| ≤ 2 events in at least 90% of those years.
- Every year outside that band gets an explanation (for example a data-source era boundary, gaps, or verified vs. preliminary data), or is flagged as unexplained.
- NWS's own summary sentence ("57 events a year since 2020") disagrees with its own table: 2020–2025 averages 60.8 there. We report both and the arithmetic.

## Deviations from plan
Each entry says whether it was written before or after the result it affects was computed.

### 2026-12-20: exposure details the plan left open (written before any exposure result)
1. **Incomplete years.** A year counts toward decade means only if at least 95% of its hours have an hourly reading. Excluded years are still shown and flagged. The running year (2026) is shown year-to-date and never enters a decade mean.
2. **The 6-minute upper bound, made precise.** "6-minute count" (section 9) means the number of clock hours whose highest 6-minute reading reaches the threshold. An hour counts only if it has at least 8 of its 10 readings. A year uses this bound only if such hours cover at least 95% of the year; otherwise its upper bound is extrapolated.
3. **Pre-1996 extrapolation.** Upper bound = hourly count × the median upper/lower ratio over complete 1996+ years, computed separately per threshold.
4. **Hourly-peak events (section 10)**: an hour higher than each of the 6 hours before it and at least as high as each of the 6 hours after it.
5. **NWS comparison years** follow NWS's local (LST/LDT) calendar: CO-OPS high/low times are converted from GMT to `America/New_York` before counting.

### 2026-12-20: BTS documentation confirmed (written before any flight result)
BTS's page "Understanding the Reporting of Causes of Flight Delays and Cancellations" (read 2026-12-20) confirms two items marked unverified above: cause-of-delay reporting began in **June 2003**, so a 2004 start is the first full year with cause fields; and the "Weather" cause covers only **extreme** weather, with non-extreme weather coded under NAS. No analysis choice changes.

### 2026-12-20: flight-panel details (written before any flight result)
1. **Hours with no weather observation** have unknown flags. They are dropped from the models (complete cases); the count is reported.
2. **Arrival dates.** BTS `FlightDate` is the scheduled departure date. An arrival is moved to the next day when `CRSArrTime < CRSDepTime`. This is approximate for non-Eastern origins and only affects the secondary arrivals outcome.
3. **Tropical hours** include every HURDAT2 status (TS, HU, extratropical, subtropical...) whenever the 34-kt radii place KCHS inside the wind field. Hours between two fixes are interpolated only when both fixes have all four radii.
4. **Fixed effects are absorbed, not estimated.** The 168 hour-of-week and ~275 year×month dummies are removed by weighted alternating projections (Frisch-Waugh-Lovell), then statsmodels WLS runs on the demeaned data with ISO-week clustered errors. The coefficients are identical to the full dummy regression (a test checks this). The small-sample correction counts the absorbed dummies.
5. **Bootstrap scope.** The 2,000-replicate week-block bootstrap is run for the main model and the no-weather model. Placebos and robustness checks use the analytic cluster-robust interval only, to keep the rebuild under the CI time limit.
