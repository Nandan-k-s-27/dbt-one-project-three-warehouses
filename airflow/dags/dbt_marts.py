"""Builds the project whenever new raw orders land. There is no clock schedule."""

from __future__ import annotations

from datetime import datetime

from airflow.sdk import AsyncCallback, DeadlineAlert, DeadlineReference
from cosmos import DbtDag, ExecutionConfig, LoadMode, ProfileConfig, ProjectConfig, RenderConfig
from shop_common import DBT, DEADLINE, DEFAULT_ARGS, MAX_TASKS, PROJECT, RAW_ORDERS, TARGET, report_late_run

dbt_marts = DbtDag(
    dag_id="dbt_marts",
    description="Snapshots, models and tests, one task per dbt node",
    schedule=[RAW_ORDERS],
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    max_active_tasks=MAX_TASKS,
    default_args=DEFAULT_ARGS,
    # Airflow 3 removed SLAs. DeadlineAlert replaces them and is still marked experimental.
    deadline=DeadlineAlert(
        reference=DeadlineReference.DAGRUN_QUEUED_AT,
        interval=DEADLINE,
        callback=AsyncCallback(report_late_run),
    ),
    project_config=ProjectConfig(
        dbt_project_path=PROJECT,
        # Built into the image. Without it Cosmos runs `dbt ls` when Airflow parses this file.
        manifest_path=PROJECT / "target" / "manifest.json",
        install_dbt_deps=False,
    ),
    render_config=RenderConfig(
        load_method=LoadMode.DBT_MANIFEST,
        # A `relationships` test reads two models. Without this it runs right after the first one.
        should_detach_multiple_parents_tests=True,
    ),
    profile_config=ProfileConfig(
        profile_name="shop", target_name=TARGET, profiles_yml_filepath=PROJECT / "profiles.yml"),
    execution_config=ExecutionConfig(dbt_executable_path=DBT),
    tags=["shop", "dbt"],
)
