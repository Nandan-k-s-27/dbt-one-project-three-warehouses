# Portability

The same models, tests and snapshots are used for every target. Four macros hold every
dialect difference in project SQL, and CI fails if dialect syntax appears anywhere else
(`scripts/check_manifest.py`).

| Macro in `macros/portable/` | Why it exists |
|---|---|
| `bool_literal` | T-SQL stores `bit` and has no `true` or `false` |
| `date_part` | T-SQL has `datepart()` and no `extract()` |
| `snapshot_get_time` | On DuckDB, dbt stamps a deleted row with local time while sources are in UTC |
| `snapshot_staging_table` | dbt-fabric 1.12.0 never inserts the closing row of a deleted record. This uses dbt's own version |

Column **type names** in contracts also differ. A YAML file cannot call a macro, so
`models/marts/_marts.yml` defines string, timestamp and boolean once, as anchors.

## What is written differently because of T-SQL

| Avoided | Used |
|---|---|
| `qualify` | `row_number()` in a CTE and a filter |
| `x::date` | `cast(x as date)` |
| `where is_current` | `where is_current = {{ bool_literal(true) }}` |
| Recursive or generated date series | Cross join of digits |
| Built-in weekday number | Days since Monday 1 January 1900, modulo 7 |
| `amount * pct / 100` | `amount * pct * 0.01`, because DuckDB returns a double from decimal division |

## How each target was checked

| Check | DuckDB, v2 | DuckDB, v1.12 | Snowflake | Databricks | Fabric |
|---|---|---|---|---|---|
| Built, with all tests | yes | yes | **not yet** | **not yet** | **not yet** |
| Every compiled file parses in the dialect | – | – | yes | yes | yes |

The offline check (`scripts/check_dialects.py`) compiles 18 models, 2 snapshots and 51 data
tests per target and parses them. For Fabric it also checks the
snapshot SQL for deleted rows, and that `persist_docs` is off, because dbt-fabric stops the
build when it is on. It cannot check types, permissions, or the DDL and `merge`
that dbt writes around a model. Only a build on a real account does that. On Databricks the
check replaces dbt's own `dateadd` and `datediff` macros, which refuse to compile offline.

## Engine differences found while building

| Found | dbt v2.0.20 | dbt v1.12.8 | What the project does |
|---|---|---|---|
| Unit test with a wrong timestamp | **Passes.** Timestamps print as `[unsupported]` and count as equal | Fails, correctly | Checks the rule through a boolean column |
| `settings: {TimeZone: UTC}` in a DuckDB profile | Ignored | Applied | Overrides `snapshot_get_time` |
| Test that reads a `private` model without a group | Allowed | Refused | Gives tests the group |
| `dbt_project_evaluator` 2.x | Runs as native checks | Refuses to load the project | `build.py` sets `DBT_VERSION_CHECK=false` for v1.12 |
| Status of a failed unit test | `error` | `fail` | The test harness reads the message |

`dbt-fabric` 1.12 connects through `mssql-python`, so ODBC Driver 18 is not needed.
