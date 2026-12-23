# Runbook

## Connect a cloud target

Copy `.env.example` to `.env`, fill it in, then:

```bash
uv run --project envs/v2 python -m generator.shop init      # skip it if warehouse/shop.duckdb exists
uv run --project envs/v2 python -m generator.shop export
uv run --project envs/v2 python scripts/build.py --target duckdb
uv run --env-file .env --project envs/v2 python scripts/build.py --target snowflake --load-raw
```

Each build prints a line that starts with `TOTALS` near the end. The two lines must be equal.

`--load-raw` replaces the tables in the schema `raw`. If you start again from a new DuckDB file,
also drop the `analytics` schemas on the target, because snapshots and facts keep old rows.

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

**Fabric**: create a workspace for this project only, with a warehouse named `shop`, and add the
service principal as Contributor. That role can change every warehouse in the workspace.
Install the second environment first: `uv sync --locked --project envs/v1-fabric`. Pause the
capacity after the session if you pay for one.

**Nightly builds**: in GitHub, create the environments `snowflake`, `databricks` and `fabric`.
Store each target's credentials from `.env.example` in its own environment. Snowflake is the
exception: `SNOWFLAKE_PRIVATE_KEY` holds the text of the key, not a path. Then set the repository
variable `SNOWFLAKE_ENABLED`, `DATABRICKS_ENABLED` or `FABRIC_ENABLED` to `true`.

The job replaces raw tables with generated rows, so it never uses the database `shop`. Create a
database, catalog or warehouse named `shop_ci` with the same grants. For another name, set
`SNOWFLAKE_CI_DATABASE`, `DATABRICKS_CI_CATALOG` or `FABRIC_CI_WAREHOUSE`.

## When something fails

| Symptom | Do this |
|---|---|
| `assert_revenue_reconciles` fails | Open the stored rows in `<schema>_test_failures`. If only the mart side is empty, a day is missing: backfill it |
| Freshness error | The loader stopped. Check `shop_load_raw` before running dbt again |
| `assert_customers_are_known` warns | Orders name a customer that no snapshot has seen. Nothing to do if the customer was deleted before the first build. Otherwise load customers before orders, then backfill |
| `assert_one_exchange_rate` fails | A planning rate changed. Run `scripts/build.py -- --full-refresh` once |
| `already holds data` from `init` | Run `batch` for more data, or delete the DuckDB file to start again |
| A contract error | A column type changed. Agree on it with whoever reads the mart, then edit the contract |
| `customer_key` looks out of date | Run a backfill for the affected dates |
| DuckDB file is locked | Another process has it open. DuckDB allows one writer |
| You changed an `env_var` or a tag | `state:modified` does not see it. Run a full build |

## Backfill

```bash
# without Airflow
cd transform
uv run --project ../envs/v2 dbt snapshot --target duckdb   # new customers first
uv run --project ../envs/v2 dbt run --target duckdb --select fct_order_lines+ fct_payments --vars '{backfill_start: "2026-11-01", backfill_end: "2026-11-30"}'

# with Airflow, one run per day
docker compose -f airflow/docker-compose.yml exec airflow airflow backfill create --dag-id dbt_marts_daily --from-date 2026-11-01 --to-date 2026-11-30 --reprocess-behavior completed --max-active-runs 1
```

Unpause `dbt_marts_daily` first. `completed` reruns dates that succeeded before.
