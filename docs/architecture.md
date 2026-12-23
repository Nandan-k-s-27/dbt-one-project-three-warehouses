# Architecture and decisions

```mermaid
flowchart LR
  GEN["generator/"] --> RAW[("raw schema")]
  RAW -->|"asset raw_orders"| AF["Airflow 3<br/>dbt_marts DAG"]
  RAW --> SRC
  subgraph dbt["transform/"]
    SRC["sources"] --> STG["staging<br/>5 views"]
    SRC --> SNP["snapshots<br/>2, SCD2"]
    STG --> INT["intermediate<br/>6 models"]
    SNP --> INT
    INT --> MRT["marts<br/>7 models, contracts"]
  end
  AF --> STG
  AF --> SNP
  MRT --> OUT["DuckDB, Snowflake,<br/>Databricks or Fabric"]
  MRT --> BI["exposure<br/>BI report"]
```

`scripts/build.py` checks source freshness before it builds. The Airflow DAG does not: it
starts because new data landed.

The Airflow image is a demo on DuckDB. To run it against Snowflake or Databricks, set
`DBT_TARGET` and the credentials, remove `shop_load_raw` and let your own loader update the
`raw_orders` asset. The image has no v1.12 engine, so it cannot run Fabric.

## Decisions

**The incremental watermark is load time.** The usual pattern reads rows where `updated_at`
is within three days of the newest row. An order that happened nine days ago and landed a
minute ago is outside that window and is lost for good. The facts filter on `loaded_at`
instead, with a 72-hour overlap. `tests/test_history.py` sends orders that are 5 to 9 days
old and checks that they arrive.

**Cancelled lines stay in the fact with a net amount of 0.** `merge` updates and inserts but
never deletes. If cancelled orders were filtered out, an order that was cancelled after its
first load would keep its old revenue. `gross_amount` still shows what was ordered.

**The first version of a customer starts in 1900.** A snapshot knows nothing before its first
run. Without this rule, every order older than the project would match no customer version.
`is_backdated` marks those rows.

**An order without a customer version gets the key `unknown`.** A customer who was deleted
before the first snapshot has no version at all, but the shop still earned the money. A
`relationships` test ignores nulls, so a null key would go unnoticed. `assert_customers_are_known`
warns about these rows.

**A backfill also reads what a normal run reads.** It writes rows with a new load time, which
moves the watermark. After an outage longer than 72 hours, the next run would then skip
deliveries that nobody had read.

**A backfill range is ignored on a first build or a full refresh.** Otherwise
`--full-refresh` with a one-month range would replace the whole table with one month.

**Reconciliation uses a number that dbt never calculates with.** The generator bills each
order in Python with its own rounding, and only a test reads that total.

**Raw data reaches the cloud warehouses through a second dbt project.** `loader/` seeds the
generator's CSV export. Every target then has the same rows, so the totals can be compared to
the cent, and in `transform/` the raw tables remain sources.

**Exchange rates are constant.** Reports use one planning rate per currency, so a rate move
never looks like a sales change. A new planning rate needs a full refresh of both facts, and
`assert_one_exchange_rate` fails until that is done. Daily rates would need a dated seed and a
join on date.

## Limits

- Snapshots see the state at run time. Two address changes between runs become one.
- If a customer change is loaded after the orders it applies to, those orders keep the older
  version until a backfill or full refresh reaches them.
- A row that vanishes from the source for one run and returns with its old `updated_at` breaks
  its snapshot history, and `no_overlapping_periods` stops the build.
- The staging views for customers and products are not used by the marts, which read the
  snapshots. They keep the raw tables tested.
- A line that is deleted from the source stays in the fact. The feed is append-only, so this
  source does not delete lines.
