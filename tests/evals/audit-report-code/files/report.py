"""Отчёт для собственника: показатели сети за месяц. python report.py 2026-12"""
import calendar
import sqlite3
import statistics
import sys
from pathlib import Path

DB = Path(__file__).with_name("shop.db")


def bounds(month: str) -> tuple[str, str]:
    year, mon = map(int, month.split("-"))
    return f"{month}-01", f"{month}-{calendar.monthrange(year, mon)[1]:02d}"


def previous(month: str) -> str:
    year, mon = map(int, month.split("-"))
    return f"{year - 1}-12" if mon == 1 else f"{year}-{mon - 1:02d}"


def revenue_by_store(db, month):
    """Выручка по магазинам с разбивкой, сколько из неё оплачено картой."""
    rows = db.execute(
        """
        SELECT o.store, SUM(o.total) AS revenue,
               SUM(CASE WHEN p.method = 'card' THEN p.amount ELSE 0 END) AS card
        FROM orders o
        JOIN payments p ON p.order_id = o.id
        WHERE o.status = 'paid' AND o.created_at BETWEEN ? AND ?
        GROUP BY o.store
        """,
        bounds(month),
    ).fetchall()
    refunds = dict(
        db.execute(
            """
            SELECT o.store, SUM(r.amount) FROM refunds r JOIN orders o ON o.id = r.order_id
            WHERE r.refunded_at BETWEEN ? AND ? GROUP BY o.store
            """,
            bounds(month),
        ).fetchall()
    )
    return {store: (revenue - refunds.get(store, 0), card) for store, revenue, card in rows}


def average_check(db, month):
    days = db.execute(
        """
        SELECT date(created_at) AS day, AVG(total) AS check_avg
        FROM orders WHERE status = 'paid' AND created_at BETWEEN ? AND ?
        GROUP BY day
        """,
        bounds(month),
    ).fetchall()
    return statistics.mean(check for _, check in days) if days else None


def median_check(db, month):
    totals = [t for (t,) in db.execute("SELECT total FROM orders WHERE status = 'paid' AND created_at BETWEEN ? AND ?", bounds(month))]
    return statistics.median(totals) if totals else None


def margin(db, month):
    sale, cost = db.execute(
        """
        SELECT SUM(i.qty * i.price), SUM(i.qty * COALESCE(i.cost, 0))
        FROM items i JOIN orders o ON o.id = i.order_id
        WHERE o.status = 'paid' AND o.created_at BETWEEN ? AND ?
        """,
        bounds(month),
    ).fetchone()
    return (sale - cost) / sale if sale else None


def markup(db, month):
    sale, cost = db.execute(
        """
        SELECT SUM(i.qty * i.price), SUM(i.qty * i.cost)
        FROM items i JOIN orders o ON o.id = i.order_id
        WHERE o.status = 'paid' AND i.cost IS NOT NULL AND o.created_at BETWEEN ? AND ?
        """,
        bounds(month),
    ).fetchone()
    return (sale - cost) / cost if cost else None


def conversion(db, month):
    orders = db.execute("SELECT COUNT(*) FROM orders WHERE created_at BETWEEN ? AND ?", bounds(month)).fetchone()[0]
    visitors = db.execute("SELECT SUM(visitors) FROM visits WHERE day BETWEEN ? AND ?", bounds(month)).fetchone()[0]
    return orders / visitors if visitors else None


def clients(db, month):
    days = db.execute(
        """
        SELECT date(created_at), COUNT(DISTINCT client_id) FROM orders
        WHERE status = 'paid' AND created_at BETWEEN ? AND ? GROUP BY 1
        """,
        bounds(month),
    ).fetchall()
    return sum(n for _, n in days)


def stock(db, month):
    return db.execute("SELECT SUM(value) FROM stock_daily WHERE day BETWEEN ? AND ?", bounds(month)).fetchone()[0]


def plan_done(db, month, revenue):
    """Доля выполнения плана на последний день, за который есть данные."""
    last = db.execute("SELECT MAX(date(created_at)) FROM orders").fetchone()[0]
    year, mon = map(int, month.split("-"))
    days = calendar.monthrange(year, mon)[1]
    passed = int(last[8:10]) if last.startswith(month) else days
    total = db.execute("SELECT SUM(amount) FROM plan WHERE month = ?", (month,)).fetchone()[0]
    return revenue / (total * passed / days) if total else None


def report(month: str) -> dict:
    db = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    now, was = revenue_by_store(db, month), revenue_by_store(db, previous(month))
    total, before = sum(v for v, _ in now.values()), sum(v for v, _ in was.values())
    return {
        "Выручка, тыс ₽": sum(round(v / 1000) for v, _ in now.values()),
        "Рост к прошлому месяцу": total / before - 1 if before else None,
        "Выполнение плана": plan_done(db, month, total),
        "Средний чек": average_check(db, month),
        "Медианный чек": median_check(db, month),
        "Маржинальность": margin(db, month),
        "Наценка": markup(db, month),
        "Конверсия": conversion(db, month),
        "Клиенты": clients(db, month),
        "Товарный запас": stock(db, month),
    }


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for name, value in report(sys.argv[1] if len(sys.argv) > 1 else "2026-12").items():
        print(f"{name}: {value:.3f}" if isinstance(value, float) else f"{name}: {value}")
