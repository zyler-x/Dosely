"""Account deletion removes the signed-in user and every record they own."""

from conftest import dosely
from support import add_medication, query


def test_deleting_the_account_removes_all_owned_data(client):
    add_medication(client)
    client.get("/")
    assert query("SELECT COUNT(*) AS count FROM intakes")[0]["count"] == 1

    response = client.post("/account/delete")

    assert response.status_code == 302 and response.location == "/login"
    login_page = client.get("/login")
    assert b"have been deleted" in login_page.data
    for table in ("intakes", "schedules", "medications", "users"):
        assert query(f"SELECT COUNT(*) AS count FROM {table}")[0]["count"] == 0, table
    # The signed-in session is gone, so protected pages ask for a login again.
    assert client.get("/").status_code == 302


def test_deleting_the_account_keeps_other_users_data(client, other_client):
    add_medication(client)
    add_medication(other_client, name="Ibuprofen")

    client.post("/account/delete")

    assert [row["username"] for row in query("SELECT username FROM users")] == ["bea"]
    assert [row["name"] for row in query("SELECT name FROM medications")] == ["Ibuprofen"]
    assert other_client.get("/").status_code == 200


def test_deleting_the_account_requires_login(clock):
    anonymous = dosely.app.test_client()

    response = anonymous.post("/account/delete")

    assert response.status_code == 302 and response.location == "/login"
