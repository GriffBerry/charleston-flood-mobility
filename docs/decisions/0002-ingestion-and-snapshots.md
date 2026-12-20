# ADR-0002: Polite ingestion and immutable dated snapshots

- Status: accepted
- Date: 2026-12-20

## Context
Every source is a keyless public endpoint whose content can change under us:
- NOAA turns preliminary water levels into verified ones.
- BTS re-posts monthly files.
- NHC re-releases HURDAT2 with revisions.

Unlike the sister project's git sources, these APIs have no upstream commit SHA to pin.

## Decision
1. **Snapshot key = source + request window + fetch date (UTC).** Example: `data/snapshots/coops_hourly/2024/fetched=2026-12-20/8665530_2024.csv`. A file is never overwritten. A re-fetch writes a new dated file.
2. **Manifest, committed.** `data/manifest.csv` gets one row per snapshot: source, request URL (no secrets exist), window, sha256, bytes, rows, and fetched_at. Two fetches with the same window and different hashes count as an upstream revision. They are logged, never silently replaced.
3. **Build from the manifest.** The build uses the newest snapshot per (source, window), so `make all` is reproducible from the manifest.
4. **Politeness.** Every request is polite:
   - A descriptive User-Agent.
   - A 1 s minimum gap per host.
   - Exponential backoff on 429/5xx.
   - A local cache, so a closed window (e.g. a verified past year) is fetched once.
   - The CO-OPS `application=` parameter.
5. **Raw data is not committed.** NOAA, NWS, NHC, BTS, and IEM data are US-government or public-domain works. Snapshots are attached to a GitHub Release so a clone can rebuild without hammering upstream. Large BTS zips are not re-hosted; only the CHS-filtered extract is, with the source zip's hash recorded. BTS terms are to be confirmed in P2.

## Consequences
- History is append-only and auditable.
- Verified past years are fetched once. Only the current year's tides and the newest months of BTS and weather are re-pulled by the weekly refresh.
