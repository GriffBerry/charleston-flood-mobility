# One command rebuilds everything from a fresh clone: `make all`.
# Pipeline targets are added phase by phase (see README "How it works").

.PHONY: all setup lint format typecheck test check thresholds clean

all: setup check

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
