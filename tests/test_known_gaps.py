"""Open problems, written as the behaviour we WANT.

They are marked xfail(strict=True): today they fail (so the suite stays green), and the day
one of them is fixed it will start passing and pytest will ask you to delete the marker.
"""

from datetime import date

import pytest

from conftest import dosely
from helpers import build_adherence_report
from support import add_medication, intake_at, register, set_status


@pytest.mark.xfail(strict=True, reason="doses scheduled before the medication was added count as missed today")
def test_midday_creation_does_not_count_earlier_doses_as_missed(client, clock, db):
    clock.move_to("2026-11-19 17:00:00")
    add_medication(client, times=("8:00 AM",))
    report = build_adherence_report(db, 1, date(2026, 11, 19), date(2026, 11, 19))
    assert report["totals"]["unlogged"] == 0


@pytest.mark.xfail(strict=True, reason="yesterday's late dose cannot be logged after midnight")
def test_a_late_night_dose_can_still_be_logged_shortly_after_midnight(client, clock):
    clock.move_to("2026-11-19 20:00:00")
    add_medication(client, times=("11:00 PM",))
    client.get("/")
    intake_id = intake_at("23:00")["id"]
    clock.move_to("2026-11-20 00:10:00")
    assert set_status(client, intake_id, "taken").status_code == 200


@pytest.mark.xfail(strict=True, reason="usernames are case-sensitive, so 'ANA' can register next to 'ana'")
def test_usernames_are_case_insensitive(client):
    response = register(dosely.app.test_client(), "ANA")
    assert response.status_code == 200  # rejected, form shown again
