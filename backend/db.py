from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from backend.config import OPENING_DATE_STR, get_db_path

SCHEMA_SQL = f"""
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    designation TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT 'employee' CHECK (role IN ('employee', 'manager', 'admin')),
    approved INTEGER NOT NULL DEFAULT 0 CHECK (approved IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    description TEXT NOT NULL,
    priority TEXT NOT NULL CHECK (priority IN ('high', 'medium', 'low')),
    deadline TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'assigned' CHECK (status IN ('assigned', 'pending', 'completed')),
    assigned_to INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_by INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    creator_role TEXT NOT NULL CHECK (creator_role IN ('employee', 'manager', 'admin')),
    completed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kpis (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    period_type TEXT NOT NULL CHECK (period_type IN ('week', 'month')),
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    target REAL NOT NULL CHECK (target > 0),
    actual REAL NOT NULL DEFAULT 0 CHECK (actual >= 0),
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    opening_stock INTEGER NOT NULL DEFAULT 0 CHECK (opening_stock >= 0),
    mrp REAL NOT NULL CHECK (mrp >= 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_code TEXT NOT NULL REFERENCES products(code) ON DELETE RESTRICT,
    type TEXT NOT NULL CHECK (type IN ('sale', 'purchase')),
    units INTEGER NOT NULL CHECK (units > 0),
    amount REAL NOT NULL CHECK (amount >= 0),
    transaction_date TEXT NOT NULL CHECK (transaction_date >= '{OPENING_DATE_STR}'),
    recorded_by INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_token_hash ON sessions(token_hash);
CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_tasks_assigned_to ON tasks(assigned_to);
CREATE INDEX IF NOT EXISTS idx_tasks_deadline ON tasks(deadline);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_kpis_employee_period ON kpis(employee_id, period_type, period_start);
CREATE INDEX IF NOT EXISTS idx_transactions_product_date ON transactions(product_code, transaction_date);
CREATE INDEX IF NOT EXISTS idx_transactions_date ON transactions(transaction_date);
"""


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        str(path),
        timeout=15.0,
        isolation_level=None,
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 15000;")
    return conn


def init_db(db_path: Path | None = None) -> Path:
    path = db_path or get_db_path()
    conn = connect(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        conn.executescript(SCHEMA_SQL)
    finally:
        conn.close()
    return path


@contextmanager
def read_db(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = connect(db_path)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def write_db(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Execute SQLite statements inside a serialized BEGIN IMMEDIATE transaction.

    This guarantees concurrency safety for stock checks and deletes across
    threads and connections.
    """
    conn = connect(db_path)
    try:
        for attempt in range(8):
            try:
                conn.execute("BEGIN IMMEDIATE;")
                break
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc).lower() and "busy" not in str(exc).lower():
                    raise
                if attempt == 7:
                    raise
                time.sleep(0.02 * (attempt + 1))
        try:
            yield conn
            conn.execute("COMMIT;")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
    finally:
        conn.close()


def get_product_stock(conn: sqlite3.Connection, product_code: str) -> tuple[sqlite3.Row | None, int]:
    product = conn.execute(
        "SELECT code, name, category, opening_stock, mrp FROM products WHERE code = ?",
        (product_code,),
    ).fetchone()
    if product is None:
        return None, 0
    row = conn.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN type = 'purchase' THEN units ELSE 0 END), 0) AS purchased,
            COALESCE(SUM(CASE WHEN type = 'sale' THEN units ELSE 0 END), 0) AS sold
        FROM transactions
        WHERE product_code = ?
        """,
        (product_code,),
    ).fetchone()
    purchased = int(row["purchased"]) if row else 0
    sold = int(row["sold"]) if row else 0
    return product, int(product["opening_stock"]) + purchased - sold
