"""Bug 1: oversized numbers used to become inf and break the Today page."""

from decimal import Decimal

import pytest

from helpers import MAX_AMOUNT, parse_amount
from support import add_medication, query


@pytest.mark.parametrize("raw", ["1e400", "1E+5000", "inf", "-inf", "nan", "abc", "", "100001", "1e20"])
def test_parse_amount_rejects_invalid_or_oversized(raw):
    assert parse_amount(raw) is None


@pytest.mark.parametrize("raw", ["0", "0.01", "6.96", "100000"])
def test_parse_amount_accepts_reasonable_values(raw):
    assert parse_amount(raw) == Decimal(raw)


def test_limit_is_far_from_float_overflow():
    assert float(MAX_AMOUNT) < 1e12


def test_overflowing_dose_quantity_is_rejected_and_today_keeps_working(client):
    response = add_medication(client, quantities=("1e400",))
    assert response.status_code == 200  # form shown again with an error
    assert b"at most 100000" in response.data
    assert query("SELECT COUNT(*) AS n FROM medications")[0]["n"] == 0
    assert client.get("/").status_code == 200


def test_overflowing_stock_is_rejected(client):
    response = add_medication(client, stock="1e400")
    assert response.status_code == 200
    assert b"100000" in response.data
    assert query("SELECT COUNT(*) AS n FROM medications")[0]["n"] == 0


def test_refill_rejects_overflow_and_totals_above_the_limit(client):
    add_medication(client, stock="99990")
    huge = client.post("/medications/1/refill", data={"amount": "1e400"})
    assert huge.status_code == 200 and b"at most 100000" in huge.data
    too_much = client.post("/medications/1/refill", data={"amount": "20"})
    assert too_much.status_code == 200 and b"cannot exceed" in too_much.data
    fine = client.post("/medications/1/refill", data={"amount": "5"})
    assert fine.status_code == 302


def test_number_inputs_advertise_the_limit(client):
    add_medication(client)
    for path in ("/add-medication", "/medications/1/edit", "/medications/1/refill"):
        assert 'max="100000"' in client.get(path).get_data(as_text=True), path
