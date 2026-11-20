"""Editing a medication: stock handling (bug 2) and schedule versioning."""

from support import add_medication, edit_medication, intake_at, query, set_status, stock


def test_edit_form_carries_the_stock_it_opened_with(client):
    add_medication(client, stock="30")
    page = client.get("/medications/1/edit").get_data(as_text=True)
    assert 'name="original_stock" value="30"' in page


def test_saving_a_stale_form_does_not_overwrite_stock(client):
    add_medication(client, stock="30")
    client.get("/")
    client.get("/medications/1/edit")  # form opened with 30
    set_status(client, intake_at("08:00")["id"], "taken")  # e.g. in another tab
    assert stock() == 29.0

    response = edit_medication(client, 1, stock="30", original_stock="30", notes="with food")
    assert response.status_code == 302
    assert stock() == 29.0  # still 29: the person did not change the stock field
    assert query("SELECT notes FROM medications")[0]["notes"] == "with food"

    set_status(client, intake_at("08:00")["id"], "pending")
    assert stock() == 30.0  # undo gives back exactly one dose, no phantom unit


def test_changing_the_stock_field_is_applied(client):
    add_medication(client, stock="30")
    edit_medication(client, 1, stock="12", original_stock="30")
    assert stock() == 12.0


def test_edit_without_the_hidden_field_still_applies_the_value(client):
    add_medication(client, stock="30")
    assert edit_medication(client, 1, stock="12").status_code == 302
    assert stock() == 12.0


def test_validation_error_keeps_the_original_stock_in_the_form(client):
    add_medication(client, stock="30")
    response = edit_medication(client, 1, name="", stock="5", original_stock="30")
    page = response.get_data(as_text=True)
    assert response.status_code == 200
    assert 'name="original_stock" value="30"' in page


def test_cannot_change_a_dose_already_logged_today(client):
    add_medication(client, times=("8:00 AM", "8:00 PM"), quantities=("1", "1"))
    client.get("/")
    set_status(client, intake_at("08:00")["id"], "taken")
    response = edit_medication(client, 1, times=("9:00 AM", "8:00 PM"), quantities=("1", "1"), stock="29", original_stock="29")
    assert response.status_code == 200
    assert b"already logged today" in response.data
    assert len(query("SELECT id FROM schedules")) == 2  # nothing changed


def test_changing_a_schedule_closes_the_old_version_and_keeps_history(client, clock):
    clock.move_to("2026-11-17 07:00:00")
    add_medication(client, times=("8:00 AM", "8:00 PM"), quantities=("1", "1"))
    clock.move_to("2026-11-19 10:00:00")
    edit_medication(client, 1, times=("8:00 AM", "9:00 PM"), quantities=("1", "1"), original_stock="30")
    schedules = {row["time"]: row for row in query("SELECT * FROM schedules")}
    old_evening = [row for row in query("SELECT * FROM schedules") if row["time"] == "20:00"][0]
    assert old_evening["end_date"] == "2026-11-18"
    assert schedules["21:00"]["start_date"] == "2026-11-19" and schedules["21:00"]["end_date"] is None
