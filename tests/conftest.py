"""Test setup: a throwaway database, a fixed clock, and a fresh signed-in client per test."""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# app.py creates the database and the session folder when it is imported, so the
# environment and the working directory must be ready before that import happens.
_workdir = tempfile.mkdtemp(prefix="dosely-tests-")
os.environ["PILLBOX_DB"] = str(Path(_workdir) / "test.db")
os.environ["SECRET_KEY"] = "test-secret-key"
sys.path.insert(0, str(ROOT))
_original_cwd = os.getcwd()
os.chdir(_workdir)  # Flask-Session resolves ./flask_session to an absolute path while importing

import pytest  # noqa: E402
from freezegun import freeze_time  # noqa: E402

import app as dosely  # noqa: E402
from init_db import connect_db  # noqa: E402

os.chdir(_original_cwd)

from support import register  # noqa: E402

dosely.app.config.update(WTF_CSRF_ENABLED=False)


@pytest.fixture(autouse=True)
def clean_database():
    """Empty every table (children first) and reset the id counters."""
    connection = connect_db()
    try:
        for table in ("intakes", "schedules", "medications", "users"):
            connection.execute(f"DELETE FROM {table}")
        connection.execute("DELETE FROM sqlite_sequence")
    finally:
        connection.close()
    yield


@pytest.fixture
def clock():
    """Freeze time on Thursday 19 Nov 2026, 07:00. Use clock.move_to(...) to travel."""
    with freeze_time("2026-11-19 07:00:00") as frozen:
        yield frozen


@pytest.fixture
def db():
    return dosely.db


@pytest.fixture
def client(clock):
    """A client already registered and signed in as 'ana' (user id 1)."""
    test_client = dosely.app.test_client()
    register(test_client, "ana")
    return test_client


@pytest.fixture
def other_client(clock):
    """A second, independent user ('bea')."""
    test_client = dosely.app.test_client()
    register(test_client, "bea")
    return test_client
