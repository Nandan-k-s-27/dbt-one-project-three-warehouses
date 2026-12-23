"""Stand-in for a real loader. Its last task updates the asset that starts dbt_marts.

It fills the DuckDB file only. For a cloud target, let your own loader update the asset."""

from __future__ import annotations

import os
from datetime import datetime

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG
from shop_common import DBT, DEFAULT_ARGS, RAW_ORDERS, SHOP_HOME, TARGET

if TARGET != "duckdb":
    raise RuntimeError(f"shop_load_raw loads DuckDB only, but DBT_TARGET is {TARGET}")

PYTHON = DBT.removesuffix("dbt") + "python"
DB = os.environ.get("SHOP_DUCKDB_PATH", str(SHOP_HOME / "warehouse" / "shop.duckdb"))

with DAG(
    dag_id="shop_load_raw",
    description="Load the next batch of raw shop data",
    schedule=None,
    start_date=datetime(2026, 1, 1),
    max_active_runs=1,
    default_args=DEFAULT_ARGS,  # the generator writes in one transaction, so a failed load leaves nothing
    tags=["shop"],
):
    BashOperator(
        task_id="load_batch",
        cwd=str(SHOP_HOME),
        bash_command=f'"{PYTHON}" -m generator.shop load --db "{DB}"',
        outlets=[RAW_ORDERS],
    )
