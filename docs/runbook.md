# Runbook

## Connect a cloud target

Fill in the variables from `.env.example`, then:

```bash
uv run --project envs/v2 python -m generator.shop init
uv run --project envs/v2 python -m generator.shop export
uv run --project envs/v2 python scripts/build.py --target duckdb
uv run --project envs/v2 python scripts/build.py --target snowflake --load-raw
```

The last line of each build starts with `TOTALS`. The two lines must be equal.

**Snowflake**

```sql
create role if not exists shop_transformer;
create warehouse if not exists shop_xs warehouse_size = xsmall auto_suspend = 60 initially_suspended = true;
create database if not exists shop;
grant usage on warehouse shop_xs to role shop_transformer;
grant usage, create schema on database shop to role shop_transformer;
create user if not exists shop_dbt type = service default_role = shop_transformer rsa_public_key = '<public key>';
grant role shop_transformer to user shop_dbt;
```

**Databricks**: create the catalog `shop` and give the service principal `USE CATALOG` and
`CREATE SCHEMA` on it. Use a serverless SQL warehouse with a short auto-stop.

**Fabric**: create a warehouse named `shop` and add the service principal to the workspace as
Contributor. Install the second environment first: `uv sync --locked --project envs/v1-fabric`.
Pause the capacity after the session if you pay for one.

## When something fails

| Symptom | Do this |
|---|---|
| `assert_revenue_reconciles` fails | Open the stored rows in `<schema>_test_failures`. If only the mart side is empty, a day is missing: backfill it |
| Freshness error | The loader stopped. Check `shop_load_raw` before running dbt again |
| `not_null` constraint on `customer_key` | An order names a customer that no snapshot has seen. Load customers before orders |
| A contract error | A column type changed. Agree on it with whoever reads the mart, then edit the contract |
| `customer_key` looks out of date | Run a backfill for the affected dates |
| DuckDB file is locked | Another process has it open. DuckDB allows one writer |
| You changed an `env_var` or a tag | `state:modified` does not see it. Run a full build |

## Backfill

```bash
# without Airflow
cd transform
dbt run --select fct_order_lines+ fct_payments \
  --vars '{backfill_start: "2026-11-01", backfill_end: "2026-11-30"}'

# with Airflow, one run per day
airflow backfill create --dag-id dbt_marts_daily --from-date 2026-11-01 --to-date 2026-11-30 \
  --reprocess-behavior failed --max-active-runs 1
```
