"""The .ics export must be a valid calendar."""

from icalendar import Calendar

from support import add_medication, edit_medication


def test_export_is_a_valid_calendar_with_a_weekly_rule(client):
    add_medication(client, name="Ibuprofen", days=[(0, 1, 2, 3, 4)])
    response = client.get("/medications/calendar.ics")
    assert response.mimetype == "text/calendar"
    events = list(Calendar.from_ical(response.get_data()).walk("VEVENT"))
    assert len(events) == 1
    assert "Ibuprofen" in str(events[0]["SUMMARY"])
    assert events[0]["RRULE"]["BYDAY"] == ["MO", "TU", "WE", "TH", "FR"]


def test_untouched_reminders_keep_their_uid_when_another_dose_is_edited(client, clock):
    """Only a dose whose time, days or amount changes gets a new UID (and so a new calendar event)."""
    def uids():
        events = Calendar.from_ical(client.get("/medications/calendar.ics").get_data()).walk("VEVENT")
        return {str(e["UID"]) for e in events}

    clock.move_to("2026-11-17 07:00:00")
    add_medication(client, times=("8:00 AM", "8:00 PM"), quantities=("1", "1"))
    before = uids()
    clock.move_to("2026-11-19 10:00:00")
    edit_medication(client, 1, times=("8:00 AM", "9:00 PM"), quantities=("1", "1"), original_stock="30")
    after = uids()
    assert len(before & after) == 1  # the 8:00 AM reminder is the same event; the evening one is new
