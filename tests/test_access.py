"""Authentication, ownership and CSRF."""

import pytest

from conftest import dosely
from support import add_medication, intake_at, set_status


def test_pages_require_login(clock):
    anonymous = dosely.app.test_client()
    for path in ("/", "/medications", "/report", "/add-medication", "/medications/calendar.ics"):
        response = anonymous.get(path)
        assert response.status_code == 302 and response.location == "/login", path


def test_other_users_data_is_never_reachable(client, other_client):
    add_medication(client)
    client.get("/")
    intake_id = intake_at("08:00")["id"]

    attempts = [
        other_client.post(f"/intakes/{intake_id}/status", data={"status": "taken"}),
        other_client.get("/medications/1/edit"),
        other_client.get("/medications/1/refill"),
        other_client.post("/medications/1/deactivate"),
    ]
    for response in attempts:
        assert response.status_code == 302 and response.location.endswith("/errors/404")
    assert intake_at("08:00")["status"] == "pending"


def test_csrf_is_enforced_when_enabled(clock):
    dosely.app.config["WTF_CSRF_ENABLED"] = True
    try:
        response = dosely.app.test_client().post("/login", data={"username": "ana", "password": "password1"})
        assert response.status_code == 302 and response.location.endswith("/errors/400")
    finally:
        dosely.app.config["WTF_CSRF_ENABLED"] = False


def test_logging_a_dose_requires_a_valid_status(client):
    add_medication(client)
    client.get("/")
    response = set_status(client, intake_at("08:00")["id"], "exploded")
    assert response.status_code == 302 and response.location.endswith("/errors/400")
