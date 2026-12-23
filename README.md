# One dbt Project, Three Warehouses

[![checks](https://github.com/Nandan-k-s-27/dbt-one-project-three-warehouses/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/Nandan-k-s-27/dbt-one-project-three-warehouses/actions/workflows/checks.yml)
[![deploy](https://github.com/Nandan-k-s-27/dbt-one-project-three-warehouses/actions/workflows/deploy.yml/badge.svg?branch=main)](https://github.com/Nandan-k-s-27/dbt-one-project-three-warehouses/actions/workflows/deploy.yml)

One dbt project that builds the same marts on Snowflake, Databricks and Microsoft Fabric,
with DuckDB for local work and CI. Airflow 3 runs it when raw data arrives, not at a fixed hour.

> **Status.** Built and tested on DuckDB with dbt v2.0.20 and dbt v1.12.8. For Snowflake,
> Databricks and Fabric, every model and test compiles and parses in that dialect, but
> **no build has run on a real account yet**. See [portability](docs/portability.md).

## Contents

1. [The problem](#the-problem)
2. [Features at a glance](#features-at-a-glance)
3. [How it works](#how-it-works)
4. [Quick start](#quick-start)
5. [Source data and the generator](#source-data-and-the-generator)
6. [Models](#models)
7. [Business rules](#business-rules)
8. [History: snapshots](#history-snapshots)
9. [Incremental loads and backfills](#incremental-loads-and-backfills)
10. [Portability](#portability)
11. [Tests](#tests)
12. [Governance](#governance)
13. [Airflow](#airflow)
14. [CI/CD](#cicd)
15. [Running on a cloud warehouse](#running-on-a-cloud-warehouse)
16. [Configuration](#configuration)
17. [Command reference](#command-reference)
18. [Repository layout](#repository-layout)
19. [Measured](#measured)
20. [Known limits](#known-limits)
21. [What I would change next](#what-i-would-change-next)

## The problem

SQL written for one warehouse rarely runs on another, and nobody finds out until migration
day. This project keeps every difference in SQL syntax in **four small macros** and lets CI refuse
dialect syntax in any other SQL file. Type names and materializations are set in YAML.

The example business is a small online shop. It has customers, products, orders, order lines and
payments, and it sells in three currencies. The marts answer questions such as:

- How much did we earn per day, in one currency?
- What did this customer look like when they placed the order?
- How many customers come back in the months after their first order?
- Which payments were late, failed or refunded?

## Features at a glance

| Area | What the project has |
|---|---|
| Targets | DuckDB, Snowflake, Databricks and Microsoft Fabric from the same models |
| Engines | dbt v2.0.20 for most targets, dbt v1.12.8 for Fabric. `build.py` picks the right one |
| Models | 18: five staging, six intermediate, seven marts with enforced contracts |
| History | Two SCD2 snapshots. A deleted customer gets a closing row |
| Incremental facts | `merge` on a load-time watermark with a 72-hour overlap, and backfills by date range |
| Tests | 62: 51 data tests, 8 unit tests, 3 freshness checks |
| Proof that tests work | A planted fault for each of the 62 tests |
| Reconciliation | Revenue and payments are compared with the raw feed on every build |
| Governance | PII tags, access levels, data contracts, and 27 layering and documentation rules that stop a build |
| Raw data | A seeded generator that produces duplicates, corrections, deletes, late rows and dirty text |
| Orchestration | Airflow 3 and Cosmos: an asset-scheduled DAG, a deadline alert and a DAG for backfills |
| CI | A pull request rebuilds only changed models and what depends on them, in a throwaway schema |
| Offline dialect check | Two parsers read all compiled SQL for each cloud warehouse, with no account needed |
| Nightly cloud builds | One job per warehouse. Its totals must equal DuckDB. Off until you add credentials |
| Docs site | dbt docs, built on every push and published to GitHub Pages when you turn it on |

## How it works

```mermaid
flowchart LR
  GEN["generator/"] --> RAW[("raw schema")]
  GEN -.->|"CSV export"| LOAD["loader/<br/>dbt seeds"]
  LOAD -.->|"cloud targets only"| RAW
  RAW -->|"asset raw_orders"| AF["Airflow 3<br/>dbt_marts DAG"]
  RAW --> SRC
  subgraph dbt["transform/"]
    SRC["sources"] --> STG["staging<br/>5 views"]
    SRC --> SNP["snapshots<br/>2, SCD2"]
    STG --> INT["intermediate<br/>6 models"]
    SNP --> INT
    SEED["exchange_rates<br/>seed"] --> INT
    INT --> MRT["marts<br/>7 models, contracts"]
  end
  AF --> STG
  AF --> SNP
  MRT --> BI["exposure<br/>BI report"]
```

1. **Raw data lands** in the schema `raw`. On DuckDB the generator writes it directly. On a cloud
   warehouse, `loader/` seeds a CSV export of the same rows, so every target starts equal.
2. **Staging** cleans types and text, and keeps the newest version of each repeated row.
3. **Snapshots** record every version of a customer and a product.
4. **Intermediate** models hold the business rules: discounts, currency, lateness and cohorts.
5. **Marts** are the tables that people read. Their columns and types are fixed by contracts.
6. **Tests** run in the same build. If a test fails, the models after it are skipped.

The [architecture page](docs/architecture.md) explains the reason behind each design decision.

### Technology

| Tool | Version | Used for |
|---|---|---|
| dbt | 2.0.20 | DuckDB, Snowflake, Databricks |
| dbt-core, dbt-fabric | 1.12.8, 1.12.0 | Fabric, because dbt v2 has no Fabric adapter |
| DuckDB | 1.5.6 | Local warehouse and CI |
| dbt_utils, dbt_project_evaluator | 1.4.2, 2.0.3 | Generic tests and governance rules |
| Airflow, Astronomer Cosmos | 3.4.1, 1.16.1 | Orchestration, one task per dbt node |
| SQLFluff, sqlglot | 4.6.1, 30.41.0 | The offline dialect check |
| uv | 0.14.0 in CI | Locked Python environments |

There are three separate Python environments in `envs/`, because dbt v1, dbt v2 and Airflow
cannot share their dependencies. Each has a lock file.

## Quick start

You need [uv](https://docs.astral.sh/uv/) and nothing else.

```bash
git clone https://github.com/Nandan-k-s-27/dbt-one-project-three-warehouses.git
cd dbt-one-project-three-warehouses

uv sync --locked --project envs/v2
uv run --project envs/v2 python -m generator.shop init      # opening data
uv run --project envs/v2 python scripts/build.py            # freshness, build, 59 tests

uv run --project envs/v2 python -m generator.shop batch     # updates, deletes, late rows
uv run --project envs/v2 python scripts/build.py            # an incremental build
```

`init` runs once per DuckDB file. To start again, delete `warehouse/shop.duckdb`.

Each build prints a line like this near the end:

```text
TOTALS lines=7400 orders=2997 net_revenue_inr=45991384.77
```

### Look at the results

The DuckDB file is `warehouse/shop.duckdb`. dbt creates these schemas in it:

| Schema | Content |
|---|---|
| `raw` | Source tables, written by the generator |
| `analytics` | Staging, intermediate and mart models |
| `analytics_reference` | The exchange rate seed |
| `analytics_snapshots` | Customer and product history |
| `analytics_test_failures` | The rows behind each failed data test |

Open the file with any DuckDB client and try these queries:

```sql
-- Net revenue per month in INR
select d.month_start, sum(r.net_revenue_inr) as net_revenue_inr
from analytics.fct_daily_revenue as r
inner join analytics.dim_dates as d on r.order_date = d.date_day
group by d.month_start
order by d.month_start;

-- Revenue by the city the customer lived in when they ordered
select c.city, sum(f.net_amount_inr) as net_revenue_inr
from analytics.fct_order_lines as f
inner join analytics.dim_customers as c on f.customer_key = c.customer_key
group by c.city
order by net_revenue_inr desc;

-- Retention by cohort
select cohort_month, months_since_first, cohort_size, retention_rate
from analytics.mart_customer_retention
order by cohort_month, months_since_first;
```

## Source data and the generator

`generator/shop.py` stands in for a real source system. It writes five tables, and it copies the
habits of real feeds:

| Raw table | How it arrives |
|---|---|
| `customers` | Replicated in place, one row per living customer. A delete removes the row |
| `products` | Replicated in place, one row per product |
| `orders` | Replicated in place, one row per order. `amount` is what the shop billed |
| `order_items` | Append-only, delivered at least once. Holds repeated and corrected lines |
| `payments` | Append-only, delivered at least once |

A sixth table, `raw.batch_log`, records what each run did.

| Command | What it does |
|---|---|
| `init` | Writes 60 products, 400 customers and about 3,000 orders over 240 days, plus 60 repeated rows |
| `batch` | Applies one round of changes, listed below |
| `load` | Runs `init` on an empty database and `batch` on any other. Airflow uses it |
| `export` | Writes one CSV file per table to `loader/seeds/` for the cloud warehouses |

Each `batch` contains the cases that usually break a pipeline:

- 5 customers move to another city, 2 are deleted and 5 are new
- 3 products get a 10 percent higher price
- 4 orders are corrected: one line gets a higher quantity and the order total changes
- up to 3 orders are cancelled after they were loaded
- 40 new orders arrive, and 8 more that are 5 to 9 days old
- 10 order lines and 5 payments are delivered a second time

Other rows are dirty from the start: cities with spaces or no value, order statuses in lower case,
missing discounts, and discounts above the allowed limit.

The same `--seed` and `--as-of` always give the same rows. Other options are `--db`, `--days`,
`--customers` and `--orders`. All names and email addresses are generated, such as `Customer 7`.

## Models

### Staging: 5 views, private

One model per raw table. They set types, trim text and fix letter case.

| Model | One row per | Notes |
|---|---|---|
| `stg_shop__customers` | customer | Lower-case email. An empty city becomes `Unknown` |
| `stg_shop__products` | product | |
| `stg_shop__orders` | order | Adds `order_date` |
| `stg_shop__order_items` | order line | Keeps the newest version of each line |
| `stg_shop__payments` | payment | Keeps the newest version of each payment |

### Intermediate: 6 models, private

Views on most targets. On Fabric they are tables, because a view on a view on a view is slow there.

| Model | One row per | What it adds |
|---|---|---|
| `int_customers_versioned` | customer version | Usable validity periods, `is_current`, `is_deleted` |
| `int_products_versioned` | product version | The previous price |
| `int_orders_converted` | order | The exchange rate and `is_cancelled` |
| `int_order_lines_priced` | order line | Discount rule, gross and net amounts, INR amount |
| `int_payments_classified` | payment | Sign, INR amount and `is_late` |
| `int_customer_orders_sequenced` | order that was not cancelled | The customer's first month and the months since then |

### Marts: 7 tables with enforced contracts

| Model | Grain | Access | Main columns |
|---|---|---|---|
| `dim_customers` | customer version | protected | `customer_key`, city, segment, `valid_from`, `valid_to`, `is_current`, `is_deleted` |
| `dim_products` | product | public | Current price, previous price, `times_changed`, `is_deleted` |
| `dim_dates` | calendar day, 2024 to 2030 | public | Year, quarter, month, ISO weekday, weekend flag |
| `fct_order_lines` | order line | protected | `customer_key`, quantity, discount, gross, net and INR amounts. Incremental |
| `fct_payments` | payment or refund attempt | protected | `customer_key`, status, `is_late`, settled amounts. Incremental |
| `fct_daily_revenue` | order date | public | Orders, cancelled orders, units, net revenue in INR |
| `mart_customer_retention` | cohort month and month since the first order, up to 6 | public | Cohort size, active customers, retention rate |

The exposure `revenue_and_retention_report` describes a BI report that reads public marts only.

## Business rules

| Rule | Detail |
|---|---|
| Discount | A missing or negative discount counts as 0. The limit is 40 percent |
| Net amount | `quantity * unit_price * (100 - discount) * 0.01`, rounded to 2 decimals |
| Cancelled order | The line stays with a net amount of 0. The gross amount still shows what was ordered |
| Currency | INR, USD and EUR. One planning rate per currency: 1, 85 and 92.5 INR |
| INR amount | The rounded net amount times the rate, rounded again |
| Settled amount | A settled sale is positive and a settled refund is negative. A failed payment is 0 |
| Late payment | A sale that settled more than 7 days after the order date |
| Cohort | The month of the customer's first order that was not cancelled |
| Retention | Active customers in a month divided by the cohort size. The newest month is month to date |

**Example.** A customer who pays in EUR buys one item for 9.99 with a 5 percent discount. That is
9.4905, billed as 9.49. In INR it is 9.49 × 92.5 = 877.825, stored as 877.83.

Reports use constant exchange rates, so a rate move never looks like a sales change. After you
edit a rate, run a full refresh. The test `assert_one_exchange_rate` fails until you do.

## History: snapshots

`snap_customers` and `snap_products` keep every version of a row (SCD type 2). They use dbt's
`timestamp` strategy on `updated_at`.

- **A change** closes the old version and opens a new one.
- **A delete** closes the old version and adds a row with `dbt_is_deleted = 'True'`, so the
  customer does not vanish.
- **Facts join on time.** An order gets the `customer_key` of the version that was valid when the
  order was placed. Later moves do not change old sales.
- **The first version starts in 1900.** A snapshot knows nothing before its first run. Without
  this rule, older orders would match no customer.
- **An unknown customer gets the key `unknown`.** This happens when a customer was deleted before
  the first snapshot. The revenue is kept, and `assert_customers_are_known` gives a warning.

## Incremental loads and backfills

`fct_order_lines` and `fct_payments` use `merge`, so a second run updates rows and does not
duplicate them.

**The watermark is load time, not event time.** Each run reads everything that was loaded since 72
hours before the newest row in the fact. An order that is nine days old but arrived a minute ago
is still picked up. With the usual three-day window on event time, it would be lost.

**A backfill** rebuilds a range of business dates, both ends included:

```bash
cd transform
uv run --project ../envs/v2 dbt snapshot --target duckdb
uv run --project ../envs/v2 dbt run --target duckdb --select fct_order_lines+ fct_payments --vars '{backfill_start: "2026-11-01", backfill_end: "2026-11-30"}'
```

- It also reads new deliveries, so a backfill after an outage loses nothing.
- If only one of the two dates is set, dbt stops with an error.
- The range is ignored on a first build or a full refresh, which must always read everything.

To rebuild both facts from the start, run
`uv run --project envs/v2 python scripts/build.py -- --full-refresh`. Snapshots are kept.

## Portability

Four macros in `transform/macros/portable/` hold every difference in SQL syntax:

| Macro | Why it exists |
|---|---|
| `bool_literal` | T-SQL has no `true` or `false` |
| `date_part` | T-SQL has `datepart()` and no `extract()` |
| `snapshot_get_time` | On DuckDB, dbt stamps a deleted row with local time while the sources are in UTC |
| `snapshot_staging_table` | dbt-fabric never inserts the closing row of a deleted record |

The rest is plain SQL that all four engines accept. For example, it uses `cast(x as date)` and not
`x::date`, and `row_number()` with a filter and not `qualify`.

Two scripts protect this:

- **`scripts/check_manifest.py`** fails if `::`, `qualify`, `target.type` or `adapter.dispatch`
  appears in the SQL of a model, macro or test outside the `portable` folder.
- **`scripts/check_dialects.py`** compiles the project for each cloud warehouse without a
  connection. SQLFluff and sqlglot then parse every file. The script first proves that it rejects
  invalid SQL. For Fabric it also checks two adapter gaps that a parser cannot see.

This cannot check types, permissions or the `merge` that dbt writes around a model. Only a build
on a real account does that. [Portability](docs/portability.md) has the full list of differences
between the warehouses and between the two dbt engines.

## Tests

### dbt tests: 62

| Kind | Count | What it checks |
|---|---|---|
| `unique` and `not_null` | 20 | The primary keys of staging models, dimensions and facts |
| `relationships` | 8 | Facts and aggregates point to existing customers, products, dates and orders |
| `accepted_values` | 6 | Segment, order status, currency, payment method, kind and status |
| `accepted_range` | 5 | Price, quantity, discount, net amount and retention rate |
| `unique_combination_of_columns` | 2 | The grain of the two aggregate marts |
| `one_current_row`, `no_overlapping_periods` | 4 | Snapshot history has one open version and no overlaps |
| Single SQL tests | 6 | See the next table |
| Unit tests | 8 | Discounts, cancellations, rounding, lateness, refunds, retention, first version, newest version |
| Source freshness | 3 | Customers, orders and payments: a warning after 24 hours and an error after 48 |

| Single SQL test | It fails when |
|---|---|
| `assert_revenue_reconciles` | Net revenue per day and currency differs from what the shop billed |
| `assert_payments_reconcile` | A payment is missing, extra, or not in its newest version |
| `assert_one_exchange_rate` | A fact holds amounts converted at an old rate |
| `assert_refund_not_above_sale` | An order was refunded more than was paid |
| `assert_no_future_orders` | An order is dated after it was loaded |
| `assert_customers_are_known` | An order has no known customer. This is a warning |

A very large order quantity is also only a warning. All other failures stop the build.

**Reconciliation is independent.** The generator bills each order in Python with its own rounding.
No model uses that total, so it is a real second opinion on the SQL.

### Every test has failed once

A test that has never failed proves nothing. `tests/test_tests_can_fail.py` plants a fault for
each of the 62 tests and requires that test to report it. This found a unit test that could not
fail: dbt v2.0.20 treats any two timestamps as equal when it compares unit test rows. The rule
is now checked through a boolean column.

### pytest: 27

These tests run the whole project on temporary DuckDB files and never touch `warehouse/`.

| File | What it proves |
|---|---|
| `test_history.py` | Late orders, corrections, cancellations, moves and deletes give the right result. An incremental build equals a full refresh, row for row. A backfill repairs its own dates |
| `test_recovery.py` | The first build works after a customer was deleted. An empty start and an outage lose no rows |
| `test_slim_ci.py` | A pull request builds only what changed and leaves production alone. Governance rules report violations |
| `test_tests_can_fail.py` | Every dbt test can fail |
| `test_generator.py` | The same seed gives the same rows. The billing rule is right. Commands refuse an unsafe order |

```bash
uv run --project envs/v2 pytest
```

## Governance

- **Contracts.** Every mart has fixed columns and types. A change that breaks one stops the build.
- **Access levels.** Staging and intermediate models are private to the group `shop_analytics`.
  Three marts are protected, and the other four are public.
- **PII.** Name and email columns are tagged `contains_pii`. A public model must not contain a
  tagged column, and a column that looks like PII must be tagged. The tag is a label and does not
  mask data in the warehouse.
- **Grain.** Each mart's description must start with `Grain:`.
- **27 rules from `dbt_project_evaluator`** cover modeling, structure, naming, documentation, tests,
  governance and performance. dbt v2 runs them before each build and stops on a violation.
- **Test count.** CI fails if the number of tests changes without an edit to the expected count.
- **Failed rows are kept.** Data tests store the rows that failed, so you can look at them.

## Airflow

The image in `airflow/` is a demo on DuckDB. You need Docker.

```bash
docker compose -f airflow/docker-compose.yml up --build
```

Open <http://localhost:8080>, unpause `shop_load_raw` and `dbt_marts`, then trigger
`shop_load_raw`.

| DAG | Starts | What it does |
|---|---|---|
| `shop_load_raw` | By hand | Loads the next batch and updates the asset `raw_orders`. Stands in for a real loader |
| `dbt_marts` | When `raw_orders` is updated | Runs snapshots, models and tests, one task per dbt node |
| `dbt_marts_daily` | Midnight UTC, or as a backfill | Rebuilds the facts for one business date |

- **No clock schedule for the marts.** They build when data lands, so they never run too early.
- **Deadline alert.** If `dbt_marts` has not finished 45 minutes after it was queued, a callback
  writes an error to the log. Replace that line to call your own alert channel.
- **Retries.** Each task retries twice, and the wait doubles.
- **One writer.** DuckDB allows one writing process, so the image runs one task at a time.
- **Tests wait for their models.** A test that reads two models runs after both are built.
- **Fast parsing.** The dbt manifest is built into the image, so Airflow does not run dbt to load
  the DAGs.
- **Two environments in one image.** Airflow and dbt do not share dependencies.
- **No login.** The compose file turns it off and opens the port to your machine only.

To use Snowflake or Databricks, set `DBT_TARGET` and the credentials, remove `shop_load_raw`, and
let your own loader update the asset. The image cannot run Fabric, because it has no dbt v1.12.

## CI/CD

| Workflow | Runs on | What it does |
|---|---|---|
| `checks` | Pull requests and pushes to `main` | Tests, lint, dialect check, v1.12 build, Airflow image and DAG check |
| `deploy` | Pushes to `main` | Builds on DuckDB, checks the project rules, saves the result for later pull requests, builds the docs site |
| `nightly-warehouses` | 20:30 UTC each night | Builds on each cloud warehouse that you have enabled |

**Slim CI.** On a pull request, the job `slim-build` downloads the last build of `main`. It then
builds only the changed models and what depends on them, in the schema `ci_pr_<number>`. Unchanged
parents are read from production. The schema is dropped at the end, and the macro that does this
refuses any schema that does not start with `ci_`.

**Nightly builds.** Each target is built twice, before and after a batch of changes, because
`merge` and the snapshot SQL run only the second time. The `TOTALS` lines must equal DuckDB. The
job uses a separate database, `shop_ci`, so it cannot overwrite real data.

**Docs site.** To publish it, set the source of GitHub Pages to GitHub Actions, then set the
repository variable `PAGES_ENABLED` to `true`.

**Safety.** Workflows have read-only permissions by default. Cloud secrets are given only to the
step that needs them. `uv` and all Python packages are pinned.

## Running on a cloud warehouse

1. Prepare the warehouse. The [runbook](docs/runbook.md) has the roles and grants.
2. Copy `.env.example` to `.env` and fill it in. Git ignores `.env` and key files.
3. Export the raw rows and build:

```bash
uv run --project envs/v2 python -m generator.shop export
uv run --env-file .env --project envs/v2 python scripts/build.py --target snowflake --load-raw
```

| Target | Engine | Login | Extra step |
|---|---|---|---|
| `snowflake` | dbt v2 | Key pair of a service user | |
| `databricks` | dbt v2 | Token, on a serverless SQL warehouse | |
| `fabric` | dbt v1.12 | Service principal | `uv sync --locked --project envs/v1-fabric` |

`--load-raw` replaces the tables in the schema `raw` on the target. When the build ends, compare
its `TOTALS` line with the one from DuckDB. They must be equal.

## Configuration

### dbt variables, in `transform/dbt_project.yml`

| Variable | Default | Meaning |
|---|---|---|
| `raw_schema` | `raw` | Schema of the source tables |
| `date_spine_start`, `date_spine_days` | `2024-01-01`, `2557` | Range of `dim_dates`, to the end of 2030 |
| `incremental_lookback_hours` | `72` | Hours of loader history that each run reads again |
| `late_payment_days` | `7` | Days before a payment counts as late |
| `retention_months` | `6` | Months in the retention mart |
| `backfill_start`, `backfill_end` | empty | Date range of a backfill. Set both |
| `assume_incremental` | `false` | Used only by the offline dialect check |

### Environment variables

| Variable | Needed for |
|---|---|
| `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER`, `SNOWFLAKE_PRIVATE_KEY_PATH` | Snowflake |
| `SNOWFLAKE_ROLE`, `SNOWFLAKE_WAREHOUSE`, `SNOWFLAKE_DATABASE` | Snowflake. Optional, with defaults |
| `DATABRICKS_HOST`, `DATABRICKS_HTTP_PATH`, `DATABRICKS_TOKEN` | Databricks |
| `DATABRICKS_CATALOG` | Databricks. Optional, default `shop` |
| `FABRIC_HOST`, `FABRIC_TENANT_ID`, `FABRIC_CLIENT_ID`, `FABRIC_CLIENT_SECRET` | Fabric |
| `FABRIC_WAREHOUSE` | Fabric. Optional, default `shop` |
| `DBT_SCHEMA` | Another schema name on the cloud targets. Default `analytics` |

### GitHub repository variables

| Variable | Effect |
|---|---|
| `PAGES_ENABLED` | Publishes the docs site |
| `SNOWFLAKE_ENABLED`, `DATABRICKS_ENABLED`, `FABRIC_ENABLED` | Turns on the nightly build for that target |
| `SNOWFLAKE_CI_DATABASE`, `DATABRICKS_CI_CATALOG`, `FABRIC_CI_WAREHOUSE` | Another name for the nightly database |

The [runbook](docs/runbook.md) explains where to store the secrets for the nightly builds.

## Command reference

Run these from the root of the repository.

| Task | Command |
|---|---|
| Build and test on DuckDB | `uv run --project envs/v2 python scripts/build.py` |
| Build one model and what depends on it | `uv run --project envs/v2 python scripts/build.py -- --select fct_order_lines+` |
| Rebuild the facts from the start | `uv run --project envs/v2 python scripts/build.py -- --full-refresh` |
| Build on DuckDB with dbt v1.12 | `uv run --project envs/v2 python scripts/build.py --engine v1-fabric` |
| Run all project tests | `uv run --project envs/v2 pytest` |
| Lint Python | `uv run --project envs/v2 ruff check .` |
| Check the project rules after a build | `uv run --project envs/v2 python scripts/check_manifest.py transform/target/v2-duckdb/manifest.json` |
| Check the SQL of the cloud warehouses | `uv run --project envs/v1-fabric python scripts/check_dialects.py` |

To lint the SQL, run `uv run --project ../envs/v2 dbt lint` in `transform/`. The commands that use
dbt v1.12 need `uv sync --locked --project envs/v1-fabric` once.

If something fails, the [runbook](docs/runbook.md#when-something-fails) lists the common symptoms
and what to do.

## Repository layout

```text
.github/workflows/   checks, deploy and nightly-warehouses
airflow/             image, compose file, three DAGs and a DAG check
docs/                architecture, portability and runbook
envs/                three locked Python environments: v2, v1-fabric, airflow
generator/           raw data generator
loader/              small dbt project that seeds raw data to a cloud warehouse
scripts/             build.py, check_dialects.py, check_manifest.py
tests/               pytest suite
transform/           the main dbt project
  macros/            incremental filter, totals, CI clean-up
    portable/        the four dialect macros
  models/            staging, intermediate and marts
  seeds/             exchange rates
  snapshots/         customers and products
  tests/             single SQL tests and two generic tests
```

## Measured

Windows laptop, 8 GB of memory, 7,400 order lines, 23 December 2026.

| | DuckDB | Snowflake | Databricks | Fabric |
|---|---|---|---|---|
| Full build | 9 to 16 s | not run | not run | not run |
| Tests passing | 62 of 62 | not run | not run | not run |
| Compiled files that parse in the dialect | – | 71 of 71 | 71 of 71 | 72 of 72 |
| Models rebuilt after editing `stg_shop__payments` | 3 of 18 | | | |

dbt v2 and dbt v1.12 give the same totals on DuckDB. Dialect macros needed: 4.

## Known limits

- No build has run on Snowflake, Databricks or Fabric yet.
- Snapshots see the state at run time. Two address changes between runs become one.
- If a customer change is loaded after the orders it applies to, those orders keep the older
  version until a backfill or a full refresh.
- If a row vanishes from the source and returns with its old `updated_at`, a snapshot test stops
  the build.
- A line that is deleted from the source stays in the fact. This source does not delete lines.
- Exchange rates are constant. Daily rates would need a dated seed and a join on date.

## What I would change next

- Build on the three trial accounts and fill in the table above.
- Replace the Snowflake key pair with workload identity federation.
- Send late-run alerts to a channel. Today the callback writes a log line.

## More

- [Architecture and decisions](docs/architecture.md)
- [Portability](docs/portability.md)
- [Runbook](docs/runbook.md)

This project follows
[snowflake-dbt-airflow-revenue-stack](https://github.com/Nandan-k-s-27/snowflake-dbt-airflow-revenue-stack),
which covers one warehouse and a clock schedule. Licensed under [Apache 2.0](LICENSE).
