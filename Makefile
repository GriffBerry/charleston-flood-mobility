# One command rebuilds everything: `make all`.
#   setup + checks -> data (fetch missing snapshots) -> warehouse (load + dbt build) -> results
# A first full fetch from upstream takes hours (BTS serves ~240 KB/s per connection); see
# README "How to run it" for restoring snapshots from the GitHub Release instead.

.PHONY: all setup lint format typecheck test check data restore build analyze site pipeline thresholds clean

all: setup check pipeline

pipeline: data build analyze site

setup:
	uv sync --frozen

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff format .
	uv run ruff check --fix .

typecheck:
	uv run mypy

test:
	uv run pytest

check: lint typecheck test

data:
	uv run flood-mobility fetch

build:
	uv run flood-mobility build

analyze:
	uv run flood-mobility analyze

site:
	uv run flood-mobility site

# Download released snapshots (GitHub Release assets) instead of fetching upstream.
restore:
	uv run flood-mobility restore

# Live check of config thresholds against NOAA station metadata (network).
thresholds:
	mkdir -p build
	curl -sf -A "charleston-flood-mobility" -o build/station.json \
	  "https://api.tidesandcurrents.noaa.gov/mdapi/prod/webapi/stations/8665530.json?expand=floodlevels,datums"
	uv run flood-mobility check-thresholds --metadata build/station.json

clean:
	rm -rf .venv .mypy_cache .ruff_cache .pytest_cache .coverage build dbt/target dbt/logs \
	       data/reports data/*.duckdb
	chmod -R u+w data/snapshots 2>/dev/null; rm -rf data/snapshots
