# ADR-0003: Tide resolution, datum, thresholds and time

- Status: accepted
- Date: 2026-12-20

## Context
- **Resolution changes over time.** CO-OPS offers verified hourly heights (`hourly_height`, from 1921-10-01) and 6-minute levels (`water_level`). NWS Charleston's event database also changes source: hourly heights to Nov 1979, high/low tides Dec 1979–Nov 1995, and 6-minute data after that.
- **Hourly readings miss peaks.** A high tide that crests at 7.05 ft at 14:24 can read 6.98 ft at 14:00 and at 15:00. So hourly data undercounts threshold crossings against 6-minute data.
- **Local time breaks at DST.** Requests with `time_zone=lst_ldt` return a blank row for 2024-03-10 02:00, a local time that does not exist.

## Decision
- **Primary exposure series: hourly heights, 1922 to present.** One method across the whole record, so the trend is not an artifact of a change in resolution.
- **The 6-minute data (1996+) is used twice:**
  1. To measure the hourly series' undercount on the overlap years.
  2. In the NWS reproduction, alongside high/low data, to match their method era by era.
- **Time:** every request uses `time_zone=gmt`, and storage is UTC. Local time is derived only for display and for hour-of-week fixed effects, via `America/New_York`.
- **Datum and units:** MLLW, feet. The tidal datum epoch (1983–2001) is recorded in config. A change fails the threshold check.
- **Thresholds:** NWS Charleston's 7.0 / 7.5 / 8.0 ft MLLW (minor / moderate / major).
  - They come from `config/thresholds.toml`, with sources.
  - On every refresh they are checked against CO-OPS metadata (`nws_*` levels minus MLLW, tolerance 0.02 ft).
  - NOAA's separate NOS high-tide-flooding thresholds (7.64 / 8.57 / 9.84 ft MLLW) are **not** used for exposure. They appear only when comparing with NOAA's annual flood-day counts.

## Consequences
- The headline series is consistent but conservative (biased low). We publish the size of that bias.
- Three units appear and are always labelled:
  - NWS counts **tides** (events).
  - NOAA counts **days**.
  - We count **hours**.
