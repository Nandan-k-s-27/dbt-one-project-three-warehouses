"""What the second run must get right: history, late rows, corrections and cancellations."""

from __future__ import annotations

import shutil
from datetime import timedelta
from decimal import Decimal

import duckdb
import pytest
from conftest import Warehouse


def ids(values) -> str:
    return ",".join(map(str, values))


def test_update_adds_a_customer_version(two_runs):
    rows = two_runs.sql(f"""
        select customer_id, count(*), count(distinct city), sum(case when is_current then 1 else 0 end)
        from analytics.dim_customers where customer_id in ({ids(two_runs.changes['customers_moved'])}) group by 1""")
    assert len(rows) == 5
    assert all(row[1:] == (2, 2, 1) for row in rows)


def test_delete_closes_the_customer_and_keeps_the_row(two_runs, now):
    rows = two_runs.sql(f"""
        select customer_id, version_number, is_deleted, is_current, valid_from, valid_to
        from analytics.dim_customers where customer_id in ({ids(two_runs.changes['customers_deleted'])})
        order by 1, 2""")
    assert len(rows) == 4
    for alive, deleted in zip(rows[::2], rows[1::2], strict=True):
        assert (alive[2], alive[3]) == (False, False)
        assert (deleted[2], deleted[3]) == (True, True)
        assert alive[5] == deleted[4], "the deleted version starts when the live one ends"
        # A local-time clock here would be hours away from the UTC source timestamps.
        assert abs(deleted[4] - now) < timedelta(minutes=10)


def test_old_orders_keep_the_old_customer_version(two_runs):
    rows = two_runs.sql(f"""
        select distinct c.version_number
        from analytics.fct_order_lines f join analytics.dim_customers c using (customer_key)
        where c.customer_id in ({ids(two_runs.changes['customers_moved'])})
          and f.order_id not in ({ids(two_runs.changes['orders_new'])})""")
    assert rows == [(1,)]


def test_price_change_is_kept(two_runs):
    rows = two_runs.sql(f"""
        select times_changed, unit_price > previous_unit_price from analytics.dim_products
        where product_id in ({ids(two_runs.changes['products_repriced'])})""")
    assert rows == [(1, True)] * 3


def test_cancelled_order_loses_its_revenue(two_runs):
    cancelled = two_runs.changes["orders_cancelled"]
    assert all(two_runs.before[order_id] > 0 for order_id in cancelled)
    rows = two_runs.sql(f"""
        select order_id, sum(net_amount), sum(gross_amount) > 0 from analytics.fct_order_lines
        where order_id in ({ids(cancelled)}) group by 1""")
    assert len(rows) == 3
    assert all(net == Decimal(0) and has_gross for _, net, has_gross in rows)


def test_corrected_order_is_merged_not_added(two_runs):
    for order_id in two_runs.changes["orders_corrected"]:
        [(mart, billed)] = two_runs.sql(f"""
            select (select sum(net_amount) from analytics.fct_order_lines where order_id = {order_id}),
                   (select amount from raw.orders where order_id = {order_id})""")
        assert mart == billed > two_runs.before[order_id]


def test_late_orders_arrive_although_their_event_time_is_old(two_runs, now):
    late = two_runs.changes["orders_late"]
    [(count, newest)] = two_runs.sql(
        f"select count(distinct order_id), max(updated_at) from analytics.fct_order_lines where order_id in ({ids(late)})")
    assert count == len(late)
    assert newest < now - timedelta(days=3), "a 3-day window on event time would have skipped these"


@pytest.fixture(scope="module")
def full_refresh(two_runs, tmp_path_factory):
    house = Warehouse(tmp_path_factory.mktemp("full_refresh"))
    shutil.copy(two_runs.db, house.db)
    house.dbt("run", "--full-refresh", "--select", "fct_order_lines+", "fct_payments")
    return house


@pytest.mark.parametrize("table", ["fct_order_lines", "fct_payments", "fct_daily_revenue"])
def test_incremental_equals_full_refresh(two_runs, full_refresh, table):
    with duckdb.connect() as con:
        con.execute(f"attach '{two_runs.db}' as inc (read_only); attach '{full_refresh.db}' as rebuilt (read_only)")
        inc, rebuilt = f"inc.analytics.{table}", f"rebuilt.analytics.{table}"
        [(rows,)] = con.execute(f"select count(*) from {inc}").fetchall()
        assert rows > 50
        assert con.execute(f"(from {inc} except all from {rebuilt}) union all (from {rebuilt} except all from {inc})").fetchall() == []


def test_backfill_repairs_only_its_range(full_refresh):
    """Break two days, backfill one: that day is repaired and the other is left alone."""
    [(outside,), (inside,)] = full_refresh.sql(
        "select order_date from analytics.fct_daily_revenue where net_revenue_inr > 0 order by 1 limit 2")
    broken = f"select order_date, sum(net_amount) from analytics.fct_order_lines where order_date in ('{inside}', '{outside}') group by 1"
    before = dict(full_refresh.sql(broken))
    full_refresh.sql(f"update analytics.fct_order_lines set net_amount = 0 where order_date in ('{inside}', '{outside}')")
    full_refresh.dbt("run", "--select", "fct_order_lines", "--vars", f"{{backfill_start: '{inside}', backfill_end: '{inside}'}}")
    after = dict(full_refresh.sql(broken))
    assert before[inside] > 0 and before[outside] > 0
    assert after == {inside: before[inside], outside: 0}
