"""Usernames name one account whatever the capitalization, accents or look-alike characters."""

import pytest

from conftest import dosely
from init_db import normalize_username
from support import query, register

LOOK_ALIKES = [
    pytest.param("josé", "JOSÉ", id="accent-and-capitals"),
    pytest.param("Ñandú", "ñANDÚ", id="enye"),
    pytest.param("josé", "jose\u0301", id="precomposed-vs-combining-accent"),
    pytest.param("ana", "ＡＮＡ", id="full-width-letters"),
    pytest.param("straße", "STRASSE", id="german-sharp-s"),
]


@pytest.mark.parametrize("first,second", LOOK_ALIKES)
def test_look_alike_usernames_cannot_both_register(clock, first, second):
    assert register(dosely.app.test_client(), first).status_code == 302

    response = register(dosely.app.test_client(), second)

    assert response.status_code == 200
    assert b"That username is already in use" in response.data
    assert query("SELECT COUNT(*) AS n FROM users")[0]["n"] == 1


@pytest.mark.parametrize("typed", ["JOSÉ", "josé", "José", "jose\u0301", "JOSE\u0301"])
def test_sign_in_accepts_any_spelling_of_the_username(clock, typed):
    register(dosely.app.test_client(), "José")
    browser = dosely.app.test_client()

    response = browser.post("/login", data={"username": typed, "password": "password1"})

    assert response.status_code == 302 and response.location == "/"
    assert browser.get("/").status_code == 200


def test_a_wrong_password_still_fails_for_a_look_alike_name(clock):
    register(dosely.app.test_client(), "José")

    response = dosely.app.test_client().post("/login", data={"username": "JOSÉ", "password": "not-the-password"})

    assert response.status_code == 200 and b"incorrect" in response.data


def test_usernames_are_stored_canonical_but_the_display_name_is_kept(clock):
    register(dosely.app.test_client(), "José")

    row = query("SELECT username, name FROM users")[0]

    assert (row["username"], row["name"]) == ("josé", "José")


def test_a_failed_sign_in_keeps_what_the_person_typed_in_the_form(clock):
    response = dosely.app.test_client().post("/login", data={"username": "JOSÉ", "password": "x"})

    assert 'value="JOSÉ"' in response.get_data(as_text=True)


def test_the_canonical_form_is_stable_for_every_unicode_character():
    """If normalizing twice changed anything, the migration could collide with itself."""
    unstable = []
    for code_point in range(0x110000):
        if 0xD800 <= code_point <= 0xDFFF:  # surrogates are not characters
            continue
        once = normalize_username(chr(code_point))
        if normalize_username(once) != once:
            unstable.append(hex(code_point))
    assert unstable == []
