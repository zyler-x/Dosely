"""Open problems, written as the behaviour we WANT.

They are marked xfail(strict=True): today they fail (so the suite stays green), and the day
one of them is fixed it will start passing and pytest will ask you to delete the marker.
"""

from datetime import date

import pytest

from conftest import dosely
from helpers import build_adherence_report
from support import add_medication, register


@pytest.mark.xfail(strict=True, reason="doses scheduled before the medication was added count as missed today")
def test_midday_creation_does_not_count_earlier_doses_as_missed(client, clock, db):
    clock.move_to("2026-11-19 17:00:00")
    add_medication(client, times=("8:00 AM",))
    report = build_adherence_report(db, 1, date(2026, 11, 19), date(2026, 11, 19))
    assert report["totals"]["unlogged"] == 0


@pytest.mark.xfail(strict=True, reason="usernames are case-sensitive, so 'ANA' can register next to 'ana'")
def test_usernames_are_case_insensitive(client):
    response = register(dosely.app.test_client(), "ANA")
    assert response.status_code == 200  # rejected, form shown again
