"""Plants a fault for each of the 62 tests and requires that test to report it.

A test that has never failed proves nothing. All faults go into throwaway copies.
"""

from __future__ import annotations

import json
import shutil
from datetime import timedelta

import pytest
from conftest import ROOT, Warehouse

# Staging models are views, so each is replaced by a table before rows are damaged.
STAGING = ["customers", "products", "orders", "order_items", "payments"]

DATA_FAULTS = """
-- repeated and missing keys
insert into analytics.stg_shop__customers select * from analytics.stg_shop__customers limit 1;
insert into analytics.stg_shop__customers (customer_id, segment) values (null, 'ROBOT');
insert into analytics.stg_shop__products select * from analytics.stg_shop__products limit 1;
insert into analytics.stg_shop__products (product_id, unit_price) values (null, -1);
insert into analytics.stg_shop__orders select * from analytics.stg_shop__orders limit 1;
insert into analytics.stg_shop__orders (order_id, order_status, currency_code, order_ts, loaded_at)
    values (null, 'LOST', 'XXX', timestamp '2030-01-02', timestamp '2030-01-01');
insert into analytics.stg_shop__order_items select * from analytics.stg_shop__order_items limit 1;
insert into analytics.stg_shop__order_items (order_line_id, quantity) values (null, 500);
insert into analytics.stg_shop__payments select * from analytics.stg_shop__payments limit 1;
insert into analytics.stg_shop__payments (payment_id, payment_method, payment_kind, payment_status)
    values (null, 'BARTER', 'GIFT', 'MAYBE');
insert into analytics.dim_customers select * from analytics.dim_customers limit 1;
insert into analytics.dim_customers (customer_key) values (null);
insert into analytics.dim_products select * from analytics.dim_products limit 1;
insert into analytics.dim_products (product_id) values (null);
insert into analytics.dim_dates select * from analytics.dim_dates limit 1;
insert into analytics.dim_dates (date_day) values (null);
insert into analytics.fct_order_lines select * from analytics.fct_order_lines limit 1;
insert into analytics.fct_payments select * from analytics.fct_payments limit 1;
insert into analytics.fct_daily_revenue select * from analytics.fct_daily_revenue limit 1;
insert into analytics.mart_customer_retention select * from analytics.mart_customer_retention limit 1;
-- orphans, values out of range, and revenue the shop never billed
insert into analytics.fct_order_lines (order_line_id, customer_key, product_id, order_date, currency_code, discount_pct, net_amount)
    values (null, 'nobody', -1, date '1999-01-01', 'INR', 90, -5);
insert into analytics.fct_order_lines (order_line_id, customer_key) values (0, 'unknown');
insert into analytics.fct_payments (payment_id, order_id, customer_key, payment_date, amount, settled_amount)
    values (null, -1, 'nobody', date '1999-01-01', 1, -1);
insert into analytics.fct_daily_revenue (order_date) values (date '1999-01-01');
insert into analytics.mart_customer_retention (cohort_month, months_since_first, retention_rate) values (date '1999-01-01', 0, 1.5);
-- a second open version that overlaps the first
insert into analytics_snapshots.snap_customers select * replace ('copy' as dbt_scd_id) from analytics_snapshots.snap_customers where dbt_valid_to is null limit 1;
insert into analytics_snapshots.snap_products select * replace ('copy' as dbt_scd_id) from analytics_snapshots.snap_products where dbt_valid_to is null limit 1;
"""

# unit test -> (model file, text to replace, faulty text). Each file is edited for all its faults.
LOGIC_FAULTS = {
    "discount_rule_caps_at_40_and_ignores_bad_values":
        ("intermediate/int_order_lines_priced.sql", "when i.discount_pct > 40 then 40", "when i.discount_pct > 99 then 40"),
    "cancelled_line_keeps_gross_and_loses_net":
        ("intermediate/int_order_lines_priced.sql", "= {{ bool_literal(true) }} then 0", "= {{ bool_literal(true) }} then 1"),
    "currency_conversion_rounds_the_billed_amount":
        ("intermediate/int_order_lines_priced.sql", "net_amount * rate_to_inr", "net_amount / rate_to_inr"),
    "payment_is_late_only_after_day_7":
        ("intermediate/int_payments_classified.sql", "> {{ var('late_payment_days') }}", ">= {{ var('late_payment_days') }}"),
    "refund_is_negative_and_failure_is_zero":
        ("intermediate/int_payments_classified.sql", "then -1 * p.amount", "then p.amount"),
    "retention_window_stops_and_empty_months_read_zero":
        ("marts/mart_customer_retention.sql", "left join activity", "inner join activity"),
    "first_customer_version_covers_earlier_orders":
        ("intermediate/int_customers_versioned.sql", "when version_number = 1 then", "when version_number = 0 then"),
    "newest_line_version_wins":
        ("staging/shop/stg_shop__order_items.sql", "order by updated_at desc, loaded_at desc", "order by loaded_at desc"),
}


@pytest.fixture(scope="module")
def damaged(two_runs, tmp_path_factory):
    house = Warehouse(tmp_path_factory.mktemp("damaged"))
    shutil.copy(two_runs.db, house.db)
    for name in STAGING:
        view = f"analytics.stg_shop__{name}"
        house.sql(f"create table analytics.tmp as from {view}; drop view {view}; alter table analytics.tmp rename to stg_shop__{name}")
    house.sql(DATA_FAULTS)
    return house


def test_every_data_test_reports_its_fault(damaged):
    results = damaged.dbt("test", "--select", "test_type:data", check=False)
    data_tests = {k: v.lower() for k, v in results.items() if k.startswith("test.")}
    assert len(data_tests) == 51, damaged.output[-3000:]
    assert {k for k, v in data_tests.items() if v not in ("fail", "warn")} == set()
    assert {k for k, v in data_tests.items() if v == "warn"} == {
        k for k in data_tests if "order_items_quantity" in k or "customers_are_known" in k}


def test_every_unit_test_reports_its_fault(two_runs, tmp_path):
    project = tmp_path / "transform"
    shutil.copytree(ROOT / "transform", project, ignore=shutil.ignore_patterns("target*", "logs"))
    for path, good, bad in LOGIC_FAULTS.values():
        file = project / "models" / path
        text = file.read_text(encoding="utf-8")
        assert text.count(good) == 1, f"{good!r} must occur once in {path}"
        file.write_text(text.replace(good, bad), encoding="utf-8")
    house = Warehouse(tmp_path, project)
    shutil.copy(two_runs.db, house.db)
    results = house.dbt("test", "--select", "test_type:unit", check=False)
    assert len(results) == len(LOGIC_FAULTS) == 8
    # v2 gives a failed unit test the status `error`, the same as SQL that does not run,
    # so look for the line it prints only when rows were compared and differed.
    missed = {name for name in LOGIC_FAULTS if f"Test failed: {name}" not in house.output}
    assert missed == set(), house.output[-3000:]


def test_stale_sources_are_reported(tmp_path, now):
    house = Warehouse(tmp_path)
    house.generate("init", now - timedelta(hours=60))
    house.dbt("source", "freshness", check=False)
    found = json.loads((tmp_path / "target" / "sources.json").read_text(encoding="utf-8"))["results"]
    assert {r["unique_id"].split(".")[-1]: r["status"].lower() for r in found} == {
        "customers": "error", "orders": "error", "payments": "error"}
