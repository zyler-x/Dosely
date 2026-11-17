import os, sqlite3
from pathlib import Path

BASE = Path(__file__).parent
DB = Path(os.environ.get("PILLBOX_DB", BASE / "pillbox.db"))
SCHEMA = BASE / "schema.sql"

def init_db():
    conn = sqlite3.connect(DB)
    try:
        conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    finally:
        conn.close()

if __name__ == "__main__":
    init_db()
    print("Database ready:", DB)
