# Methodology

The registered plan is [analysis-plan.md](analysis-plan.md); every later detail is in its dated Deviations section. Tool choices are in [decisions/](decisions/).

## Exposure (H1)
- **Series.** NOAA CO-OPS hourly heights for station 8665530, 1922 onward, ft MLLW, GMT. The staging model puts readings on a complete UTC calendar grid, because CO-OPS omits some missing hours instead of returning blanks (for example 1990-11-23 to 1990-12-31). Completeness is measured against the calendar.
- **Flood hour.** An hourly reading at or above 7.0 / 7.5 / 8.0 ft MLLW (NWS Charleston's lines, checked against NOAA metadata on every build).
- **Range, not a point.** Hourly readings miss peaks between the hours, so each year is a range:
  - lower bound: the hourly-reading count
  - upper bound: the number of clock hours whose highest 6-minute reading reaches the line (1996+; hours need at least 8 of 10 readings)
  - before 1996, the upper bound is the hourly count times the median upper/lower ratio of complete 1996+ years, labelled "extrapolated"
- **Incomplete years.** Years with under 95% of hours recorded are shown but kept out of decade means.
- **Decade means** carry a 90% bootstrap interval over the years in the decade (2,000 draws, seed 20261220).

## NWS reproduction (H2)
- **What NWS counts.** NWS Charleston counts *tides* (each high tide at or above 7.0 ft), by local date.
- **Our equivalent.** We count CO-OPS high tides (H and HH) at or above 7.0 ft after converting GMT to America/New_York. For years without high/low data, we use local maxima of the hourly series.
- **Diagnostic, not the registered test.** For each high tide, we also take the highest raw 6-minute reading within 60 minutes. This separates NOAA's fitted high/low curve from NWS's raw-reading method.

## Flights (H3, H4)
- **Unit.** Each UTC hour with at least one scheduled CHS departure, 2004 onward. Departures are assigned by scheduled local time converted to UTC; repeated fall-back hours use the first (EDT) occurrence.
- **Outcome.** The share of departures that were 15+ minutes late, cancelled or diverted.
- **Model.** WLS weighted by departures, with local hour-of-week and year×month fixed effects absorbed by alternating projections ([ADR-0006](decisions/0006-flight-model.md)). Errors are clustered by ISO week.
- **Uncertainty.** A week-block bootstrap (2,000 replicates) runs for the main and no-weather models; the decision rule uses the wider interval.
- **Weather flags.** A flag is on when any KCHS observation in the hour meets the cutoff (plan section 3). Hours with no observation have unknown flags and are dropped.
- **Tropical flag.** KCHS is inside the quadrant-specific HURDAT2 34-kt radius, with positions and radii linearly interpolated to the hour.
- **Holidays.** US federal holidays and observed weekdays, ±1 day. The list is generated in code (`flood_mobility.holidays`) and committed as a dbt seed.
- **Delay causes are described, not modelled.** BTS's "Weather" cause covers only extreme weather; non-extreme weather falls under NAS ([BTS definitions](https://www.bts.gov/topics/airlines-and-airports/understanding-reporting-causes-flight-delays-and-cancellations)).
