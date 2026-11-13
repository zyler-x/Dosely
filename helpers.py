import sqlite3
from datetime import datetime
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


def parse_time_12h(value):
    """Convert a user-entered 12-hour time to the database's 24-hour format."""
    try:
        return datetime.strptime(value.strip(), "%I:%M %p").strftime("%H:%M")
    except (AttributeError, ValueError):
        return None


def format_time_12h(value):
    """Display a database time such as 14:30 as 2:30 PM."""
    return datetime.strptime(value[:5], "%H:%M").strftime("%I:%M %p").lstrip("0")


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
                  s.time, m.name, m.form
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
    medication = {"name": intake["name"], "form": intake["form"]}
    return intake, medication
