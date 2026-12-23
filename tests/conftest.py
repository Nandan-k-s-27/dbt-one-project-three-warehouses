"""Every test works on its own DuckDB file in a temporary folder, never on warehouse/."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from generator import shop  # noqa: E402
from scripts.build import dbt_path  # noqa: E402


class Warehouse:
    def __init__(self, folder: Path, project: Path = ROOT / "transform"):
        self.folder, self.project, self.db = folder, project, folder / "shop.duckdb"

    def dbt(self, *args: str, check: bool = True, **env: str) -> dict[str, str]:
        """Run dbt v2 and return {unique_id: status}."""
        target = self.folder / "target"
        results = target / "run_results.json"
        results.unlink(missing_ok=True)
        run = subprocess.run(
            [dbt_path("v2"), *args], cwd=self.project, capture_output=True, text=True, encoding="utf-8", check=False,
            env={**os.environ, "DBT_TARGET": "duckdb", "SHOP_DUCKDB_PATH": str(self.db), "DBT_TARGET_PATH": str(target),
                 "DBT_LOG_PATH": str(self.folder / "logs"), "DBT_SEND_ANONYMOUS_USAGE_STATS": "false", **env})
        self.output = run.stdout + run.stderr
        if check and run.returncode:
            pytest.fail(f"dbt {' '.join(args)} exited {run.returncode}\n{self.output[-6000:]}")
        if not results.exists():
            return {}
        return {r["unique_id"]: r["status"] for r in json.loads(results.read_text(encoding="utf-8"))["results"]}

    def sql(self, query: str) -> list[tuple]:
        with duckdb.connect(str(self.db)) as con:
            return con.execute(query).fetchall()

    def generate(self, command: str, as_of: datetime) -> dict:
        with duckdb.connect(str(self.db)) as con:
            if command == "init":
                return shop.init(con, seed=7, now=as_of, days=120, customers=120, orders=600)
            return shop.batch(con, now=as_of, orders=15)


@pytest.fixture(scope="session")
def now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


@pytest.fixture(scope="session")
def two_runs(tmp_path_factory, now):
    """Opening load and build, then one batch of changes and an incremental build."""
    house = Warehouse(tmp_path_factory.mktemp("two_runs"))
    house.generate("init", now - timedelta(hours=100))
    house.dbt("build")
    house.before = dict(house.sql("select order_id, sum(net_amount) from analytics.fct_order_lines group by 1"))
    house.changes = house.generate("batch", now)
    house.dbt("build")
    return house
