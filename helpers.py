import requests

from decimal import Decimal, InvalidOperation
from datetime import datetime
from flask import redirect, render_template, session
from functools import wraps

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
