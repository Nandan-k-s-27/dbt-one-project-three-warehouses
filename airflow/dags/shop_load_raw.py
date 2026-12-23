"""Stand-in for a real loader. Its last task updates the asset that starts dbt_marts."""

from __future__ import annotations

import os
from datetime import datetime

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG
from shop_common import DBT, DEFAULT_ARGS, RAW_ORDERS, SHOP_HOME

PYTHON = DBT.removesuffix("dbt") + "python"
DB = os.environ.get("SHOP_DUCKDB_PATH", str(SHOP_HOME / "warehouse" / "shop.duckdb"))

with DAG(
    dag_id="shop_load_raw",
    description="Load the next batch of raw shop data",
    schedule=None,
    start_date=datetime(2026, 1, 1),
    max_active_runs=1,
    default_args={**DEFAULT_ARGS, "retries": 0},  # a batch is not idempotent
    tags=["shop"],
):
    BashOperator(
        task_id="load_batch",
        cwd=str(SHOP_HOME),
        bash_command=f'if [ -s "{DB}" ]; then step=batch; else step=init; fi; "{PYTHON}" -m generator.shop $step --db "{DB}"',
        outlets=[RAW_ORDERS],
    )
