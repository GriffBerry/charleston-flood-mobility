# ADR-0005: Plain HTML + pinned Vega-Lite site

- Status: accepted
- Date: 2026-12-20

## Context
The site needs a handful of pages: a headline, exposure, flight sensitivity, methodology/plan/limits, and later a map and storm pages. It must:
- work on a phone
- deploy to GitHub Pages
- show headline text from deterministic templates, never from an LLM

## Decision
- **Pages:** HTML rendered at build time by Python and Jinja2.
- **Charts:** Vega-Lite specs built in Python and tested as dicts. In the browser they render through vega-embed from a CDN, at exact pinned versions with Subresource Integrity hashes.
- **Map (P5):** MapLibre GL, pinned the same way.
- **Headline:** a fixed Jinja template filled with tested numbers. Each number shows its range.
- **Deploy:** the GitHub Actions Pages workflow.

## Alternatives rejected
- **Observable Framework:** adds Node, npm and a second lockfile to a Python repo.
- **Streamlit or Dash:** need a running server, which Pages can't host.
- **Static PNGs only:** not responsive and not interactive.
