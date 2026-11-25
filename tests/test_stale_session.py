"""An account deleted from one device must stop working in every browser still signed in to it."""

from conftest import dosely
from support import add_medication, medication_form, query, register


def second_browser(username="ana"):
    """Another device signed in to the same account as the `client` fixture."""
    browser = dosely.app.test_client()
    response = browser.post("/login", data={"username": username, "password": "password1"})
    assert response.status_code == 302
    return browser


def test_both_devices_work_before_the_deletion(client):
    other = second_browser()
    assert client.get("/").status_code == 200
    assert other.get("/").status_code == 200


def test_the_other_device_is_signed_out_after_the_account_is_deleted(client):
    other = second_browser()
    client.post("/account/delete")

    for path in ("/", "/medications", "/report", "/medications/calendar.ics", "/add-medication"):
        response = other.get(path)
        assert response.status_code == 302 and response.location == "/login", path


def test_the_person_is_told_why_they_land_on_the_sign_in_page(client):
    other = second_browser()
    client.post("/account/delete")

    page = other.get("/", follow_redirects=True)

    assert page.status_code == 200 and b"That account no longer exists" in page.data


def test_the_sign_in_page_does_not_bounce_a_stale_session_back_and_forth(client):
    other = second_browser()
    client.post("/account/delete")

    response = other.get("/login")

    assert response.status_code == 200  # shown, not redirected to "/" and back


def test_saving_from_a_stale_session_redirects_instead_of_failing(client):
    other = second_browser()
    client.post("/account/delete")

    response = other.post("/add-medication", data=medication_form())

    assert response.status_code == 302 and response.location == "/login"  # it used to be /errors/500
    assert query("SELECT COUNT(*) AS n FROM medications")[0]["n"] == 0


def test_an_old_session_never_becomes_a_newer_account_with_the_same_username(client):
    other = second_browser()
    client.post("/account/delete")
    newcomer = dosely.app.test_client()
    register(newcomer, "ana")
    add_medication(newcomer, name="Private")

    assert query("SELECT id FROM users")[0]["id"] > 1  # ids are never reused
    assert other.get("/medications").location == "/login"
    assert b"Private" not in other.get("/", follow_redirects=True).data


def test_static_files_do_not_depend_on_the_account(client):
    other = second_browser()
    client.post("/account/delete")

    assert other.get("/static/css/output.css").status_code == 200
