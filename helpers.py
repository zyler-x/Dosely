from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps

from flask import redirect, render_template, session

from init_db import db_transaction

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

# Upper bound for stock, dose amounts and day thresholds. Far above any real value and far
# below float overflow: "1e400" is a finite Decimal but float() turns it into inf, which
# SQLite cannot bind (it used to make the Today page fail with a 500).
MAX_AMOUNT = Decimal("100000")

# Absorbs float noise when comparing days left with a threshold (6.999999999999999 vs 7).
LOW_STOCK_EPSILON = 1e-9


def parse_amount(value, maximum=MAX_AMOUNT):
    """Return a finite decimal amount no larger than `maximum`, or None when invalid."""
    try:
        amount = Decimal(value)
    except (InvalidOperation, TypeError):
        return None
    if not amount.is_finite() or amount > maximum:
        return None
    return amount


# Yesterday's doses can still be logged until this time of day. Someone who takes a 11 PM
# dose and logs it at 12:10 AM must not lose it; later than this, "today" is the only day.
LATE_LOGGING_UNTIL = time(6, 0)


def late_logging_date(now=None):
    """Yesterday's date while the after-midnight window is open, otherwise None."""
    now = now or datetime.now()
    return now.date() - timedelta(days=1) if now.time() < LATE_LOGGING_UNTIL else None


def late_logging_cutoff_label():
    return format_time_12h(LATE_LOGGING_UNTIL.strftime("%H:%M"))


def is_dose_expected(start_date, start_time, day, dose_time):
    """Whether a schedule expects the dose at `dose_time` ("HH:MM") on `day`.

    A schedule added at 5:00 PM does not expect its 8:00 AM dose that same day: the first
    day only counts doses from `start_time` on (None means the whole day).
    """
    start_text = str(start_date)[:10]
    day_text = day.isoformat()
    if day_text != start_text:
        return day_text > start_text
    return not start_time or str(dose_time)[:5] >= str(start_time)[:5]


def parse_weekdays(value):
    """Return the sorted valid weekday numbers (0 = Monday) in a stored 'weekdays' string."""
    return sorted({
        int(part.strip())
        for part in str(value or "").split(",")
        if part.strip().isdigit() and 0 <= int(part.strip()) <= 6
    })


def weekly_usage_by_medication(db, user_id, today):
    """Units each active medication uses per week, from the schedules in force on `today`."""
    today_text = today.isoformat()
    rows = db.execute(
        """SELECT s.medication_id, s.quantity, s.weekdays
           FROM schedules AS s
           JOIN medications AS m ON m.id = s.medication_id
           WHERE m.user_id = ? AND m.active = 1
             AND s.start_date <= ? AND (s.end_date IS NULL OR s.end_date >= ?)""",
        user_id,
        today_text,
        today_text,
    )
    usage = {}
    for row in rows:
        days_count = len(parse_weekdays(row["weekdays"]))
        usage[row["medication_id"]] = usage.get(row["medication_id"], 0.0) + float(row["quantity"]) * days_count
    return usage


def calculate_days_left(stock, weekly_usage):
    """Calendar days the stock lasts at the current usage, or None when nothing is scheduled.

    Single source of truth for Today, Medications and the report. It is computed as
    stock * 7 / weekly_usage rather than stock / (weekly_usage / 7) so exact cases (9 units
    at 9 per week) give exactly 7.0 instead of 6.999999999999999.
    """
    if weekly_usage <= 0:
        return None
    return max(0.0, float(stock)) * 7 / weekly_usage


def is_low_stock(days_left, threshold_days):
    """True when the days left are below the threshold. Compare unrounded values."""
    return days_left is not None and days_left < float(threshold_days or 0) - LOW_STOCK_EPSILON


def deactivate_medication_record(medication_id, user_id, effective_date=None):
    """Retire a medication while retaining today's doses and all history.

    Deactivation takes effect tomorrow: today's schedule stays in force so any
    remaining doses can still be marked until midnight.
    """
    effective_date = effective_date or date.today()
    effective_text = effective_date.isoformat()

    # Soft deactivation keeps source records intact so historical reports can still be rebuilt.
    with db_transaction() as connection:
        medication = connection.execute(
            """SELECT name FROM medications
               WHERE id = ? AND user_id = ? AND active = 1""",
            (medication_id, user_id),
        ).fetchone()
        if medication is None:
            raise LookupError

        # Today stays available; the schedule stops at the end of today.
        connection.execute(
            """UPDATE schedules SET end_date = ?
               WHERE medication_id = ? AND start_date <= ?
                 AND (end_date IS NULL OR end_date >= ?)""",
            (effective_text, medication_id, effective_text, effective_text),
        )
        # A future schedule that never became active can be removed safely.
        connection.execute(
            """DELETE FROM schedules
               WHERE medication_id = ? AND start_date > ?
                 AND NOT EXISTS (SELECT 1 FROM intakes WHERE intakes.schedule_id = schedules.id)""",
            (medication_id, effective_text),
        )
        connection.execute(
            """UPDATE medications SET active = 0
               WHERE id = ? AND user_id = ? AND active = 1""",
            (medication_id, user_id),
        )

    return medication["name"]


def delete_user_account(user_id):
    """Permanently delete a user and every medication record they own.

    Children are removed first because the schema has no ON DELETE CASCADE and
    foreign keys are enforced. Returns the deleted user's display name.
    """
    with db_transaction() as connection:
        user = connection.execute(
            "SELECT name FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if user is None:
            raise LookupError

        connection.execute(
            """DELETE FROM intakes
               WHERE schedule_id IN (
                 SELECT s.id FROM schedules AS s
                 JOIN medications AS m ON m.id = s.medication_id
                 WHERE m.user_id = ?
               )""",
            (user_id,),
        )
        connection.execute(
            """DELETE FROM schedules
               WHERE medication_id IN (
                 SELECT id FROM medications WHERE user_id = ?
               )""",
            (user_id,),
        )
        connection.execute("DELETE FROM medications WHERE user_id = ?", (user_id,))
        connection.execute("DELETE FROM users WHERE id = ?", (user_id,))

    return user["name"]


def parse_time_12h(value):
    """Convert a user-entered 12-hour time to the database's 24-hour format."""
    try:
        return datetime.strptime(value.strip(), "%I:%M %p").strftime("%H:%M")
    except (AttributeError, ValueError):
        return None


def format_time_12h(value):
    """Display a database time such as 14:30 as 2:30 PM."""
    return datetime.strptime(value[:5], "%H:%M").strftime("%I:%M %p").lstrip("0")


# Part-of-day label for a dose card, from the 24-hour "HH:MM" value stored in the database.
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
    # RFC 5545 section 3.3.11 (TEXT): backslash, semicolon, comma and newlines must be escaped.
    # https://datatracker.ietf.org/doc/html/rfc5545#section-3.3.11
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
    # RFC 5545 section 3.1: lines longer than 75 octets are folded as CRLF + space. Length is counted
    # in UTF-8 bytes and a character is never split across two lines.
    # https://datatracker.ietf.org/doc/html/rfc5545#section-3.1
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
            errors.append(f"Enter an amount greater than zero and at most {int(MAX_AMOUNT)} for dose {index + 1}.")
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


def _normalize_weekdays(value):
    return ",".join(str(day) for day in parse_weekdays(value))


def _schedule_key(time_value, quantity):
    return (str(time_value)[:5], round(float(quantity), 6))


def _insert_schedule(connection, medication_id, schedule, start_date, start_time=None):
    cursor = connection.execute(
        """INSERT INTO schedules (medication_id, time, weekdays, quantity, start_date, start_time)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (
            medication_id,
            schedule["time"],
            schedule["weekdays"],
            schedule["quantity"],
            start_date.isoformat(),
            start_time,
        ),
    )
    return cursor.lastrowid


def _new_row_start_time(current, slot, today, now_time):
    """From what time of day today a schedule row created now expects its doses.

    A time of day that already existed keeps the expectation it had (changing the amount or
    the weekdays must not hide a dose that is due, nor revive one that was never expected).
    A brand-new time of day starts now. None means the whole day.
    """
    same_slot = [row for row in current if row["key"][0] == slot]
    if not same_slot:
        return now_time
    boundaries = []
    for row in same_slot:
        if str(row["start_date"])[:10] != today.isoformat() or not row["start_time"]:
            return None  # that time of day already expected today's dose from the start
        boundaries.append(row["start_time"])
    return min(boundaries)


def _ensure_schedule_intake(connection, schedule_id, schedule, today, start_date, start_time):
    if today.weekday() not in schedule["days"]:
        return
    if not is_dose_expected(start_date, start_time, today, schedule["time"]):
        return
    scheduled_at = f"{today.isoformat()}T{schedule['time']}"
    connection.execute(
        """INSERT OR IGNORE INTO intakes (schedule_id, scheduled_at, status, quantity)
           VALUES (?, ?, 'pending', ?)""",
        (schedule_id, scheduled_at, schedule["quantity"]),
    )
    connection.execute(
        """UPDATE intakes SET quantity = ?
           WHERE schedule_id = ? AND substr(scheduled_at, 1, 10) = ?
             AND status = 'pending'""",
        (schedule["quantity"], schedule_id, today.isoformat()),
    )


def _close_or_remove_schedule(connection, schedule, today):
    """Retire a schedule without leaving dead date ranges behind."""
    start_date = date.fromisoformat(str(schedule["start_date"])[:10])
    if start_date < today:
        connection.execute(
            "UPDATE schedules SET end_date = ? WHERE id = ?",
            ((today - timedelta(days=1)).isoformat(), schedule["id"]),
        )
        return

    # The schedule never existed before today, so it can go away entirely.
    connection.execute("DELETE FROM intakes WHERE schedule_id = ?", (schedule["id"],))
    connection.execute("DELETE FROM schedules WHERE id = ?", (schedule["id"],))


def _today_intakes_by_schedule(connection, schedule_ids, today_text):
    if not schedule_ids:
        return {}
    placeholders = ",".join("?" for _ in schedule_ids)
    rows = connection.execute(
        f"""SELECT id, schedule_id, status, quantity
            FROM intakes
            WHERE schedule_id IN ({placeholders})
              AND substr(scheduled_at, 1, 10) = ?""",
        (*schedule_ids, today_text),
    ).fetchall()
    by_schedule = {}
    for row in rows:
        by_schedule.setdefault(row["schedule_id"], []).append(row)
    return by_schedule


def _reconcile_schedules(connection, medication_id, parsed_schedules, today, now_time=None):
    """Reconcile today's schedules by time and quantity, never by row position.

    Identical rows are reused, changed rows become new versions, and an intake
    already logged today is never moved to another time. If such a dose would
    disappear, a ValueError tells the user to undo it first.
    """
    today_text = today.isoformat()
    current_rows = connection.execute(
        """SELECT id, time, quantity, weekdays, start_date, start_time
           FROM schedules
           WHERE medication_id = ? AND start_date <= ?
             AND (end_date IS NULL OR end_date >= ?)
           ORDER BY time, id""",
        (medication_id, today_text, today_text),
    ).fetchall()
    current = []
    for row in current_rows:
        schedule = dict(row)
        schedule["weekdays"] = _normalize_weekdays(schedule["weekdays"])
        schedule["key"] = _schedule_key(schedule["time"], schedule["quantity"])
        current.append(schedule)

    today_intakes = _today_intakes_by_schedule(
        connection,
        [schedule["id"] for schedule in current],
        today_text,
    )
    used_ids = set()
    blocked_times = []

    for desired in parsed_schedules:
        desired["weekdays"] = _normalize_weekdays(desired["weekdays"])
        desired_key = _schedule_key(desired["time"], desired["quantity"])
        exact_match = next(
            (
                schedule
                for schedule in current
                if schedule["id"] not in used_ids
                and schedule["key"] == desired_key
                and schedule["weekdays"] == desired["weekdays"]
            ),
            None,
        )
        matched = exact_match or next(
            (
                schedule
                for schedule in current
                if schedule["id"] not in used_ids and schedule["key"] == desired_key
            ),
            None,
        )

        if matched is None:
            start_time = _new_row_start_time(current, desired_key[0], today, now_time)
            schedule_id = _insert_schedule(connection, medication_id, desired, today, start_time)
            _ensure_schedule_intake(connection, schedule_id, desired, today, today, start_time)
            continue

        used_ids.add(matched["id"])
        intakes_today = today_intakes.get(matched["id"], [])
        completed_today = [
            intake for intake in intakes_today if intake["status"] in {"taken", "skipped"}
        ]
        today_is_scheduled = today.weekday() in desired["days"]

        if exact_match is not None:
            _ensure_schedule_intake(
                connection, matched["id"], desired, today, matched["start_date"], matched["start_time"]
            )
            continue

        # Same time and amount, but different weekdays: start a new version.
        if completed_today and not today_is_scheduled:
            blocked_times.append(format_time_12h(desired["time"]))
            continue

        start_time = _new_row_start_time(current, desired_key[0], today, now_time)
        schedule_id = _insert_schedule(connection, medication_id, desired, today, start_time)
        if today_is_scheduled and intakes_today:
            connection.execute(
                """UPDATE intakes SET schedule_id = ?
                   WHERE schedule_id = ? AND substr(scheduled_at, 1, 10) = ?""",
                (schedule_id, matched["id"], today_text),
            )
        else:
            connection.execute(
                """DELETE FROM intakes
                   WHERE schedule_id = ? AND substr(scheduled_at, 1, 10) = ?
                     AND status = 'pending'""",
                (matched["id"], today_text),
            )
        _close_or_remove_schedule(connection, matched, today)
        _ensure_schedule_intake(connection, schedule_id, desired, today, today, start_time)

    for schedule in current:
        if schedule["id"] in used_ids:
            continue
        intakes_today = today_intakes.get(schedule["id"], [])
        completed_today = [
            intake for intake in intakes_today if intake["status"] in {"taken", "skipped"}
        ]
        if completed_today:
            blocked_times.append(format_time_12h(schedule["time"]))
            continue
        connection.execute(
            """DELETE FROM intakes
               WHERE schedule_id = ? AND substr(scheduled_at, 1, 10) = ?""",
            (schedule["id"], today_text),
        )
        _close_or_remove_schedule(connection, schedule, today)

    if blocked_times:
        unique_times = ", ".join(sorted(set(blocked_times)))
        raise ValueError(
            "This change removes or changes a dose already logged today "
            f"({unique_times}). Undo it on Today first, then save the schedule again."
        )


def create_medication_record(
    user_id,
    name,
    dosage,
    form,
    stock_current,
    stock_min,
    notes,
    parsed_schedules,
    start_date=None,
):
    """Create a medication and all of its schedules in one transaction.

    Doses scheduled earlier than the moment of creation, on that same day, are not expected.
    """
    now = datetime.now()
    start_date = start_date or now.date()
    start_time = now.strftime("%H:%M") if start_date == now.date() else None
    with db_transaction() as connection:
        cursor = connection.execute(
            """INSERT INTO medications
                   (user_id, name, dosage, form, stock_current, stock_min, notes, active)
               VALUES (?, ?, ?, ?, ?, ?, ?, 1)""",
            (user_id, name, dosage, form, float(stock_current), float(stock_min), notes),
        )
        medication_id = cursor.lastrowid
        for schedule in parsed_schedules:
            _insert_schedule(connection, medication_id, schedule, start_date, start_time)
        return medication_id


def update_medication_record(
    medication_id,
    user_id,
    name,
    dosage,
    form,
    stock_current,
    stock_min,
    notes,
    parsed_schedules,
    today=None,
):
    """Update a medication and reconcile its schedule in one transaction.

    stock_current=None leaves the stored stock untouched (the edit form was saved without
    the person changing it, so a stale form value must not overwrite doses logged since).
    """
    now = datetime.now()
    today = today or now.date()
    now_time = now.strftime("%H:%M") if today == now.date() else None
    with db_transaction() as connection:
        medication = connection.execute(
            "SELECT id FROM medications WHERE id = ? AND user_id = ? AND active = 1",
            (medication_id, user_id),
        ).fetchone()
        if medication is None:
            raise LookupError

        connection.execute(
            """UPDATE medications
               SET name = ?, dosage = ?, form = ?, stock_current = COALESCE(?, stock_current),
                   stock_min = ?, notes = ?
               WHERE id = ? AND user_id = ?""",
            (
                name,
                dosage,
                form,
                float(stock_current) if stock_current is not None else None,
                float(stock_min),
                notes,
                medication_id,
                user_id,
            ),
        )
        _reconcile_schedules(connection, medication_id, parsed_schedules, today, now_time)


# Change a dose's status and the medication's stock in one SQLite transaction, so the two can
# never get out of sync.
def set_intake_status(intake_id, user_id, requested_status):
    """Change an intake's status and adjust stock.

    Raises LookupError (not found / not yours) or ValueError (rule broken).
    Returns the medication name.
    """
    now = datetime.now()
    today_text = now.date().isoformat()
    late_date = late_logging_date(now)
    with db_transaction() as connection:
        # The schedule must have been in force on the dose's own day (not "today"): a
        # schedule edited after midnight is closed as of yesterday, but yesterday's
        # doses stay loggable during the grace window.
        intake = connection.execute(
            """SELECT i.status, i.quantity, i.stock_deducted, i.scheduled_at,
                      m.id AS medication_id, m.name
               FROM intakes AS i
               JOIN schedules AS s ON s.id = i.schedule_id
               JOIN medications AS m ON m.id = s.medication_id
               WHERE i.id = ? AND m.user_id = ?
                 AND s.start_date <= substr(i.scheduled_at, 1, 10)
                 AND (s.end_date IS NULL OR s.end_date >= substr(i.scheduled_at, 1, 10))""",
            (intake_id, user_id),
        ).fetchone()
        if intake is None:
            raise LookupError

        previous_status = intake["status"]
        if requested_status == previous_status:
            return intake["name"]

        dose_day = intake["scheduled_at"][:10]
        if dose_day != today_text and dose_day != (late_date.isoformat() if late_date else None):
            if dose_day == (now.date() - timedelta(days=1)).isoformat():
                raise ValueError(f"Yesterday's doses can only be changed until {late_logging_cutoff_label()}.")
            raise ValueError("Only today's doses can be changed.")

        quantity = float(intake["quantity"])
        previous_deducted = float(intake["stock_deducted"] or 0)
        logged_at = now.isoformat(timespec="minutes") if requested_status != "pending" else None
        deducted = 0.0

        # Returning to pending/skipped restores exactly what this dose removed.
        if previous_status == "taken" and previous_deducted:
            connection.execute(
                "UPDATE medications SET stock_current = stock_current + ? WHERE id = ? AND user_id = ?",
                (previous_deducted, intake["medication_id"], user_id),
            )

        if requested_status == "taken":
            stock_row = connection.execute(
                "SELECT stock_current FROM medications WHERE id = ? AND user_id = ?",
                (intake["medication_id"], user_id),
            ).fetchone()
            stock_current = float(stock_row["stock_current"]) if stock_row else 0.0
            deducted = min(quantity, max(0.0, stock_current))
            connection.execute(
                "UPDATE medications SET stock_current = stock_current - ? WHERE id = ? AND user_id = ?",
                (deducted, intake["medication_id"], user_id),
            )

        changed = connection.execute(
            """UPDATE intakes
               SET status = ?, logged_at = ?, stock_deducted = ?
               WHERE id = ? AND status = ?""",
            (requested_status, logged_at, deducted, intake_id, previous_status),
        )
        if changed.rowcount == 0:
            raise ValueError("This dose was just updated. Please refresh.")

        return intake["name"]


# Card data for one dose, used for the fetch() response. It builds the same labels as the full
# Today page, so a replaced card looks exactly like the one it replaces.
def get_intake_view(db, intake_id, user_id):
    rows = db.execute(
        """SELECT i.id, i.status, i.quantity, i.scheduled_at,
                  s.time, m.name, m.dosage, m.form, m.notes AS medication_notes
           FROM intakes AS i
           JOIN schedules AS s ON s.id = i.schedule_id
           JOIN medications AS m ON m.id = s.medication_id
           WHERE i.id = ? AND m.user_id = ?
             AND s.start_date <= substr(i.scheduled_at, 1, 10)
             AND (s.end_date IS NULL OR s.end_date >= substr(i.scheduled_at, 1, 10))""",
        intake_id,
        user_id,
    )
    if not rows:
        raise LookupError

    return _card_view(rows[0])


def _card_view(intake):
    """Add the labels a dose card needs to an intake row (shared by the single-card fetch
    response and the list of yesterday's doses)."""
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
    intake["is_late"] = str(intake["scheduled_at"])[:10] != date.today().isoformat()
    medication = {"name": intake["name"], "form": intake["form"]}
    return intake, medication


def get_late_intakes(db, user_id, now=None):
    """Yesterday's doses that are still open, while the after-midnight window lasts.

    "Open" means still pending, or logged since midnight (so a mis-tap can still be
    undone after a reload). Rows are created here for schedules in force yesterday, so a
    dose is loggable even when Today was never opened yesterday.
    """
    now = now or datetime.now()
    late_date = late_logging_date(now)
    if late_date is None:
        return []
    late_text = late_date.isoformat()

    schedules = db.execute(
        """SELECT s.id, s.time, s.weekdays, s.quantity, s.start_date, s.start_time
           FROM schedules AS s
           JOIN medications AS m ON m.id = s.medication_id
           WHERE m.user_id = ? AND s.start_date <= ? AND (s.end_date IS NULL OR s.end_date >= ?)""",
        user_id,
        late_text,
        late_text,
    )
    for schedule in schedules:
        if late_date.weekday() in parse_weekdays(schedule["weekdays"]) and is_dose_expected(
            schedule["start_date"], schedule["start_time"], late_date, schedule["time"]
        ):
            db.execute(
                """INSERT OR IGNORE INTO intakes (schedule_id, scheduled_at, status, quantity)
                   VALUES (?, ?, 'pending', ?)""",
                schedule["id"],
                f"{late_text}T{schedule['time']}",
                schedule["quantity"],
            )

    rows = db.execute(
        """SELECT i.id, i.status, i.quantity, i.scheduled_at,
                  s.time, m.name, m.dosage, m.form, m.notes AS medication_notes
           FROM intakes AS i
           JOIN schedules AS s ON s.id = i.schedule_id
           JOIN medications AS m ON m.id = s.medication_id
           WHERE m.user_id = ?
             AND substr(i.scheduled_at, 1, 10) = ?
             AND s.start_date <= ? AND (s.end_date IS NULL OR s.end_date >= ?)
             AND (i.status = 'pending' OR substr(i.logged_at, 1, 10) = ?)
           ORDER BY s.time, m.name COLLATE NOCASE""",
        user_id,
        late_text,
        late_text,
        late_text,
        now.date().isoformat(),
    )
    return [_card_view(row)[0] for row in rows]


def get_low_stock_medications(db, user_id, today=None):
    """Return active medications whose remaining days are below their threshold.

    Shares the same definition as the Medications page: average daily use is
    calculated from the schedules in force today, weighted by weekdays.
    """
    today = today or date.today()

    medications = db.execute(
        """SELECT id, name, form, stock_current, stock_min
           FROM medications
           WHERE user_id = ? AND active = 1
           ORDER BY name COLLATE NOCASE""",
        user_id,
    )
    if not medications:
        return []

    weekly_usage = weekly_usage_by_medication(db, user_id, today)

    low_stock = []
    for medication in medications:
        days_left = calculate_days_left(medication["stock_current"], weekly_usage.get(medication["id"], 0.0))
        stock_min = float(medication["stock_min"] or 0)
        if not is_low_stock(days_left, stock_min):
            continue

        unit = medication["form"] or "dose"
        medication["days_left"] = days_left
        medication["days_left_label"] = f"{round(days_left, 1):g} days"
        medication["stock_min_label"] = f"{stock_min:g}"
        medication["unit_label"] = unit
        medication["unit_plural_label"] = unit if unit.endswith("s") else f"{unit}s"
        low_stock.append(medication)

    low_stock.sort(key=lambda medication: (medication["days_left"], medication["name"].casefold()))
    return low_stock

# Developed with help from Claude and then reviewed and tested by me
# Adherence report for a date range. Schedules are versioned, so each day is judged against the
# schedule that was in force that day. Doses that were never logged have no row: they are derived
# here and never saved.
def build_adherence_report(db, user_id, start_date, end_date, now=None):
    now = now or datetime.now()
    today = now.date()
    start_text = start_date.isoformat()
    end_text = end_date.isoformat()
    next_day_text = (end_date + timedelta(days=1)).isoformat()
    weekday_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

    medications = db.execute(
        """SELECT id, name, dosage, form, stock_current, stock_min, active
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
                  s.start_date, s.start_time, s.end_date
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
    weekly_usage = weekly_usage_by_medication(db, user_id, today)

    for medication_id, medication in medications_by_id.items():
        exact_days_left = calculate_days_left(medication["stock_current"], weekly_usage.get(medication_id, 0.0))
        stock_min = float(medication["stock_min"] or 0)
        medication["stock_min_label"] = f"{stock_min:g}"
        # Rounded for display only; the low-stock decision uses the exact value.
        medication["days_left"] = round(exact_days_left, 1) if exact_days_left is not None else None
        # Each medication can define its own low-stock threshold, in days.
        medication["stock_status"] = (
            "Discontinued" if not medication["active"]
            else "Stock low" if is_low_stock(exact_days_left, stock_min)
            else "Stock OK" if exact_days_left is not None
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
                elif not is_dose_expected(schedule["start_date"], schedule["start_time"], occurrence_date, schedule["time"]):
                    status = None  # the schedule was added after this dose time on its first day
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
    # Adherence per medication: taken / (taken + skipped + unlogged). Upcoming doses are not due yet.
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
