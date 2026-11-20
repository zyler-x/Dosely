"""Bug 3: Today, Medications and Report must agree on what 'low stock' means."""

from datetime import date

import pytest

from helpers import build_adherence_report, get_low_stock_medications
from support import EVERY_DAY, add_medication


def three_views(client, db):
    """Is the medication low on Today, on Medications and in the report?"""
    today_page = client.get("/").get_data(as_text=True)
    medications_page = client.get("/medications").get_data(as_text=True)
    report = build_adherence_report(db, 1, date(2026, 11, 13), date(2026, 11, 19))
    return {
        "today": "Medication running low" in today_page,
        "today_helper": bool(get_low_stock_medications(db, 1, date(2026, 11, 19))),
        "medications": "Stock low" in medications_page,
        "report": report["medications"][0]["stock_status"] == "Stock low",
    }


CASES = [
    # stock, dose qty, days of the week, threshold (days), is it low?
    pytest.param("6.96", "1", EVERY_DAY, "7", True, id="just-below-threshold"),          # report used to round it to 7.0
    pytest.param("7", "1", EVERY_DAY, "7", False, id="exactly-at-threshold"),
    pytest.param("9", "3", (0, 1, 2), "7", False, id="float-noise-9-over-9-per-week"),   # 6.999999999999999 before
    pytest.param("18", "3", (0, 1, 2), "14", False, id="float-noise-14-days"),
    pytest.param("3", "1", EVERY_DAY, "7", True, id="clearly-low"),
    pytest.param("20", "1", EVERY_DAY, "7", False, id="clearly-fine"),
]


@pytest.mark.parametrize("stock,quantity,days,threshold,expected_low", CASES)
def test_all_views_agree(client, db, stock, quantity, days, threshold, expected_low):
    add_medication(client, stock=stock, quantities=(quantity,), days=[days], stock_min=threshold)
    views = three_views(client, db)
    assert set(views.values()) == {expected_low}, views


def test_report_still_shows_days_left_rounded_for_display(client, db):
    add_medication(client, stock="6.96", stock_min="7")
    medication = build_adherence_report(db, 1, date(2026, 11, 13), date(2026, 11, 19))["medications"][0]
    assert medication["days_left"] == 7.0
    assert medication["stock_status"] == "Stock low"


def test_medication_without_schedule_usage_is_never_low(client, db):
    add_medication(client, stock="0", stock_min="7", days=[(0,)])  # one day a week still has usage
    assert three_views(client, db)["medications"] is True
