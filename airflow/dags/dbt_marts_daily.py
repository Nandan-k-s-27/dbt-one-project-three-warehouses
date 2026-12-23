"""Date-partitioned twin of dbt_marts for backfills. Each run rebuilds one business date.

    airflow backfill create --dag-id dbt_marts_daily --from-date 2026-11-01 \
        --to-date 2026-11-30 --reprocess-behavior failed --max-active-runs 1
"""

from __future__ import annotations

from datetime import datetime

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG
from shop_common import DBT, DEFAULT_ARGS, PROJECT, TARGET

with DAG(
    dag_id="dbt_marts_daily",
    description="Rebuild the incremental facts for one business date",
    schedule="@daily",  # a backfill needs dates to iterate over
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=["shop", "dbt", "backfill"],
):
    BashOperator(
        task_id="rebuild_facts",
        cwd=str(PROJECT),
        bash_command=(
            f'"{DBT}" run --target {TARGET} --select fct_order_lines+ fct_payments '
            "--vars '{backfill_start: \"{{ ds }}\", backfill_end: \"{{ ds }}\"}'"
        ),
    )
