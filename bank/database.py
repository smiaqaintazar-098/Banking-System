"""SQLite connection and tables. sqlite3 is part of Python."""

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .errors import DatabaseUnavailable

DEFAULT_FILE = Path(__file__).resolve().parent.parent / "bank.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    username   TEXT PRIMARY KEY,
    full_name  TEXT NOT NULL,
    password   TEXT NOT NULL,                -- salted hash, never the password
    role       TEXT NOT NULL CHECK (role IN ('admin', 'customer')),
    cnic       TEXT UNIQUE,                  -- NULL for administrators
    phone      TEXT,
    address    TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS accounts (
    number       INTEGER PRIMARY KEY,
    owner        TEXT NOT NULL REFERENCES users (username),
    kind         TEXT NOT NULL CHECK (kind IN ('Savings', 'Current')),
    balance      INTEGER NOT NULL DEFAULT 0 CHECK (balance >= 0),   -- in paisa
    status       TEXT NOT NULL
                 CHECK (status IN ('pending', 'active', 'frozen', 'closed', 'rejected')),
    opened_at    TEXT NOT NULL,
    profit_month TEXT NOT NULL DEFAULT ''    -- last month that profit was paid
);

CREATE TABLE IF NOT EXISTS transactions (
    id            INTEGER PRIMARY KEY,
    ref           TEXT NOT NULL,             -- both sides of a transfer share it
    account       INTEGER NOT NULL REFERENCES accounts (number),
    kind          TEXT NOT NULL,
    amount        INTEGER NOT NULL,          -- positive is money in, negative is out
    balance_after INTEGER NOT NULL,
    other_account INTEGER REFERENCES accounts (number),
    note          TEXT NOT NULL DEFAULT '',
    done_by       TEXT NOT NULL REFERENCES users (username),
    at            TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS loans (
    id          INTEGER PRIMARY KEY,
    account     INTEGER NOT NULL REFERENCES accounts (number),
    principal   INTEGER NOT NULL,
    months      INTEGER NOT NULL,
    total       INTEGER NOT NULL,
    instalment  INTEGER NOT NULL,
    outstanding INTEGER NOT NULL CHECK (outstanding >= 0),
    purpose     TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('pending', 'active', 'rejected', 'paid')),
    at          TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS accounts_by_owner ON accounts (owner);
CREATE INDEX IF NOT EXISTS transactions_by_account ON transactions (account, at);
CREATE INDEX IF NOT EXISTS loans_by_account ON loans (account, status);
"""


class Database:
    """One connection to the database file, which is created on first use."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path or os.environ.get("BANK_DATABASE") or DEFAULT_FILE)
        self.connection = None
        try:
            # isolation_level=None: transaction() below starts and ends them.
            self.connection = sqlite3.connect(self.path, timeout=10, isolation_level=None)
            self.connection.row_factory = sqlite3.Row
            self.connection.execute("PRAGMA foreign_keys = ON")
            self.connection.executescript(SCHEMA)
        except sqlite3.Error as error:
            self.close()
            raise DatabaseUnavailable(
                f"Cannot open the database file {self.path}\n\n{error}"
            ) from error

    def execute(self, sql: str, values=()) -> sqlite3.Cursor:
        """Values always go in `values`, never into the SQL text, which
        prevents SQL injection."""
        return self.connection.execute(sql, values)

    def one(self, sql: str, values=()) -> dict | None:
        row = self.execute(sql, values).fetchone()
        return dict(row) if row else None

    def all(self, sql: str, values=()) -> list[dict]:
        return [dict(row) for row in self.execute(sql, values)]

    @contextmanager
    def transaction(self):
        """All changes in the block are saved together, or none of them.

        IMMEDIATE takes the write lock first, so nobody else can change a
        balance between our check and our update.
        """
        self.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.execute("COMMIT")
        except BaseException:
            if self.connection.in_transaction:
                self.execute("ROLLBACK")
            raise

    def close(self) -> None:
        if self.connection is not None:
            self.connection.close()
