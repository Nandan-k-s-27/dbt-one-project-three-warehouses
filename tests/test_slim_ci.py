"""The pull request flow from .github/workflows/pull_request.yml, run on a copy."""

from __future__ import annotations

import json
import shutil

import pytest
from conftest import ROOT, Warehouse

from scripts import check_manifest

CI = {"DBT_TARGET": "ci", "DBT_SCHEMA": "ci_pr_1"}
SLIM = ["build", "--select", "state:modified+", "--defer", "--state"]


@pytest.fixture(scope="module")
def pull_request(two_runs, tmp_path_factory):
    folder = tmp_path_factory.mktemp("pull_request")
    project = folder / "transform"
    shutil.copytree(ROOT / "transform", project, ignore=shutil.ignore_patterns("target*", "logs"))
    house = Warehouse(folder, project)
    shutil.copy(two_runs.db, house.db)
    house.state = folder / "state"
    house.state.mkdir()
    shutil.copy(two_runs.folder / "target" / "manifest.json", house.state)
    return house


def test_no_change_builds_nothing(pull_request):
    results = pull_request.dbt(*SLIM, str(pull_request.state), **CI)
    # The governance checks read metadata only and always run.
    assert [name for name in results if not name.startswith("check.")] == []


def test_one_staging_change_builds_only_its_descendants(pull_request):
    model = pull_request.project / "models" / "staging" / "shop" / "stg_shop__payments.sql"
    model.write_text(model.read_text(encoding="utf-8").replace("upper(trim(method))", "trim(upper(method))"), encoding="utf-8")
    production = "select table_name from information_schema.tables where table_schema = 'analytics' order by 1"
    before = pull_request.sql(production), pull_request.sql("select count(*), sum(amount) from analytics.fct_payments")

    results = pull_request.dbt(*SLIM, str(pull_request.state), **CI)
    built = {k.split(".")[-1] for k in results if k.startswith("model.")}
    assert built == {"stg_shop__payments", "int_payments_classified", "fct_payments"}
    assert any(k.startswith("test.") for k in results), "dbt build must also run the tests"
    schema = {r[0] for r in pull_request.sql("select table_name from information_schema.tables where table_schema = 'ci_pr_1'")}
    assert schema == built
    after = pull_request.sql(production), pull_request.sql("select count(*), sum(amount) from analytics.fct_payments")
    assert after == before, "production must not change"


def test_only_ci_schemas_can_be_dropped(pull_request):
    schemas = "select schema_name from information_schema.schemata where catalog_name = 'shop' order by 1"
    pull_request.dbt("run-operation", "drop_ci_schema", "--args", "{schema: analytics}", check=False, **CI)
    assert "Refusing to drop" in pull_request.output
    assert ("analytics",) in pull_request.sql(schemas)
    pull_request.dbt("run-operation", "drop_ci_schema", "--args", "{schema: ci_pr_1}", **CI)
    left = [name for (name,) in pull_request.sql(schemas)]
    assert "analytics" in left and not [name for name in left if name.startswith("ci_")]


def test_manifest_rules_report_violations(two_runs):
    text = (two_runs.folder / "target" / "manifest.json").read_text(encoding="utf-8")
    assert check_manifest.find_problems(json.loads(text)) == []
    broken = json.loads(text)
    nodes = broken["nodes"]
    nodes["model.shop.dim_customers"]["config"]["access"] = "public"
    nodes["model.shop.dim_dates"]["config"]["contract"]["enforced"] = False
    nodes["model.shop.dim_dates"]["description"] = "Dates"
    nodes["model.shop.fct_payments"]["columns"]["email"] = {"name": "email"}
    broken["unit_tests"].popitem()
    found = "\n".join(check_manifest.find_problems(broken))
    for expected in ("dim_customers: public model exposes", "dim_dates: contract", "dim_dates: description",
                     "fct_payments: columns look like PII", "expected tests"):
        assert expected in found


def test_dialect_code_outside_the_portable_folder_is_reported(tmp_path):
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "bad.sql").write_text("-- a::b in a comment is fine\nselect a::date from t", encoding="utf-8")
    assert len(check_manifest.dialect_leaks(tmp_path)) == 1
    assert check_manifest.dialect_leaks(ROOT / "transform") == []
