"""Usernames are case-insensitive identifiers, including under a registration race."""

import pytest

from conftest import dosely
from support import query, register


def test_registering_a_case_variant_is_rejected(client):
    response = register(dosely.app.test_client(), "ANA")

    assert response.status_code == 200
    assert b"That username is already in use" in response.data
    assert [row["username"] for row in query("SELECT username FROM users")] == ["ana"]


def test_registering_lowercase_after_mixed_case_is_rejected(clock):
    register(dosely.app.test_client(), "Ana")

    response = register(dosely.app.test_client(), "ana")

    assert response.status_code == 200
    assert b"That username is already in use" in response.data
    assert query("SELECT COUNT(*) AS count FROM users")[0]["count"] == 1


def test_login_ignores_username_case(client):
    fresh = dosely.app.test_client()

    response = fresh.post("/login", data={"username": "ANA", "password": "password1"})

    assert response.status_code == 302 and response.location == "/"
    assert fresh.get("/").status_code == 200


def test_database_rejects_case_variant_duplicates(client):
    with pytest.raises(ValueError):
        dosely.db.execute(
            "INSERT INTO users (username, hash, name) VALUES (?, ?, ?)",
            "ANA",
            "x",
            "Ana",
        )


def test_registration_handles_a_race_on_the_username(client, monkeypatch):
    real_execute = dosely.db.execute

    def execute_without_the_uniqueness_check(sql, *args):
        # Pretend the pre-check saw a free username, as in a concurrent request.
        if sql.strip().startswith("SELECT id FROM users"):
            return []
        return real_execute(sql, *args)

    monkeypatch.setattr(dosely.db, "execute", execute_without_the_uniqueness_check)

    response = register(dosely.app.test_client(), "ANA")

    assert response.status_code == 200
    assert b"That username is already in use" in response.data
