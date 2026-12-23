"""Settings shared by the DAGs, and the callback for a late run."""

from __future__ import annotations

import logging
import os
from datetime import timedelta
from pathlib import Path

from airflow.sdk import Asset

SHOP_HOME = Path(os.environ.get("SHOP_HOME", "/opt/shop"))
PROJECT = SHOP_HOME / "transform"
DBT = os.environ.get("DBT_EXECUTABLE", "/opt/venvs/dbt-v2/.venv/bin/dbt")
TARGET = os.environ.get("DBT_TARGET", "duckdb")
# DuckDB allows one writing process at a time. The image also sets PARALLELISM to 1, because
# this limit works inside one DAG only. A cloud warehouse needs neither.
MAX_TASKS = 1 if TARGET == "duckdb" else 8

RAW_ORDERS = Asset("raw_orders")
DEADLINE = timedelta(minutes=45)

DEFAULT_ARGS = {
    "retries": 2,
    "retry_delay": timedelta(minutes=2),
    "retry_exponential_backoff": 2.0,  # a multiplier: the wait doubles each time
}


async def report_late_run(**kwargs) -> None:
    """Runs in the triggerer. Replace the log line with a call to your alert channel."""
    run = (kwargs.get("context") or {}).get("dag_run") or {}
    logging.getLogger(__name__).error("dbt_marts missed its deadline of %s: %s", DEADLINE, run)
