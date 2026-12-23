"""The generator is the independent side of the reconciliation, so it needs its own checks."""

from __future__ import annotations

import csv
import subprocess
import sys
from datetime import datetime, timedelta
from decimal import Decimal

import duckdb
from conftest import ROOT

from generator import shop

START = datetime(2026, 6, 1, 12)


def make(seed: int = 1) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    shop.init(con, seed=seed, now=START, days=90, customers=80, orders=300)
    shop.batch(con, now=START + timedelta(days=1), orders=20)
    return con


def test_same_seed_gives_the_same_rows():
    one, two, other = make(), make(), make(seed=2)
    for table in shop.TABLES:
        query = f"select * from raw.{table} order by all"
        assert one.execute(query).fetchall() == two.execute(query).fetchall()
    assert one.execute("from raw.orders").fetchall() != other.execute("from raw.orders").fetchall()


def test_billing_rule():
    assert shop.line_net(2, Decimal("100"), Decimal("12.5")) == Decimal("175.00")
    assert shop.line_net(1, Decimal("100"), Decimal("55")) == Decimal("60.00")
    assert shop.line_net(1, Decimal("100"), None) == Decimal("100.00")
    assert shop.line_net(1, Decimal("0.05"), Decimal("50")) == Decimal("0.03"), "half a cent rounds up"


def test_awkward_rows_are_present():
    con = make()
    one = lambda query: con.execute(query).fetchone()[0]  # noqa: E731
    assert one("select count(*) - count(distinct order_line_id) from raw.order_items") > 0
    assert one("select count(*) - count(distinct payment_id) from raw.payments") > 0
    assert one("select count(*) from raw.order_items where discount_pct > 40") > 0
    assert one("select count(*) from raw.order_items where discount_pct is null") > 0
    assert one("select count(*) from raw.orders where status <> upper(trim(status))") > 0
    assert one("select count(*) from raw.orders where loaded_at - order_ts > interval 4 day and loaded_at > timestamp '2026-06-02'") > 0


def test_rates_match_the_dbt_seed():
    with (ROOT / "transform" / "seeds" / "exchange_rates.csv").open(encoding="utf-8") as handle:
        assert {r["currency_code"]: Decimal(r["rate_to_inr"]) for r in csv.DictReader(handle)} == shop.RATES


def test_commands_run_only_in_a_safe_order(tmp_path):
    def run(command: str, day: int = 1) -> tuple[int, str]:
        done = subprocess.run(
            [sys.executable, "-m", "generator.shop", command, "--db", str(tmp_path / "shop.duckdb"),
             "--as-of", f"2026-06-0{day}", "--customers", "20", "--orders", "5"],
            cwd=ROOT, capture_output=True, text=True, check=False)
        return done.returncode, done.stdout + done.stderr

    duckdb.connect(str(tmp_path / "shop.duckdb")).close()  # what a killed first load leaves behind
    code, text = run("batch")
    assert code and "Run `init` first" in text
    assert '"batch": 0' in run("load")[1], "the first load writes the opening state"
    assert '"batch": 1' in run("load", day=2)[1]
    code, text = run("init")
    assert code and "already holds data" in text, "marts and snapshots would keep rows that raw no longer has"
