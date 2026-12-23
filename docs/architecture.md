# Architecture and decisions

```mermaid
flowchart LR
  GEN["generator/"] --> RAW[("raw schema")]
  RAW -->|"asset raw_orders"| AF["Airflow 3<br/>dbt_marts DAG"]
  subgraph dbt["transform/"]
    SRC["sources<br/>freshness"] --> STG["staging<br/>5 views"]
    SRC --> SNP["snapshots<br/>2, SCD2"]
    STG --> INT["intermediate<br/>6 models"]
    SNP --> INT
    INT --> MRT["marts<br/>7 models, contracts"]
  end
  AF --> SRC
  MRT --> OUT["DuckDB, Snowflake,<br/>Databricks or Fabric"]
  MRT --> BI["exposure<br/>BI report"]
```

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

**`customer_key` has a `not_null` constraint.** A `relationships` test ignores nulls, so it
cannot see a fact row that matched no customer.

**A backfill range is ignored on a first build or a full refresh.** Otherwise
`--full-refresh` with a one-month range would replace the whole table with one month.

**Reconciliation uses a number that dbt never calculates with.** The generator bills each
order in Python with its own rounding, and only a test reads that total.

**Raw data reaches the cloud warehouses through a second dbt project.** `loader/` seeds the
generator's CSV export. Every target then has the same rows, so the totals can be compared to
the cent, and in `transform/` the raw tables remain sources.

**Exchange rates are constant.** Reports use one planning rate per currency, so a rate move
never looks like a sales change. Daily rates would need a dated seed and a join on date.

## Limits

- Snapshots see the state at run time. Two address changes between runs become one.
- If a customer change is loaded after the orders it applies to, those orders keep the older
  version until a backfill or full refresh reaches them.
- A line that is deleted from the source stays in the fact. The feed is append-only, so this
  source does not delete lines.
