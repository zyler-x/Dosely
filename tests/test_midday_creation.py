"""Bug 4: a medication added at 5 PM must not be 'missed' for its 8 AM dose that same day."""

import re
import sqlite3
from datetime import date
from pathlib import Path

import pytest

import init_db as init_db_module
from helpers import build_adherence_report, is_dose_expected
from support import add_medication, edit_medication, intake_at, query

ROOT = Path(__file__).resolve().parent.parent


def totals(db, day="2026-11-19"):
    return build_adherence_report(db, 1, date.fromisoformat(day), date.fromisoformat(day))["totals"]


@pytest.mark.parametrize(
    "start_date,start_time,day,dose_time,expected",
    [
        ("2026-11-19", "17:00", date(2026, 11, 19), "08:00", False),  # before creation, same day
        ("2026-11-19", "17:00", date(2026, 11, 19), "16:59", False),
        ("2026-11-19", "17:00", date(2026, 11, 19), "17:00", True),   # the minute of creation counts
        ("2026-11-19", "17:00", date(2026, 11, 19), "21:00", True),
        ("2026-11-19", "17:00", date(2026, 11, 20), "08:00", True),   # every later day is complete
        ("2026-11-19", "17:00", date(2026, 11, 18), "21:00", False),  # before the schedule existed
        ("2026-11-19", None, date(2026, 11, 19), "08:00", True),      # rows from before this feature
        ("2026-11-19 00:00:00", "17:00", date(2026, 11, 19), "08:00", False),
    ],
)
def test_is_dose_expected(start_date, start_time, day, dose_time, expected):
    assert is_dose_expected(start_date, start_time, day, dose_time) is expected


def test_midday_creation_does_not_count_earlier_doses_as_missed(client, clock, db):
    clock.move_to("2026-11-19 17:00:00")
    add_medication(client, times=("8:00 AM",))
    assert totals(db)["unlogged"] == 0


def test_today_only_lists_doses_from_the_moment_of_creation(client, clock, db):
    clock.move_to("2026-11-19 17:00:00")
    add_medication(client, times=("8:00 AM", "9:00 PM"), quantities=("1", "1"))

    page = client.get("/").get_data(as_text=True)

    assert intake_at("08:00") is None and intake_at("21:00") is not None
    assert 'data-total="1"' in page and 'data-overdue-count="0"' in page
    assert "Not logged" not in page
    assert totals(db) == {"taken": 0, "skipped": 0, "unlogged": 0, "upcoming": 1}


def test_a_dose_at_the_very_minute_of_creation_is_expected(client, clock):
    clock.move_to("2026-11-19 17:00:30")
    add_medication(client, times=("5:00 PM",))
    page = client.get("/").get_data(as_text=True)
    assert intake_at("17:00") is not None and "Not logged" in page


def test_the_next_day_expects_every_dose(client, clock, db):
    clock.move_to("2026-11-19 17:00:00")
    add_medication(client, times=("8:00 AM", "9:00 PM"), quantities=("1", "1"))
    client.get("/")
    clock.move_to("2026-11-20 12:00:00")

    assert 'data-total="2"' in client.get("/").get_data(as_text=True)
    assert totals(db, "2026-11-20") == {"taken": 0, "skipped": 0, "unlogged": 1, "upcoming": 1}
    assert totals(db, "2026-11-19")["unlogged"] == 1  # only the 9 PM dose; the 8 AM one never existed


# ---- editing -----------------------------------------------------------------------------

def test_editing_the_amount_on_the_day_of_creation_keeps_the_start_time(client, clock, db):
    clock.move_to("2026-11-19 17:00:00")
    add_medication(client, times=("8:00 AM", "9:00 PM"), quantities=("1", "1"))
    clock.move_to("2026-11-19 17:30:00")
    edit_medication(client, 1, times=("8:00 AM", "9:00 PM"), quantities=("2", "1"), original_stock="30")
    client.get("/")

    assert intake_at("08:00") is None
    assert totals(db)["unlogged"] == 0


def test_changing_the_amount_of_an_existing_dose_keeps_it_due_today(client, clock):
    clock.move_to("2026-11-17 07:00:00")
    add_medication(client, times=("8:00 AM",))
    clock.move_to("2026-11-19 17:00:00")
    client.get("/")  # the 8 AM dose is pending and overdue
    edit_medication(client, 1, times=("8:00 AM",), quantities=("2",), original_stock="30")

    row = intake_at("08:00")
    assert row is not None and row["status"] == "pending" and row["quantity"] == 2.0


def test_a_new_time_added_to_an_existing_medication_starts_now(client, clock):
    clock.move_to("2026-11-17 07:00:00")
    add_medication(client, times=("8:00 AM",))
    clock.move_to("2026-11-19 17:00:00")
    edit_medication(client, 1, times=("8:00 AM", "8:30 AM", "9:00 PM"), quantities=("1", "1", "1"), original_stock="30")
    client.get("/")

    assert intake_at("08:00") is not None   # unchanged time: still due
    assert intake_at("08:30") is None       # new time, already past: not expected today
    assert intake_at("21:00") is not None   # new time, still ahead: expected


def test_changing_only_the_weekdays_keeps_an_old_dose_due_all_day(client, clock):
    clock.move_to("2026-11-17 07:00:00")
    add_medication(client, times=("8:00 AM",))
    clock.move_to("2026-11-19 17:00:00")
    client.get("/")
    edit_medication(client, 1, times=("8:00 AM",), quantities=("1",), days=[(0, 1, 2, 3, 4)], original_stock="30")

    assert intake_at("08:00")["status"] == "pending"
    assert query("SELECT start_time FROM schedules WHERE end_date IS NULL")[0]["start_time"] is None


def test_changing_the_weekdays_on_the_day_of_creation_keeps_the_boundary(client, clock):
    clock.move_to("2026-11-19 17:00:00")
    add_medication(client, times=("8:00 AM",))
    clock.move_to("2026-11-19 17:30:00")
    edit_medication(client, 1, times=("8:00 AM",), quantities=("1",), days=[(0, 1, 2, 3, 4)], original_stock="30")
    client.get("/")

    assert query("SELECT start_time FROM schedules")[0]["start_time"] == "17:00"
    assert intake_at("08:00") is None


# ---- older data and databases ------------------------------------------------------------

def test_rows_without_a_start_time_still_expect_the_whole_day(client, clock):
    clock.move_to("2026-11-19 17:00:00")
    add_medication(client, times=("8:00 AM",))
    query_connection = init_db_module.connect_db()
    query_connection.execute("UPDATE schedules SET start_time = NULL")
    query_connection.close()

    page = client.get("/").get_data(as_text=True)

    assert intake_at("08:00") is not None and "Not logged" in page


def test_an_old_database_gets_the_new_column_and_keeps_its_data(tmp_path, monkeypatch):
    schema = (ROOT / "schema.sql").read_text(encoding="utf-8")
    legacy_schema = re.sub(r"    start_time .*?whole day\n", "", schema, flags=re.S)
    assert legacy_schema != schema and "start_time" not in legacy_schema

    database = tmp_path / "old.db"
    legacy = sqlite3.connect(database)
    legacy.executescript(legacy_schema)
    legacy.execute("INSERT INTO users (username, hash, name) VALUES ('old', 'x', 'Old')")
    legacy.execute(
        """INSERT INTO medications (user_id, name, dosage, form, stock_current, stock_min, notes, active)
           VALUES (1, 'Aspirin', '100 mg', 'tablet', 20, 7, NULL, 1)"""
    )
    legacy.execute(
        """INSERT INTO schedules (medication_id, time, weekdays, quantity, start_date)
           VALUES (1, '08:00', '0,1,2,3,4,5,6', 1, '2026-11-01')"""
    )
    legacy.commit()
    legacy.close()

    monkeypatch.setattr(init_db_module, "DB", database)
    init_db_module.init_db()
    init_db_module.init_db()  # running it again must be harmless

    connection = sqlite3.connect(database)
    columns = [row[1] for row in connection.execute("PRAGMA table_info(schedules)")]
    row = connection.execute("SELECT time, start_date, start_time FROM schedules").fetchone()
    connection.close()
    assert "start_time" in columns
    assert row == ("08:00", "2026-11-01", None)
