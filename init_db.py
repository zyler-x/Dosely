import os
import sqlite3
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


def _migrate(conn):
    """Bring a database created by an older version up to the current schema.

    schema.sql only creates tables that do not exist, so columns added later are added here.
    """
    schedule_columns = {row["name"] for row in conn.execute("PRAGMA table_info(schedules)")}
    if "start_time" not in schedule_columns:
        # Existing rows get NULL, which means "expected all day": nothing changes for them.
        conn.execute("ALTER TABLE schedules ADD COLUMN start_time TEXT")


def init_db():
    conn = connect_db()
    try:
        try:
            conn.executescript(SCHEMA.read_text(encoding="utf-8"))
        except sqlite3.IntegrityError as error:
            # The case-insensitive username index cannot be built while two
            # accounts differ only by letter case. Fail with an actionable message.
            raise RuntimeError(
                "Dosely found usernames that differ only by letter case (for example "
                "'ana' and 'ANA') and cannot enforce case-insensitive sign-in. "
                "Rename or delete one of those accounts in the users table, then start "
                "Dosely again."
            ) from error
        _migrate(conn)
    finally:
        conn.close()


if __name__ == "__main__":
    init_db()
