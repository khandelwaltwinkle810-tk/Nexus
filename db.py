"""SQLite setup + seed data for the Nexus mock transaction store."""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timedelta

DB_PATH = os.path.join(os.path.dirname(__file__), "transactions.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS transactions (
    txn_id TEXT PRIMARY KEY,
    user_name TEXT NOT NULL,
    merchant_name TEXT NOT NULL,
    amount REAL NOT NULL,
    status TEXT NOT NULL,
    reversal_applied INTEGER NOT NULL DEFAULT 0,
    timestamp TEXT NOT NULL
);
"""


def _ts(days_ago: int = 0, hours_ago: int = 0) -> str:
    return (datetime.now() - timedelta(days=days_ago, hours=hours_ago)).isoformat(timespec="seconds")


SEED_ROWS: list[tuple[str, str, str, float, str, int, str]] = [
    ("8892", "Priya Sharma", "BlueTokai Coffee", 500.0, "debited_not_credited", 0, _ts(0, 2)),
    ("8893", "Rahul Verma", "Zomato", 349.0, "debited_not_credited", 0, _ts(0, 5)),
    ("8894", "Ananya Iyer", "BookMyShow", 1250.0, "debited_not_credited", 0, _ts(1, 1)),
    ("8895", "Karthik Reddy", "Amazon India", 1999.0, "debited_not_credited", 0, _ts(1, 6)),
    ("8896", "Neha Kapoor", "Croma Electronics", 4599.0, "debited_not_credited", 0, _ts(0, 3)),
    ("8897", "Aditya Singh", "MakeMyTrip", 7850.0, "debited_not_credited", 0, _ts(2, 8)),
    ("8898", "Sneha Patel", "Reliance Digital", 12499.0, "debited_not_credited", 0, _ts(0, 8)),
    ("9001", "Priya Sharma", "Swiggy", 280.0, "completed", 1, _ts(3, 1)),
    ("9002", "Rahul Verma", "Uber", 165.0, "completed", 1, _ts(1, 10)),
    ("9003", "Meera Nair", "BigBasket", 2145.0, "completed", 1, _ts(2, 4)),
    ("9004", "Vikas Joshi", "Flipkart", 899.0, "completed", 1, _ts(2, 4)),
    ("9005", "Divya Menon", "Starbucks", 420.0, "completed", 1, _ts(0, 1)),
    ("7701", "Rohan Das", "Airtel Recharge", 399.0, "failed", 0, _ts(4, 4)),
    ("7702", "Ishita Bose", "Netflix", 649.0, "failed", 0, _ts(2, 6)),
    ("7703", "Arjun Mehta", "Petrol Pump - HP", 3000.0, "failed", 0, _ts(6, 9)),
    ("7704", "Kavya Rao", "Domino's Pizza", 520.0, "failed", 0, _ts(2, 6)),
]


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(reset: bool = False) -> None:
    """Create the schema and seed the demo rows."""
    if reset and os.path.exists(DB_PATH):
        os.remove(DB_PATH)

    conn = get_connection()
    try:
        conn.executescript(SCHEMA)
        conn.executemany(
            """
            INSERT OR IGNORE INTO transactions
                (txn_id, user_name, merchant_name, amount, status, reversal_applied, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            SEED_ROWS,
        )
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    init_db(reset=True)
    print(f"Seeded {len(SEED_ROWS)} transactions into {DB_PATH}")
