import os
import sqlite3
import unicodedata
from contextlib import contextmanager
from pathlib import Path

BASE = Path(__file__).parent
DB = Path(os.environ.get("PILLBOX_DB", BASE / "pillbox.db"))
SCHEMA = BASE / "schema.sql"


def connect_db():
    """Open a connection with foreign keys enabled and sane locking."""
    connection = sqlite3.connect(DB, timeout=15, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


def normalize_username(value):
    """Canonical form of a username: what is stored and what every lookup compares.

    NFKC makes look-alike spellings equal (a precomposed "é" and an "e" followed by a combining
    accent, full-width letters) and casefold() ignores capitalization in any alphabet. SQLite's
    LOWER() only handles ASCII, so with it "josé" and "JOSÉ" would be two different accounts.
    It lives here, and not in helpers.py, because the migration below needs it and helpers.py
    already imports this module.
    """
    return unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", value).casefold())


@contextmanager
def db_transaction():
    """Run a group of writes atomically, rolling back on any failure."""
    connection = connect_db()
    try:
        connection.execute("BEGIN IMMEDIATE")
        yield connection
        connection.execute("COMMIT")
    except Exception:
        try:
            connection.execute("ROLLBACK")
        except sqlite3.OperationalError:
            pass
        raise
    finally:
        connection.close()


def init_db():
    conn = connect_db()
    try:
        conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    finally:
        conn.close()


if __name__ == "__main__":
    init_db()
