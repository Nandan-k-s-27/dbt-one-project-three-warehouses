"""Raw data generator for the `shop` source.

State lives in the `raw` schema of a DuckDB file, exactly as a loader would leave it:

* customers, products, orders  - upserted in place, like a replicated table
* order_items, payments        - append-only, at-least-once delivery, so duplicates
                                 and corrected versions sit next to the original row

`init` writes the opening state. Each `batch` then applies every awkward case the
models must survive. `load` runs whichever of the two is due. The order total is computed
here, in Decimal, without dbt: that is what makes the reconciliation test an independent check.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import tempfile
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "warehouse" / "shop.duckdb"
LOADER_SEEDS = ROOT / "loader" / "seeds"

CENT = Decimal("0.01")
NULL = "~null~"
MAX_DISCOUNT = Decimal("40")
# Must match transform/seeds/exchange_rates.csv; tests/test_generator.py checks it.
RATES = {"INR": Decimal("1"), "USD": Decimal("85"), "EUR": Decimal("92.5")}

CITIES = ["Bengaluru", "Mumbai", "Chennai", "Hyderabad", "Pune", "Mysuru", "Delhi", "Kochi"]
CATEGORIES = ["Audio", "Books", "Home", "Kitchen", "Sports", "Toys"]
SEGMENTS = ["CONSUMER", "BUSINESS", "STUDENT"]
METHODS = ["CARD", "UPI", "NETBANKING", "WALLET"]

TABLES = {
    "customers": """customer_id integer, full_name varchar, email varchar, city varchar,
        segment varchar, created_at timestamp, updated_at timestamp, loaded_at timestamp""",
    "products": """product_id integer, product_name varchar, category varchar,
        unit_price decimal(18,2), created_at timestamp, updated_at timestamp, loaded_at timestamp""",
    "orders": """order_id integer, customer_id integer, order_ts timestamp, status varchar,
        currency varchar, amount decimal(18,2), updated_at timestamp, loaded_at timestamp""",
    "order_items": """order_line_id integer, order_id integer, product_id integer,
        quantity integer, unit_price decimal(18,2), discount_pct decimal(5,2),
        updated_at timestamp, loaded_at timestamp""",
    "payments": """payment_id integer, order_id integer, payment_ts timestamp, method varchar,
        kind varchar, status varchar, amount decimal(18,2), updated_at timestamp,
        loaded_at timestamp""",
}


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def line_net(quantity: int, unit_price: Decimal, discount_pct: Decimal | None) -> Decimal:
    """The shop's billing rule: a missing or negative discount is 0, and 40% is the cap."""
    pct = min(max(discount_pct or Decimal(0), Decimal(0)), MAX_DISCOUNT)
    return money(quantity * unit_price * (100 - pct) / 100)


class Shop:
    def __init__(self, con: duckdb.DuckDBPyConnection, rng: random.Random, now: datetime):
        self.con, self.rng, self.now = con, rng, now

    # -- helpers ---------------------------------------------------------------
    def insert(self, table: str, rows: Iterable[tuple]) -> None:
        """Bulk load through a CSV file: binding tens of thousands of parameters takes minutes."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "rows.csv"
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerows([[NULL if v is None else v for v in row] for row in rows])
            if path.stat().st_size:
                self.con.execute(
                    f"copy raw.{table} from '{path.as_posix().replace(chr(39), chr(39) * 2)}' "
                    f"(format csv, header false, nullstr '{NULL}')")

    def next_id(self, table: str, column: str) -> int:
        return self.con.execute(f"select coalesce(max({column}), 0) + 1 from raw.{table}").fetchone()[0]

    def pick_ids(self, sql: str, count: int) -> list[int]:
        """Sample from an ordered query, so one seed always gives one result."""
        ids = [r[0] for r in self.con.execute(sql).fetchall()]
        return self.rng.sample(ids, min(count, len(ids)))

    # -- entities --------------------------------------------------------------
    def add_customers(self, count: int, first_day: datetime, last_day: datetime) -> None:
        start, span = self.next_id("customers", "customer_id"), (last_day - first_day).total_seconds()
        rows = []
        for cid in range(start, start + count):
            created = first_day + timedelta(seconds=int(self.rng.random() * span))
            city = self.rng.choice(CITIES)
            # Dirty text on purpose: staging trims it and turns blanks into 'Unknown'.
            city = {0: f"  {city} ", 1: ""}.get(self.rng.randrange(25), city)
            rows.append((cid, f"Customer {cid}", f"Customer{cid}@example.com", city,
                         self.rng.choice(SEGMENTS), created, created, self.now))
        self.insert("customers", rows)

    def add_products(self, count: int, created: datetime) -> None:
        start = self.next_id("products", "product_id")
        self.insert("products", [
            (pid, f"Product {pid}", self.rng.choice(CATEGORIES),
             money(Decimal(self.rng.randrange(9900, 900000)) / 100), created, created, self.now)
            for pid in range(start, start + count)
        ])

    def add_orders(self, times: list[datetime]) -> list[int]:
        customers = self.con.execute(
            "select customer_id, created_at from raw.customers order by customer_id").fetchall()
        prices = self.con.execute(
            "select product_id, unit_price from raw.products order by product_id").fetchall()
        order_id = self.next_id("orders", "order_id")
        line_id = self.next_id("order_items", "order_line_id")
        payment_id = self.next_id("payments", "payment_id")
        orders, items, payments = [], [], []

        for ts in sorted(times):
            eligible = [cid for cid, created in customers if created <= ts]
            if not eligible:
                continue
            currency = self.rng.choices(list(RATES), weights=[80, 14, 6])[0]
            status = self.rng.choices(
                ["PLACED", "SHIPPED", "DELIVERED", "CANCELLED"], weights=[10, 15, 68, 7])[0]
            total = Decimal(0)
            for product_id, inr_price in self.rng.sample(prices, self.rng.randint(1, 4)):
                price = money(inr_price / RATES[currency])
                quantity = self.rng.choices([1, 2, 3, 5], weights=[70, 18, 8, 4])[0]
                discount = self.rng.choices(
                    [Decimal(0), Decimal(5), Decimal("12.5"), Decimal(25), Decimal(55), None],
                    weights=[60, 14, 10, 10, 2, 4])[0]
                total += line_net(quantity, price, discount)
                items.append((line_id, order_id, product_id, quantity, price, discount, ts, self.now))
                line_id += 1
            # Mixed case and stray spaces are part of the source, not a bug here.
            raw_status = f" {status.lower()}" if self.rng.random() < 0.03 else status
            orders.append((order_id, self.rng.choice(eligible), ts, raw_status, currency, total, ts, self.now))

            if status != "CANCELLED" and self.rng.random() < 0.95:
                delay = timedelta(days=self.rng.choices([0, 2, 10], weights=[85, 10, 5])[0], minutes=5)
                paid_at = min(ts + delay, self.now)
                method = self.rng.choice(METHODS)
                if self.rng.random() < 0.05:
                    payments.append((payment_id, order_id, paid_at, method, "SALE", "FAILED",
                                     total, paid_at, self.now))
                    payment_id += 1
                payments.append((payment_id, order_id, paid_at, method, "SALE", "SETTLED",
                                 total, paid_at, self.now))
                payment_id += 1
                if self.rng.random() < 0.06:
                    refund = money(total * self.rng.choice([Decimal("0.25"), Decimal(1)]))
                    payments.append((payment_id, order_id, paid_at, method, "REFUND", "SETTLED",
                                     refund, paid_at, self.now))
                    payment_id += 1
            order_id += 1

        self.insert("orders", orders)
        self.insert("order_items", items)
        self.insert("payments", payments)
        return [o[0] for o in orders]

    # -- changes to existing rows ----------------------------------------------
    def move_customers(self, count: int) -> list[int]:
        ids = self.pick_ids("select customer_id from raw.customers order by 1", count)
        for cid in ids:
            old = self.con.execute("select trim(city) from raw.customers where customer_id = ?", [cid]).fetchone()[0]
            city = self.rng.choice([c for c in CITIES if c != old])
            self.con.execute("update raw.customers set city=?, updated_at=?, loaded_at=? where customer_id=?",
                             [city, self.now, self.now, cid])
        return ids

    def delete_customers(self, count: int, keep: list[int]) -> list[int]:
        skip = ",".join(map(str, keep or [0]))
        ids = self.pick_ids(f"select customer_id from raw.customers where customer_id not in ({skip}) order by 1", count)
        for cid in ids:
            self.con.execute("delete from raw.customers where customer_id = ?", [cid])
        return ids

    def reprice_products(self, count: int) -> list[int]:
        ids = self.pick_ids("select product_id from raw.products order by 1", count)
        for pid in ids:
            self.con.execute(
                "update raw.products set unit_price=cast(unit_price*1.1 as decimal(18,2)), updated_at=?, loaded_at=? where product_id=?",
                [self.now, self.now, pid])
        return ids

    def correct_orders(self, count: int) -> list[int]:
        """Quantity of one line goes up: a new line version arrives and the header total moves."""
        ids = self.pick_ids(
            "select order_id from raw.orders where upper(trim(status)) <> 'CANCELLED' order by 1", count)
        for oid in ids:
            line = self.con.execute(
                """select order_line_id, order_id, product_id, quantity, unit_price, discount_pct
                   from raw.order_items where order_id = ?
                   order by order_line_id, updated_at desc, loaded_at desc limit 1""", [oid]).fetchone()
            before, after = line_net(*line[3:]), line_net(line[3] + 1, *line[4:])
            self.insert("order_items", [(*line[:3], line[3] + 1, *line[4:], self.now, self.now)])
            self.con.execute("update raw.orders set amount=amount+?, updated_at=?, loaded_at=? where order_id=?",
                             [after - before, self.now, self.now, oid])
        return ids

    def cancel_orders(self, count: int, keep: list[int]) -> list[int]:
        skip = ",".join(map(str, keep or [0]))
        ids = self.pick_ids(
            f"""select order_id from raw.orders where upper(trim(status)) = 'PLACED'
                and order_id not in ({skip}) order by 1""", count)
        for oid in ids:
            self.con.execute("update raw.orders set status='CANCELLED', updated_at=?, loaded_at=? where order_id=?",
                             [self.now, self.now, oid])
        return ids

    def redeliver(self, table: str, key: str, count: int) -> list[int]:
        """The same row again with a newer load time: at-least-once delivery."""
        ids = self.pick_ids(f"select distinct {key} from raw.{table} order by 1", count)
        for row_id in ids:
            self.con.execute(
                f"""insert into raw.{table} select * replace (cast(? as timestamp) as loaded_at)
                    from raw.{table} where {key} = ? order by updated_at desc, loaded_at desc limit 1""",
                [self.now, row_id])
        return ids


def init(con, seed: int, now: datetime, days: int, customers: int, orders: int) -> dict:
    con.execute("create schema if not exists raw")
    for table, columns in TABLES.items():
        con.execute(f"create or replace table raw.{table} ({columns})")
    con.execute("create or replace table raw.batch_log (batch integer, applied_at timestamp, seed integer, detail varchar)")
    shop, first = Shop(con, random.Random(seed), now), now - timedelta(days=days)
    shop.add_products(60, first)
    shop.add_customers(customers, first, now - timedelta(days=1))
    span = int((now - first).total_seconds()) - 3600
    ids = shop.add_orders([first + timedelta(seconds=shop.rng.randrange(span)) for _ in range(orders)])
    shop.redeliver("order_items", "order_line_id", 40)
    shop.redeliver("payments", "payment_id", 20)
    return log(con, 0, now, seed, {"orders": len(ids)})


def batch(con, now: datetime, orders: int) -> dict:
    number, seed, previous = con.execute(
        "select max(batch) + 1, min(seed), max(applied_at) from raw.batch_log").fetchone()
    if now <= previous:
        raise SystemExit(f"--as-of must be later than the previous batch ({previous})")
    shop = Shop(con, random.Random(seed * 1000 + number), now)
    moved = shop.move_customers(5)
    detail = {
        "customers_moved": moved,
        "customers_deleted": shop.delete_customers(2, keep=moved),
        "products_repriced": shop.reprice_products(3),
    }
    shop.add_customers(5, now - timedelta(minutes=30), now - timedelta(minutes=20))
    detail["orders_corrected"] = shop.correct_orders(4)
    detail["orders_cancelled"] = shop.cancel_orders(3, keep=detail["orders_corrected"])
    detail["orders_new"] = shop.add_orders(
        [now - timedelta(minutes=shop.rng.randrange(1, 15)) for _ in range(orders)])
    # Event time is 5 to 9 days old but the row lands now: older than any 3-day event-time window.
    detail["orders_late"] = shop.add_orders(
        [now - timedelta(days=shop.rng.randrange(5, 10), minutes=shop.rng.randrange(60)) for _ in range(8)])
    detail["lines_redelivered"] = shop.redeliver("order_items", "order_line_id", 10)
    detail["payments_redelivered"] = shop.redeliver("payments", "payment_id", 5)
    return log(con, number, now, seed, detail)


def log(con, number: int, now: datetime, seed: int, detail: dict) -> dict:
    con.execute("insert into raw.batch_log values (?, ?, ?, ?)", [number, now, seed, json.dumps(detail)])
    return {"batch": number, "applied_at": now.isoformat(), **detail}


def export(con, target: Path) -> dict:
    """CSV files for loader/, which puts the identical raw rows on any warehouse."""
    target.mkdir(parents=True, exist_ok=True)
    counts = {}
    for table in TABLES:
        path = (target / f"{table}.csv").as_posix().replace("'", "''")
        con.execute(f"copy (select * from raw.{table} order by all) to '{path}' (header, timestampformat '%Y-%m-%d %H:%M:%S')")
        counts[table] = con.execute(f"select count(*) from raw.{table}").fetchone()[0]
    return counts


def has_data(con) -> bool:
    return bool(con.execute(
        "select count(*) from information_schema.tables where table_schema = 'raw' and table_name = 'batch_log'"
    ).fetchone()[0])


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m generator.shop", description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["init", "batch", "load", "export"])
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--days", type=int, default=240)
    parser.add_argument("--customers", type=int, default=400)
    parser.add_argument("--orders", type=int, help="default: 3000 for init, 40 for batch")
    parser.add_argument("--as-of", type=datetime.fromisoformat, help="naive UTC timestamp; default is now")
    args = parser.parse_args()
    now = (args.as_of or datetime.now(UTC).replace(tzinfo=None)).replace(microsecond=0)

    args.db.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(args.db)) as con:
        con.begin()
        # Ask the database, not the file system: DuckDB creates the file before the first commit.
        loaded = has_data(con)
        command = args.command if args.command != "load" else "batch" if loaded else "init"
        if command == "init" and loaded:
            # Marts and snapshots in this file, or on a cloud target, would keep rows that raw no longer has.
            raise SystemExit(f"{args.db} already holds data. Run `batch`, or delete the file to start again.")
        if command != "init" and not loaded:
            raise SystemExit(f"{args.db} has no data yet. Run `init` first.")
        if command == "init":
            result = init(con, args.seed, now, args.days, args.customers, 3000 if args.orders is None else args.orders)
        elif command == "batch":
            result = batch(con, now, 40 if args.orders is None else args.orders)
        else:
            result = export(con, LOADER_SEEDS)
        con.commit()
    print(json.dumps(result))


if __name__ == "__main__":
    main()
