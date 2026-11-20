"""Bug 5: a dose taken at 11:50 PM must still be loggable at 12:10 AM (until 6:00 AM)."""

import re
from datetime import date, datetime

import pytest

from helpers import build_adherence_report
from support import add_medication, edit_medication, intake_at, query, set_status, stock

YESTERDAY = "2026-11-19"  # the clock fixture starts on Thu 19 Nov 2026


def create_night_medication(client, clock, times=("11:00 PM",), open_today=True, created_at="2026-11-19 20:00:00", **kwargs):
    """Add a medication on the 19th (by default in the evening) and optionally open Today."""
    clock.move_to(created_at)
    add_medication(client, times=times, quantities=("1",) * len(times), **kwargs)
    if open_today:
        client.get("/")


def late_section(page):
    match = re.search(r"data-late-doses.*?</section>", page, re.S)
    return match.group(0) if match else ""


def test_a_late_night_dose_can_be_logged_shortly_after_midnight(client, clock):
    create_night_medication(client, clock, stock="10")
    intake_id = intake_at("23:00")["id"]
    clock.move_to("2026-11-20 00:10:00")

    response = set_status(client, intake_id, "taken")

    assert response.status_code == 200
    assert b'data-late="true"' in response.data  # the returned card knows it is yesterday's
    row = intake_at("23:00")
    assert row["status"] == "taken" and row["logged_at"].startswith("2026-11-20")
    assert stock() == 9.0


@pytest.mark.parametrize(
    "moment,allowed",
    [("2026-11-20 00:00:00", True), ("2026-11-20 05:59:00", True), ("2026-11-20 06:00:00", False), ("2026-11-20 12:00:00", False)],
)
def test_the_window_closes_at_6am(client, clock, moment, allowed):
    create_night_medication(client, clock)
    intake_id = intake_at("23:00")["id"]
    clock.move_to(moment)

    response = set_status(client, intake_id, "taken")

    if allowed:
        assert response.status_code == 200
    else:
        assert response.status_code == 400
        assert response.get_data(as_text=True) == "Yesterday's doses can only be changed until 6:00 AM."
        assert intake_at("23:00")["status"] == "pending" and stock() == 30.0


def test_doses_from_two_days_ago_are_never_editable(client, clock):
    clock.move_to("2026-11-18 20:00:00")
    add_medication(client, times=("11:00 PM",))
    client.get("/")
    intake_id = intake_at("23:00", day="2026-11-18")["id"]
    clock.move_to("2026-11-20 00:10:00")

    response = set_status(client, intake_id, "taken")

    assert response.status_code == 400
    assert response.get_data(as_text=True) == "Only today's doses can be changed."


def test_yesterdays_doses_exist_even_if_today_was_not_opened_yesterday(client, clock):
    create_night_medication(client, clock, open_today=False)
    assert intake_at("23:00") is None
    clock.move_to("2026-11-20 00:10:00")

    page = client.get("/").get_data(as_text=True)

    assert "11:00 PM" in late_section(page)
    assert intake_at("23:00")["status"] == "pending"
    assert set_status(client, intake_at("23:00")["id"], "taken").status_code == 200


def test_the_section_is_only_shown_inside_the_window(client, clock):
    create_night_medication(client, clock)
    clock.move_to("2026-11-20 05:59:00")
    assert "data-late-doses" in client.get("/").get_data(as_text=True)
    clock.move_to("2026-11-20 06:00:00")
    assert "data-late-doses" not in client.get("/").get_data(as_text=True)


def test_today_cards_are_not_marked_as_late(client, clock):
    create_night_medication(client, clock)
    clock.move_to("2026-11-19 21:00:00")
    assert "data-late" not in client.get("/").get_data(as_text=True)


def test_the_section_lists_pending_doses_and_those_logged_since_midnight(client, clock):
    create_night_medication(client, clock, times=("8:00 AM", "11:00 PM"), created_at="2026-11-19 07:00:00")
    clock.move_to("2026-11-19 09:00:00")
    set_status(client, intake_at("08:00")["id"], "taken")  # logged yesterday: nothing left to do
    clock.move_to("2026-11-20 00:10:00")

    section = late_section(client.get("/").get_data(as_text=True))
    assert "11:00 PM" in section and "8:00 AM" not in section

    set_status(client, intake_at("23:00")["id"], "taken")
    section = late_section(client.get("/").get_data(as_text=True))
    assert "11:00 PM" in section  # still there after a reload, so a mis-tap can be undone
    assert set_status(client, intake_at("23:00")["id"], "pending").status_code == 200


def test_late_doses_do_not_count_toward_todays_progress_or_overdue_banner(client, clock):
    create_night_medication(client, clock, times=("8:00 AM", "11:00 PM"))
    clock.move_to("2026-11-20 00:10:00")

    page = client.get("/").get_data(as_text=True)

    assert 'data-total="2"' in page  # today's two doses only
    assert 'data-overdue-count="0"' in page  # yesterday's pending dose is not "overdue today"


def test_undo_and_skip_work_on_late_doses_and_restore_stock(client, clock):
    create_night_medication(client, clock, stock="10")
    intake_id = intake_at("23:00")["id"]
    clock.move_to("2026-11-20 00:10:00")

    set_status(client, intake_id, "taken")
    assert stock() == 9.0
    set_status(client, intake_id, "pending")
    assert stock() == 10.0
    assert set_status(client, intake_id, "skipped").status_code == 200
    assert stock() == 10.0 and intake_at("23:00")["status"] == "skipped"


def test_a_late_dose_stays_loggable_after_its_schedule_is_edited_past_midnight(client, clock, db):
    """Editing closes the old schedule as of yesterday; yesterday's dose must still work."""
    create_night_medication(client, clock)
    clock.move_to("2026-11-20 00:20:00")
    edit_medication(client, 1, times=("10:00 PM",), quantities=("1",), original_stock="30")
    assert query("SELECT end_date FROM schedules WHERE time = '23:00'")[0]["end_date"] == YESTERDAY

    assert set_status(client, intake_at("23:00")["id"], "taken").status_code == 200
    report = build_adherence_report(db, 1, date(2026, 11, 19), date(2026, 11, 19), now=datetime(2026, 11, 20, 0, 30))
    assert report["totals"]["taken"] == 1 and report["totals"]["unlogged"] == 0


def test_a_medication_deactivated_after_midnight_still_offers_yesterdays_dose(client, clock):
    create_night_medication(client, clock)
    clock.move_to("2026-11-20 00:10:00")
    client.post("/medications/1/deactivate")

    assert "11:00 PM" in late_section(client.get("/").get_data(as_text=True))
    assert set_status(client, intake_at("23:00")["id"], "taken").status_code == 200


def test_a_medication_added_after_midnight_has_no_doses_for_yesterday(client, clock):
    clock.move_to("2026-11-20 00:05:00")
    add_medication(client, times=("11:00 PM",))
    assert "data-late-doses" not in client.get("/").get_data(as_text=True)


def test_other_users_cannot_log_your_late_doses(client, other_client, clock):
    create_night_medication(client, clock)
    intake_id = intake_at("23:00")["id"]
    clock.move_to("2026-11-20 00:10:00")

    response = set_status(other_client, intake_id, "taken")

    assert response.status_code == 302 and response.location.endswith("/errors/404")
    assert intake_at("23:00")["status"] == "pending"


def test_a_medication_added_yesterday_evening_has_no_expected_morning_dose(client, clock):
    """Bug 4 and late logging together: only doses after the moment of creation are offered."""
    create_night_medication(client, clock, times=("8:00 AM", "11:00 PM"), open_today=False, created_at="2026-11-19 22:00:00")
    clock.move_to("2026-11-20 00:10:00")

    section = late_section(client.get("/").get_data(as_text=True))

    assert "11:00 PM" in section and "8:00 AM" not in section
