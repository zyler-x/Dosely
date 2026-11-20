"""Regression tests for the stock rules documented in the README."""

from support import add_medication, intake_at, set_status, stock


def open_today(client, **kwargs):
    add_medication(client, **kwargs)
    client.get("/")  # Today creates the day's intakes
    return intake_at("08:00")["id"]


def test_take_skip_undo_restore_exactly_what_was_removed(client):
    intake_id = open_today(client, stock="2", quantities=("1.5",))
    steps = [("taken", 0.5), ("taken", 0.5), ("skipped", 2.0), ("taken", 0.5), ("pending", 2.0)]
    for status, expected_stock in steps:
        assert set_status(client, intake_id, status).status_code == 200
        assert stock() == expected_stock, status


def test_taking_with_short_stock_deducts_only_what_exists_and_undo_restores_it(client):
    intake_id = open_today(client, stock="0.5", quantities=("1.5",))
    set_status(client, intake_id, "taken")
    assert stock() == 0.0
    assert intake_at("08:00")["stock_deducted"] == 0.5
    set_status(client, intake_id, "pending")
    assert stock() == 0.5


def test_logging_the_same_status_twice_deducts_once(client):
    intake_id = open_today(client, stock="10")
    set_status(client, intake_id, "taken")
    set_status(client, intake_id, "taken")
    assert stock() == 9.0
