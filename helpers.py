import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps

from flask import redirect, render_template, session

from init_db import DB

def apology(message, code=400):
    """Render message as an apology to user."""

    def escape(s):
        """
        Escape special characters.

        https://github.com/jacebrowning/memegen#special-characters
        """
        for old, new in [
            ("-", "--"),
            (" ", "-"),
            ("_", "__"),
            ("?", "~q"),
            ("%", "~p"),
            ("#", "~h"),
            ("/", "~s"),
            ('"', "''"),
        ]:
            s = s.replace(old, new)
        return s

    return render_template("apology.html", top=code, bottom=escape(message)), code


def login_required(f):
    """
    Decorate routes to require login.

    https://flask.palletsprojects.com/en/latest/patterns/viewdecorators/
    """

    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get("user_id") is None:
            return redirect("/login")
        return f(*args, **kwargs)

    return decorated_function

def parse_amount(value):
    """Return a finite decimal amount, or None when the input is invalid."""
    try:
        amount = Decimal(value)
    except (InvalidOperation, TypeError):
        return None
    return amount if amount.is_finite() else None


def deactivate_medication_record(medication_id, user_id, effective_date=None):
    """Retire a medication while retaining its schedules and intake history."""
    effective_date = effective_date or date.today()
    effective_text = effective_date.isoformat()

    # Soft deactivation keeps source records intact so historical reports can still be rebuilt.
    with sqlite3.connect(DB) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("BEGIN IMMEDIATE")
        medication = connection.execute(
            """SELECT name FROM medications
               WHERE id = ? AND user_id = ? AND active = 1""",
            (medication_id, user_id),
        ).fetchone()
        if medication is None:
            raise LookupError

        # End any current or future schedule at retirement; older schedule versions remain unchanged.
        connection.execute(
            """UPDATE schedules SET end_date = ?
               WHERE medication_id = ? AND (end_date IS NULL OR end_date >= ?)""",
            (effective_text, medication_id, effective_text),
        )
        connection.execute(
            """UPDATE medications SET active = 0
               WHERE id = ? AND user_id = ? AND active = 1""",
            (medication_id, user_id),
        )

    return medication["name"]


def parse_time_12h(value):
    """Convert a user-entered 12-hour time to the database's 24-hour format."""
    try:
        return datetime.strptime(value.strip(), "%I:%M %p").strftime("%H:%M")
    except (AttributeError, ValueError):
        return None


def format_time_12h(value):
    """Display a database time such as 14:30 as 2:30 PM."""
    return datetime.strptime(value[:5], "%H:%M").strftime("%I:%M %p").lstrip("0")


# Dosely time bands, adapted to the schedule's local 24-hour database time.
def format_time_band(value):
    hour = int(value[:2])
    if hour < 6:
        return "Overnight (12:00 AM–5:59 AM)"
    if hour < 12:
        return "Morning (6:00 AM–11:59 AM)"
    if hour < 18:
        return "Afternoon (12:00 PM–5:59 PM)"
    return "Evening (6:00 PM–11:59 PM)"


def escape_ical_text(value):
    """Escape plain text fields for iCalendar output."""
    # Based on RFC 5545 TEXT escaping, adapted for Dosely medication names and reminder notes.
    return (
        str(value or "")
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace("\r", "\\n")
    )


def fold_ical_line(value):
    """Fold an iCalendar content line to the RFC's 75-octet limit."""
    # Based on RFC 5545 content-line folding; UTF-8 characters remain intact across folds.
    result = []
    current = ""
    octets = 0
    for character in value:
        size = len(character.encode("utf-8"))
        if octets + size > 75:
            result.append(current)
            current = " "
            octets = 1
        current += character
        octets += size
    result.append(current)
    return "\r\n".join(result)


def parse_schedule_form(form):
    """Validate repeated dose-time, amount, and weekday controls."""
    submitted_times = form.getlist("schedule_time[]")
    submitted_amounts = form.getlist("schedule_quantity[]")
    row_count = max(len(submitted_times), len(submitted_amounts))
    errors = []
    display_rows = []
    parsed_rows = []

    if row_count == 0:
        return [], [], ["Add at least one dose time."]
    if row_count > 12:
        errors.append("A medication can have up to 12 dose times per day.")

    for index in range(min(row_count, 12)):
        time_value = submitted_times[index].strip() if index < len(submitted_times) else ""
        amount_value = submitted_amounts[index].strip() if index < len(submitted_amounts) else ""
        selected_days = form.getlist(f"schedule_days_{index}")
        days = sorted({int(day) for day in selected_days if day.isdigit() and 0 <= int(day) <= 6})
        display_rows.append({
            "time": time_value,
            "quantity": amount_value,
            "weekdays": [str(day) for day in days],
        })

        time_24h = parse_time_12h(time_value)
        amount = parse_amount(amount_value)
        if time_24h is None:
            errors.append(f"Enter a valid time for dose {index + 1}, such as 8:00 AM.")
        if amount is None or amount <= 0:
            errors.append(f"Enter an amount greater than zero for dose {index + 1}.")
        if not days:
            errors.append(f"Choose at least one day for dose {index + 1}.")

        if time_24h is not None and amount is not None and amount > 0 and days:
            parsed_rows.append({
                "time": time_24h,
                "quantity": float(amount),
                "weekdays": ",".join(str(day) for day in days),
                "days": days,
            })

    for index, row in enumerate(parsed_rows):
        for other in parsed_rows[:index]:
            if row["time"] == other["time"] and set(row["days"]) & set(other["days"]):
                errors.append("Dose times cannot overlap on the same day. Combine their amounts in one row.")
                break

    return display_rows, parsed_rows, errors

# Dosely intake logic, extracted from app.py and adapted to use one
# SQLite transaction for the intake status and medication stock update.
def set_intake_status(intake_id, user_id, requested_status):
    """Change an intake's status and adjust stock.

    Raises LookupError (not found / not yours) or ValueError (rule broken).
    Returns the medication name.
    """
    with sqlite3.connect(str(DB)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("BEGIN IMMEDIATE")
        intake = connection.execute(
            """SELECT i.status, i.quantity, i.scheduled_at,
                      m.id AS medication_id, m.name
               FROM intakes AS i
               JOIN schedules AS s ON s.id = i.schedule_id
               JOIN medications AS m ON m.id = s.medication_id
               WHERE i.id = ? AND m.user_id = ? AND m.active = 1""",
            (intake_id, user_id),
        ).fetchone()
        if intake is None:
            raise LookupError

        previous_status = intake["status"]
        if requested_status == previous_status:
            return intake["name"]

        now = datetime.now()
        if intake["scheduled_at"][:10] != now.date().isoformat():
            raise ValueError("Only today's doses can be changed.")

        quantity = float(intake["quantity"])
        logged_at = now.isoformat(timespec="minutes") if requested_status != "pending" else None
        changed = connection.execute(
            "UPDATE intakes SET status = ?, logged_at = ? WHERE id = ? AND status = ?",
            (requested_status, logged_at, intake_id, previous_status),
        )
        if changed.rowcount == 0:
            raise ValueError("This dose was just updated. Please refresh.")

        if previous_status == "taken":
            connection.execute(
                "UPDATE medications SET stock_current = stock_current + ? WHERE id = ? AND user_id = ?",
                (quantity, intake["medication_id"], user_id),
            )
        elif requested_status == "taken":
            connection.execute(
                "UPDATE medications SET stock_current = MAX(0, stock_current - ?) WHERE id = ? AND user_id = ?",
                (quantity, intake["medication_id"], user_id),
            )

        return intake["name"]


# Dosely card data was adapted from the dashboard query so fetch updates
# render the same labels and schedule time as the full page.
def get_intake_view(db, intake_id, user_id):
    rows = db.execute(
        """SELECT i.id, i.status, i.quantity, i.scheduled_at,
                  s.time, m.name, m.dosage, m.form, m.notes AS medication_notes
           FROM intakes AS i
           JOIN schedules AS s ON s.id = i.schedule_id
           JOIN medications AS m ON m.id = s.medication_id
           WHERE i.id = ? AND m.user_id = ? AND m.active = 1""",
        intake_id,
        user_id,
    )
    if not rows:
        raise LookupError

    intake = rows[0]
    quantity = float(intake["quantity"])
    intake["quantity_label"] = str(int(quantity)) if quantity.is_integer() else f"{quantity:g}"
    intake["time_label"] = format_time_12h(intake["time"])
    intake["medication_name"] = intake["name"]
    intake["care_note"] = intake["medication_notes"] or "No care note added."
    intake["unit_label"] = intake["form"] or "dose"
    intake["unit_plural_label"] = intake["unit_label"] if intake["unit_label"].endswith("s") else f"{intake['unit_label']}s"
    intake["time_band_label"] = format_time_band(intake["time"])
    scheduled_datetime = datetime.strptime(str(intake["scheduled_at"])[:16], "%Y-%m-%dT%H:%M")
    intake["is_overdue"] = intake["status"] == "pending" and scheduled_datetime < datetime.now()
    medication = {"name": intake["name"], "form": intake["form"]}
    return intake, medication


# Dosely report calculations, adapted to the versioned schedule and
# intake tables. Missing overdue intake rows are calculated here and never saved.
def build_adherence_report(db, user_id, start_date, end_date, now=None):
    now = now or datetime.now()
    today = now.date()
    start_text = start_date.isoformat()
    end_text = end_date.isoformat()
    next_day_text = (end_date + timedelta(days=1)).isoformat()
    weekday_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

    medications = db.execute(
        """SELECT id, name, dosage, form, stock_current, active
           FROM medications AS medication
           WHERE user_id = ?
             AND (
               active = 1
               OR EXISTS (
                 SELECT 1 FROM schedules AS historical_schedule
                 WHERE historical_schedule.medication_id = medication.id
                   AND historical_schedule.start_date <= ?
                   AND (historical_schedule.end_date IS NULL OR historical_schedule.end_date >= ?)
               )
             )
           ORDER BY name COLLATE NOCASE""",
        user_id,
        end_text,
        start_text,
    )
    medications_by_id = {}
    for medication in medications:
        medication.update({
            "taken": 0,
            "skipped": 0,
            "unlogged": 0,
            "schedules": [],
        })
        medication["stock_label"] = f"{float(medication['stock_current']):g}"
        medication["stock_unit"] = medication["form"] or "dose"
        if medication["stock_label"] == "1":
            medication["stock_unit_label"] = medication["stock_unit"]
        else:
            unit = medication["stock_unit"]
            medication["stock_unit_label"] = unit if unit.endswith("s") else f"{unit}s"
        medications_by_id[medication["id"]] = medication

    schedule_rows = db.execute(
        """SELECT s.id, s.medication_id, s.time, s.weekdays, s.quantity,
                  s.start_date, s.end_date
           FROM schedules AS s
           JOIN medications AS m ON m.id = s.medication_id
           WHERE m.user_id = ?
             AND s.start_date <= ? AND (s.end_date IS NULL OR s.end_date >= ?)
           ORDER BY s.time, s.start_date""",
        user_id,
        end_text,
        start_text,
    )
    schedules = []
    for schedule in schedule_rows:
        try:
            days = sorted({
                int(value.strip())
                for value in (schedule["weekdays"] or "").split(",")
                if value.strip().isdigit() and 0 <= int(value.strip()) <= 6
            })
        except (AttributeError, ValueError):
            days = []
        schedule["days"] = set(days)
        schedule["days_label"] = ", ".join(weekday_names[day] for day in days) or "No days selected"
        schedule["time_label"] = format_time_12h(schedule["time"])
        quantity = float(schedule["quantity"])
        schedule["quantity_label"] = f"{quantity:g}"
        schedule["start_label"] = str(schedule["start_date"])[:10]
        schedule["end_label"] = str(schedule["end_date"])[:10] if schedule["end_date"] else "Ongoing"
        schedules.append(schedule)
        medication = medications_by_id.get(schedule["medication_id"])
        if medication is not None:
            medication["schedules"].append(schedule)

    # Current supply duration uses schedules in force today, independent of the report period.
    current_schedule_rows = db.execute(
        """SELECT s.medication_id, s.quantity, s.weekdays
           FROM schedules AS s
           JOIN medications AS m ON m.id = s.medication_id
           WHERE m.user_id = ? AND m.active = 1
             AND s.start_date <= ? AND (s.end_date IS NULL OR s.end_date >= ?)""",
        user_id,
        today.isoformat(),
        today.isoformat(),
    )
    daily_quantity_by_medication = {medication_id: 0.0 for medication_id in medications_by_id}
    for schedule in current_schedule_rows:
        try:
            days_count = len({
                int(value.strip())
                for value in (schedule["weekdays"] or "").split(",")
                if value.strip().isdigit() and 0 <= int(value.strip()) <= 6
            })
        except (AttributeError, ValueError):
            days_count = 0
        medication_id = schedule["medication_id"]
        if medication_id in daily_quantity_by_medication:
            daily_quantity_by_medication[medication_id] += float(schedule["quantity"]) * days_count / 7

    for medication_id, medication in medications_by_id.items():
        daily_quantity = daily_quantity_by_medication[medication_id]
        medication["days_left"] = (
            round(max(0.0, float(medication["stock_current"])) / daily_quantity, 1)
            if daily_quantity > 0
            else None
        )
        # Dosely's default low-stock indicator is fewer than seven scheduled days remaining.
        medication["stock_status"] = (
            "Discontinued" if not medication["active"]
            else "Stock low" if medication["days_left"] is not None and medication["days_left"] < 7
            else "Stock OK" if medication["days_left"] is not None
            else "Not calculated"
        )
        medication["days_left_label"] = (
            f"{medication['days_left']:g} days"
            if medication["days_left"] is not None
            else "Not applicable" if not medication["active"]
            else "Not calculated"
        )

    intake_rows = db.execute(
        """SELECT i.id, i.schedule_id, i.scheduled_at, i.status, i.quantity,
                  m.id AS medication_id, m.name AS medication_name
           FROM intakes AS i
           JOIN schedules AS s ON s.id = i.schedule_id
           JOIN medications AS m ON m.id = s.medication_id
           WHERE m.user_id = ?
             AND i.scheduled_at >= ? AND i.scheduled_at < ?
           ORDER BY i.scheduled_at, m.name COLLATE NOCASE""",
        user_id,
        f"{start_text}T00:00",
        f"{next_day_text}T00:00",
    )
    intakes_by_schedule_time = {
        (intake["schedule_id"], intake["scheduled_at"]): intake
        for intake in intake_rows
    }

    daily_rows = []
    daily_by_date = {}
    cursor_date = start_date
    while cursor_date <= end_date:
        day_row = {
            "date": cursor_date,
            "date_label": cursor_date.strftime("%a, %b ") + str(cursor_date.day),
            "taken": 0,
            "skipped": 0,
            "unlogged": 0,
            "upcoming": 0,
        }
        daily_rows.append(day_row)
        daily_by_date[cursor_date] = day_row
        cursor_date += timedelta(days=1)

    totals = {"taken": 0, "skipped": 0, "unlogged": 0, "upcoming": 0}
    # Inspired by the user's time-band table reference; counts use Dosely's scheduled outcomes.
    missed_by_period = [
        {"label": "Night (00:00-05:59)", "expected": 0, "taken": 0, "missed": 0},
        {"label": "Morning (06:00-11:59)", "expected": 0, "taken": 0, "missed": 0},
        {"label": "Afternoon (12:00-17:59)", "expected": 0, "taken": 0, "missed": 0},
        {"label": "Evening (18:00-23:59)", "expected": 0, "taken": 0, "missed": 0},
    ]
    for schedule in schedules:
        medication = medications_by_id.get(schedule["medication_id"])
        if medication is None or not schedule["days"]:
            continue
        active_start = max(start_date, date.fromisoformat(str(schedule["start_date"])[:10]))
        active_end = min(
            end_date,
            date.fromisoformat(str(schedule["end_date"])[:10]) if schedule["end_date"] else end_date,
        )
        scheduled_time = datetime.strptime(schedule["time"][:5], "%H:%M").time()

        occurrence_date = active_start
        while occurrence_date <= active_end:
            if occurrence_date.weekday() in schedule["days"]:
                scheduled_at = f"{occurrence_date.isoformat()}T{schedule['time'][:5]}"
                scheduled_datetime = datetime.combine(occurrence_date, scheduled_time)
                day_row = daily_by_date[occurrence_date]
                intake = intakes_by_schedule_time.get((schedule["id"], scheduled_at))
                if intake and intake["status"] in {"taken", "skipped"}:
                    status = intake["status"]
                elif scheduled_datetime >= now:
                    totals["upcoming"] += 1
                    day_row["upcoming"] += 1
                    status = None
                else:
                    status = "unlogged"

                if status:
                    totals[status] += 1
                    day_row[status] += 1
                    medication[status] += 1
                    period = missed_by_period[scheduled_time.hour // 6]
                    period["expected"] += 1
                    if status == "taken":
                        period["taken"] += 1
                    else:
                        period["missed"] += 1
            occurrence_date += timedelta(days=1)

    due_total = totals["taken"] + totals["skipped"] + totals["unlogged"]
    taken_rate = round(totals["taken"] / due_total * 100) if due_total else None
    # Original Dosely report metric, calculated from the scheduled dose outcomes for each medication.
    for medication in medications_by_id.values():
        medication_due = medication["taken"] + medication["skipped"] + medication["unlogged"]
        medication["due_total"] = medication_due
        medication["taken_rate"] = round(medication["taken"] / medication_due * 100) if medication_due else None
    max_missed = max((period["missed"] for period in missed_by_period), default=0)
    most_missed_periods = [period["label"] for period in missed_by_period if period["missed"] == max_missed and max_missed > 0]

    for day_row in daily_rows:
        day_row["due"] = day_row["taken"] + day_row["skipped"] + day_row["unlogged"]
        day_row["taken_rate"] = round(day_row["taken"] / day_row["due"] * 100) if day_row["due"] else None

    return {
        "medications": list(medications_by_id.values()),
        "totals": totals,
        "due_total": due_total,
        "taken_rate": taken_rate,
        "daily_rows": daily_rows,
        "time_of_day_rows": missed_by_period,
        "most_missed_periods": most_missed_periods,
        "max_missed_period_count": max_missed,
    }
