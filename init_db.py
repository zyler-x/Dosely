import sqlite3
from pathlib import Path

BASE = Path(__file__).parent
DB = BASE / "pastillero.db"
SCHEMA = BASE / "schema.sql"

def init_db():
    conn = sqlite3.connect(DB)
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    conn.close()

if __name__ == "__main__":
    init_db()
    print("Base de datos lista:", DB)