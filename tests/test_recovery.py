"""Runs in an awkward order: deletes before the first build, empty tables, an outage."""

from __future__ import annotations

from datetime import timedelta

from conftest import Warehouse

FACTS = ["run", "--select", "+fct_order_lines+", "+fct_payments"]
MISSING = """select count(distinct order_line_id) from raw.order_items
    where order_line_id not in (select order_line_id from analytics.fct_order_lines)"""


def test_first_build_after_a_customer_was_deleted(tmp_path, now):
    house = Warehouse(tmp_path)
    house.generate("init", now - timedelta(hours=20))
    house.generate("batch", now)
    results = house.dbt("build")
    warned = [name for name, status in results.items() if status.lower() == "warn"]
    assert warned == ["test.shop.assert_customers_are_known"]
    [(unknown,)] = house.sql("select count(*) from analytics.fct_order_lines where customer_key = 'unknown'")
    assert unknown > 0


def test_empty_start_and_backfill_after_an_outage_lose_nothing(tmp_path, now):
    house = Warehouse(tmp_path)
    house.generate("init", now - timedelta(hours=200))
    feeds = ("orders", "order_items", "payments")
    house.sql("create schema later;" + ";".join(f"create table later.{t} as from raw.{t}; delete from raw.{t}" for t in feeds))
    house.dbt("seed")
    house.dbt("snapshot")
    house.dbt(*FACTS)
    house.sql(";".join(f"insert into raw.{t} from later.{t}" for t in feeds))
    house.dbt(*FACTS)
    assert house.sql(MISSING) == [(0,)], "the facts were empty, so there was no watermark"

    # Two deliveries while dbt is down, the first one older than the 72-hour overlap.
    house.generate("batch", now - timedelta(hours=170))
    house.generate("batch", now)
    day = now.date()
    house.dbt("snapshot")
    house.dbt(*FACTS, "--vars", f"{{backfill_start: '{day}', backfill_end: '{day}'}}")
    house.dbt(*FACTS)
    assert house.sql(MISSING) == [(0,)], "the backfill moved the watermark past the first delivery"
    assert house.sql("select count(*) from analytics.fct_order_lines where customer_key = 'unknown'") == [(0,)]

    house.sql(f"""insert into raw.payments select * replace (amount - 1 as amount,
        updated_at + interval 1 hour as updated_at, timestamp '{now}' as loaded_at)
        from raw.payments where kind = 'SALE' and status = 'SETTLED' and amount > 1 order by payment_id limit 1""")
    house.dbt(*FACTS)
    assert house.dbt("test", "--select", "assert_payments_reconcile") == {"test.shop.assert_payments_reconcile": "pass"}


def test_half_a_backfill_range_is_refused(two_runs):
    two_runs.dbt("compile", "--select", "fct_order_lines", "--vars", "{backfill_start: '2026-11-01'}", check=False)
    assert "needs both backfill_start and backfill_end" in two_runs.output
