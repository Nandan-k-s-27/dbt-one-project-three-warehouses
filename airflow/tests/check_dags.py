"""Loads the DAGs in the image and checks what makes the orchestration work."""

from airflow.configuration import conf
from airflow.dag_processing.dagbag import DagBag

bag = DagBag()
assert not bag.import_errors, bag.import_errors
assert set(bag.dags) == {"shop_load_raw", "dbt_marts", "dbt_marts_daily"}, set(bag.dags)

loader, marts, daily = (bag.dags[d] for d in ("shop_load_raw", "dbt_marts", "dbt_marts_daily"))
assert [asset.name for asset in loader.get_task("load_batch").outlets] == ["raw_orders"]
assert "Asset" in type(marts.timetable).__name__, marts.timetable
assert marts.deadline, "dbt_marts has no deadline alert"
assert marts.max_active_tasks == 1, "DuckDB allows one writer"
assert conf.getint("core", "parallelism") == 1, "DuckDB allows one writer across all DAGs"
assert "DataInterval" in type(daily.timetable).__name__, "ds must be the day that ended"

ids = set(marts.task_ids)
for node in ("stg_shop__orders", "fct_order_lines", "snap_customers"):
    assert any(node in task_id for task_id in ids), f"{node} has no task"
assert all(task.retries == 2 for task in marts.tasks)

# A test that reads two models must wait for both.
[two_model_test] = [t for t in marts.tasks if "relationships_fct_order_lines_customer_key" in t.task_id]
upstream = " ".join(two_model_test.upstream_task_ids)
assert "fct_order_lines" in upstream and "dim_customers" in upstream, upstream
print(f"DAGs load. dbt_marts has {len(ids)} tasks and runs on {type(marts.timetable).__name__}.")
