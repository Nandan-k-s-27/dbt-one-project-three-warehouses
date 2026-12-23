# One dbt Project, Three Warehouses

One dbt project that builds the same marts on Snowflake, Databricks and Microsoft Fabric,
with DuckDB for local work and CI. Airflow 3 runs it when raw data arrives, not at a fixed hour.

> **Status.** Built and tested on DuckDB with dbt v2.0.20 and dbt v1.12.8. For Snowflake,
> Databricks and Fabric, every model and test compiles and parses in that dialect, but
> **no build has run on a real account yet**. See [portability](docs/portability.md).

## The problem

SQL written for one warehouse rarely runs on another, and nobody finds out until migration
day. This project keeps every difference in SQL syntax in **four small macros** and lets CI refuse
dialect syntax in any other SQL file. Type names and materializations are set in YAML.

## What is inside

| | |
|---|---|
| Models | 18: five staging, six intermediate, seven marts with enforced contracts |
| History | Two SCD2 snapshots. A deleted customer gets a closing row |
| Tests | 62: 51 data tests, 8 unit tests, 3 freshness checks |
| CI | A pull request rebuilds changed models and what depends on them, in a throwaway schema |
| Airflow | Asset-scheduled DAG, a deadline alert, and a date-partitioned DAG for backfills |
| Governance | PII tags, private staging, and 27 layering and documentation rules that stop a build |

The [architecture page](docs/architecture.md) has the diagram and the reasons behind the design.

## Run it

You need [uv](https://docs.astral.sh/uv/) and nothing else.

```bash
uv sync --locked --project envs/v2
uv run --project envs/v2 python -m generator.shop init      # opening data
uv run --project envs/v2 python scripts/build.py            # freshness, build, 59 tests

uv run --project envs/v2 python -m generator.shop batch     # updates, deletes, late rows
uv run --project envs/v2 python scripts/build.py
```

`init` runs once per DuckDB file. To start again, delete `warehouse/shop.duckdb`.

For another warehouse, copy `.env.example` to `.env` and fill it in. Then export the raw rows and
load them:

```bash
uv run --project envs/v2 python -m generator.shop export
uv run --env-file .env --project envs/v2 python scripts/build.py --target snowflake --load-raw
```

The target can also be `databricks` or `fabric`. `build.py` picks the engine: dbt v2 has no
Fabric adapter, so Fabric uses v1.12 from its own environment. The
[runbook](docs/runbook.md) has the setup for each warehouse.

For Airflow on DuckDB, run `docker compose -f airflow/docker-compose.yml up --build` and open
<http://localhost:8080>. Unpause `shop_load_raw` and `dbt_marts`, then trigger `shop_load_raw`.

## Every test has failed once

A test that has never failed proves nothing. `tests/test_tests_can_fail.py` plants a fault for
each of the 62 tests and requires that test to report it. This found a unit test that could not
fail: dbt v2.0.20 treats any two timestamps as equal when it compares unit test rows. The rule
is now checked through a boolean column.

The rest of the suite covers what a green build does not show:

- late orders, corrections and cancellations after the first load
- an incremental build equals a full refresh, row for row
- a backfill repairs its own dates, and one after an outage loses no deliveries
- the first build works when customers were deleted before it
- a pull request changes nothing in the production schema

```bash
uv run --project envs/v2 pytest
```

## Measured

Windows laptop, 8 GB of memory, 7,400 order lines, 23 December 2026.

| | DuckDB | Snowflake | Databricks | Fabric |
|---|---|---|---|---|
| Full build | 9 to 16 s | not run | not run | not run |
| Tests passing | 62 of 62 | not run | not run | not run |
| Compiled files that parse in the dialect | – | 71 of 71 | 71 of 71 | 72 of 72 |
| Models rebuilt after editing `stg_shop__payments` | 3 of 18 | | | |

Dialect macros needed: 4.

## What I would change next

- Build on the three trial accounts and fill in the table above.
- Replace the Snowflake key pair with workload identity federation.
- Send late-run alerts to a channel. Today the callback writes a log line.

This project follows
[snowflake-dbt-airflow-revenue-stack](https://github.com/Nandan-k-s-27/snowflake-dbt-airflow-revenue-stack),
which covers one warehouse and a clock schedule.
