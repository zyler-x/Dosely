"""Small helpers shared by the tests (form payloads and database lookups)."""

from init_db import connect_db

EVERY_DAY = tuple(range(7))


def register(client, username="ana", password="password1"):
    return client.post(
        "/register",
        data={"name": username.title(), "username": username, "password": password, "confirmation": password},
    )


def medication_form(
    name="Metformin",
    dosage="500 mg",
    form="tablet",
    stock="30",
    stock_min="7",
    times=("8:00 AM",),
    quantities=("1",),
    days=None,
    notes="",
    **extra,
):
    """Build the POST payload of the add/edit medication forms."""
    days = days or [EVERY_DAY] * len(times)
    data = {
        "name": name,
        "dosage": dosage,
        "form": form,
        "stock_current": stock,
        "stock_min": stock_min,
        "notes": notes,
        "schedule_time[]": list(times),
        "schedule_quantity[]": list(quantities),
    }
    for index, selected in enumerate(days):
        data[f"schedule_days_{index}"] = [str(day) for day in selected]
    data.update(extra)
    return data


def add_medication(client, **kwargs):
    return client.post("/add-medication", data=medication_form(**kwargs))


def edit_medication(client, medication_id, **kwargs):
    return client.post(f"/medications/{medication_id}/edit", data=medication_form(**kwargs))


def set_status(client, intake_id, status):
    """Same request the Today page sends with fetch()."""
    return client.post(
        f"/intakes/{intake_id}/status",
        data={"status": status},
        headers={"X-Requested-With": "fetch"},
    )


def query(sql, *params):
    connection = connect_db()
    try:
        return [dict(row) for row in connection.execute(sql, params).fetchall()]
    finally:
        connection.close()


def stock(medication_id=1):
    return query("SELECT stock_current FROM medications WHERE id = ?", medication_id)[0]["stock_current"]


def intake_at(time_text="08:00", day="2026-11-19", medication_id=1):
    """The intake row of a medication at a given time (Today creates it on first visit)."""
    rows = query(
        """SELECT i.* FROM intakes AS i JOIN schedules AS s ON s.id = i.schedule_id
           WHERE s.medication_id = ? AND i.scheduled_at = ?""",
        medication_id,
        f"{day}T{time_text}",
    )
    return rows[0] if rows else None
