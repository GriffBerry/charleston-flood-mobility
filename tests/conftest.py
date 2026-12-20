import shutil
from pathlib import Path

import pytest

FIXTURE_DATA = Path(__file__).parent / "fixtures" / "data"
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def built_warehouse(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build the full warehouse (exposure + flights) from the committed fixtures, once."""
    from flood_mobility import pipeline

    work = tmp_path_factory.mktemp("wh")
    dbt_dir = work / "dbt"
    shutil.copytree(ROOT / "dbt", dbt_dir, ignore=shutil.ignore_patterns("target", "logs"))
    db = work / "warehouse.duckdb"
    pipeline.build(FIXTURE_DATA, db, dbt_dir, ROOT / "config", with_flights=True)
    return db
