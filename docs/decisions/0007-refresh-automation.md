# ADR-0007: Weekly refresh and deploy

- Status: accepted
- Date: 2026-12-20

## Context
NOAA verifies water levels with a lag of a few weeks, BTS posts a new month of flights roughly monthly, and IEM and HURDAT2 update on their own schedules. The site should follow them without manual work, and a broken upstream must never publish a half-built site.

## Decision
- **Weekly job** (`refresh.yml`, Tuesdays 13:41 UTC):
  1. Restore released snapshots and verify every manifest hash.
  2. Check the flood thresholds against live NOAA metadata.
  3. Fetch only windows that are new or still open (ADR-0002).
  4. Validate, rebuild the warehouse, re-run the analysis, and re-render the README and site.
- **All decisions live in Python** (`flood_mobility.automation`). The workflow reads one file, `data/reports/outcome.json`, and acts on its `status`:
  - `ok`: commit the manifest, results, README and figure, publish the new snapshots as a Release, and deploy.
  - `failed`: commit and deploy nothing, and open a `data-health` issue, or comment on the open one with the same title.
- **Pages builds render only.** They take the committed `results/` and fail if the committed README differs from what the code renders. The heavy rebuild happens once a week, not on every push.
- **Commits made by automation** use the owner's identity and noreply email.
- A manual run can simulate a failure to test the issue path without touching data.

## Consequences
- A failed week leaves the last good site up and a visible issue.
- The first scheduled run can only be confirmed after its slot.
