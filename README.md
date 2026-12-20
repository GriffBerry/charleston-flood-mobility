# Charleston flooding and transportation

**Question:** how much does coastal flooding disrupt Charleston's transportation, and how fast is that exposure growing?

> **Status: in progress.** This README follows the format of a client memo. Sections fill in as each phase ships. No numbers appear here until a tested function produces them.

## 1. The answer
_Pending P1 (exposure) and P2 (flights)._

## 2. One chart
_Pending P1._

## 3. Three findings, with ranges
_Pending._

## 4. What this can't tell you
- **It measures correlation, not cause.** Holidays, events and school schedules also move traffic and delays.
- **Rare storms are shown as case studies,** not averaged into a rate.
- **Sea-level-rise numbers (if added later) are official scenarios, not forecasts.**

## 5. How it works
```
ingest -> immutable snapshots -> validate -> transform (UTC hourly spine) -> analysis -> static site
```
Risk = **exposure** (hours the Charleston Harbor tide gauge spends above NWS flood thresholds) × **sensitivity** (how flights, and later roads and port, respond per flood hour).

The data is small: about a million hourly tide readings plus Charleston's flight records. Everything runs on a laptop with DuckDB. There is no cloud warehouse. See [ADR-0001](docs/decisions/0001-scope-and-stack.md).

## 6. Run it
```bash
make all
```

## 7. Key decisions
See [docs/decisions/](docs/decisions/) and the pre-registered [analysis plan](docs/analysis-plan.md).

## 8. Sources
- NOAA CO-OPS, station 8665530 (Charleston, SC): water levels and metadata. https://tidesandcurrents.noaa.gov/api/
- NWS Charleston Coastal Flood Event Database. https://www.weather.gov/chs/coastalflood
