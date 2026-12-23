"""Compile the project for every cloud target without a connection and parse the result.

    uv run --project envs/v1-fabric python scripts/check_dialects.py

Two parsers read each compiled model, snapshot and data test: SQLFluff, which knows each
dialect's grammar and reserved words, and sqlglot. This finds dialect mistakes before a
trial account does. It does not run anything: types, permissions and the DDL and MERGE
statements that dbt writes around a model still need a real build.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from functools import cache
from pathlib import Path

import sqlglot
from sqlfluff.core import FluffConfig, Linter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.build import DEFAULT_ENGINE, TRANSFORM, dbt_path, engine_env  # noqa: E402

DIALECTS = {"snowflake": ("snowflake", "snowflake"), "databricks": ("databricks", "databricks"),
            "fabric": ("tsql", "fabric")}  # target -> (SQLFluff, sqlglot)
PLACEHOLDERS = {
    "SNOWFLAKE_ACCOUNT": "offline", "SNOWFLAKE_USER": "offline",
    "DATABRICKS_HOST": "offline.invalid", "DATABRICKS_HTTP_PATH": "/sql/1.0/warehouses/offline",
    "DATABRICKS_TOKEN": "offline", "FABRIC_HOST": "offline.invalid", "FABRIC_TENANT_ID": "offline",
    "FABRIC_CLIENT_ID": "offline", "FABRIC_CLIENT_SECRET": "offline",
}
# The checker must reject these, or a clean result means nothing.
MUST_FAIL = {
    "snowflake": "select a, from from t",
    "databricks": "select a from t where",
    "fabric": "select a from t where",
}
# Parsers let these through in T-SQL: `from t qualify` reads as a table alias, for example.
NOT_IN_TSQL = {
    r"\bqualify\b": "select a from t qualify row_number() over (order by a) = 1",
    r"\blimit\s+\d": "select a from t limit 10",
    r"::": "select a::date from t",
    r"\|\|": "select a || b from t",
    r"\b(true|false)\b": "select a from t where a = true",
    r"\bextract\s*\(": "select extract(year from a) from t",
    r"\binterval\b": "select a + interval 1 day from t",
    r"\bnulls\s+(first|last)\b": "select row_number() over (order by a nulls last) from t",
    r"\busing\s*\(": "select a from t inner join u using (a)",
}


# Extra files for a temporary copy of the project. The real build never sees them.
EXTRA_FILES = {
    # With --no-introspect, dbt v2 withholds the connection from its own Databricks dateadd and
    # datediff macros, which ask for the compute type and stop.
    "databricks": {"macros/offline_stubs.sql": """
{% macro databricks__dateadd(datepart, interval, from_date_or_timestamp) %}
    dateadd({{ datepart }}, {{ interval }}, {{ from_date_or_timestamp }}){% endmacro %}
{% macro databricks__datediff(first_date, second_date, datepart) %}
    datediff({{ datepart }}, {{ first_date }}, {{ second_date }}){% endmacro %}
"""},
    # `compile` stops at the snapshot's select. This also renders the SQL that finds deleted
    # rows, because the project overrides that part.
    "fabric": {"macros/offline_stubs.sql": """
{% macro get_column_schema_from_query(select_sql) %}{{ return([{'column': 'customer_id'}]) }}{% endmacro %}
{% macro get_columns_in_query(select_sql) %}{{ return(['customer_id']) }}{% endmacro %}
{% macro get_columns_in_relation(relation) %}{{ return([{'name': 'customer_id'}]) }}{% endmacro %}
""", "analyses/snapshot_with_deletes.sql": """
{# What dbt's timestamp strategy returns. It reads a snapshot's config, which an analysis lacks. #}
{% set strategy = {
    'unique_key': 'customer_id', 'updated_at': 'updated_at', 'scd_id': 'customer_id', 'hard_deletes': 'new_record',
    'row_changed': '(snapshotted_data.dbt_valid_from < source_data.updated_at)'} %}
{{ snapshot_staging_table(strategy, source('shop', 'customers'), ref('snap_customers')) }}
"""},
}


def compile_target(target: str, folder: Path) -> tuple[str, Path, str]:
    engine, out, project = DEFAULT_ENGINE.get(target, "v2"), folder / target, TRANSFORM
    if target in EXTRA_FILES:
        project = folder / f"{target}-project"
        shutil.copytree(TRANSFORM, project, ignore=shutil.ignore_patterns("target*", "logs"))
        for name, text in EXTRA_FILES[target].items():
            (project / name).parent.mkdir(exist_ok=True)
            (project / name).write_text(text, encoding="utf-8")
    command = [dbt_path(engine), "compile", "--target", target, "--target-path", str(out),
               "--log-path", str(out / "logs"), "--no-introspect", "--vars", "{assume_incremental: true}"]
    command += ["--no-populate-cache", "--threads", "1"] if engine == "v1-fabric" else ["--static-analysis", "off"]
    run = subprocess.run(command, cwd=project, env={**engine_env(engine, target), **PLACEHOLDERS},
                         capture_output=True, text=True, encoding="utf-8", check=False)
    return target, out, "" if run.returncode == 0 else (run.stdout + run.stderr)[-3000:]


@cache
def linter(dialect: str) -> Linter:
    return Linter(config=FluffConfig(overrides={
        "dialect": dialect, "templater": "raw", "large_file_skip_byte_limit": 0}))


def problems(target: str, sql: str) -> list[str]:
    fluff, glot = DIALECTS[target]
    parsed = linter(fluff).parse_string(sql)
    found = [f"SQLFluff: {v.desc()[:160]}" for v in parsed.violations]
    try:
        sqlglot.parse(sql, read=glot)
    except sqlglot.errors.SqlglotError as error:
        found.append(f"sqlglot: {str(error)[:160]}")
    if target == "fabric":
        code = re.sub(r"'(?:[^']|'')*'|--[^\n]*|/\*.*?\*/", " ", sql, flags=re.DOTALL)
        found += [f"not in T-SQL: {m.group()}" for rule in NOT_IN_TSQL if (m := re.search(rule, code, re.IGNORECASE))]
    return found


def fabric_faults(out: Path) -> list[str]:
    """Two gaps in dbt-fabric that parse without an error and fail on a real build."""
    nodes = json.loads((out / "manifest.json").read_text(encoding="utf-8"))["nodes"].values()
    found = [f"fabric {n['name']}: dbt-fabric cannot persist docs" for n in nodes
             if any((n["config"].get("persist_docs") or {}).values())]
    [snapshot] = out.rglob("compiled/**/snapshot_with_deletes.sql")
    sql = snapshot.read_text(encoding="utf-8")
    if re.search(r"snapshotted_data\.dbt_scd_id,\s*'True' as dbt_is_deleted", sql):
        found.append("fabric snapshots: the closing row of a deleted record reuses an id, so it is never inserted")
    if "or snapshotted_data.dbt_is_deleted = 'True'" not in sql:
        found.append("fabric snapshots: a deleted record that returns would have two open versions")
    return found


def check_file(job: tuple[str, Path]) -> tuple[str, str, list[str]]:
    target, path = job
    return target, path.name, problems(target, path.read_text(encoding="utf-8"))


def main() -> None:
    for target, sql in [*MUST_FAIL.items(), *(("fabric", bad) for bad in NOT_IN_TSQL.values())]:
        if not problems(target, sql):
            sys.exit(f"The {target} check accepted invalid SQL: {sql}")

    failed, counts = False, dict.fromkeys(DIALECTS, 0)
    with tempfile.TemporaryDirectory() as folder:
        jobs = []
        with ThreadPoolExecutor(len(DIALECTS)) as pool:
            for target, out, error in pool.map(lambda t: compile_target(t, Path(folder)), DIALECTS):
                if error:
                    print(f"{target}: compile failed\n{error}")
                    failed = True
                elif target == "fabric" and (faults := fabric_faults(out)):
                    print("\n".join(faults))
                    failed = True
                jobs += [(target, path) for path in sorted((out / "compiled").rglob("*.sql"))]
        with ProcessPoolExecutor(min(3, os.cpu_count() or 1)) as pool:
            for target, name, found in pool.map(check_file, jobs, chunksize=8):
                counts[target] += 1
                for line in found:
                    failed = True
                    print(f"{target} {name}: {line}")
    for target, count in counts.items():
        print(f"{target}: parsed {count} compiled files")
    # 18 models, 2 snapshots and 51 data tests is the least that must be there.
    if failed or min(counts.values()) < 71:
        sys.exit(1)


if __name__ == "__main__":
    main()
