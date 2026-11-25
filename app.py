"""Dosely — medication tracker (Flask application)."""

import os

from cs50 import SQL
from datetime import date, datetime, timedelta, timezone
from flask import Flask, Response, abort, flash, redirect, render_template, request, session, url_for
from flask_session import Session
from flask_wtf.csrf import CSRFError, CSRFProtect
from init_db import init_db, DB, normalize_username
from werkzeug.security import check_password_hash, generate_password_hash

from helpers import (
    MAX_AMOUNT,
    build_adherence_report,
    calculate_days_left,
    create_medication_record,
    deactivate_medication_record,
    delete_user_account,
    escape_ical_text,
    fold_ical_line,
    format_time_12h,
    format_time_band,
    get_intake_view,
    get_late_intakes,
    get_low_stock_medications,
    is_dose_expected,
    is_low_stock,
    late_logging_cutoff_label,
    login_required,
    parse_amount,
    parse_schedule_form,
    set_intake_status,
    update_medication_record,
)

MEDICATION_FORMS = {"tablet", "capsule", "pill", "drops", "syrup", "liquid", "inhaler", "patch", "other"}
MAX_MEDICATION_NAME_LENGTH = 120
MAX_DOSAGE_LENGTH = 60
MAX_NOTES_LENGTH = 280
MAX_USER_NAME_LENGTH = 120
MAX_USERNAME_LENGTH = 32
MAX_PASSWORD_LENGTH = 128
MAX_REQUEST_BYTES = 1024 * 1024

# Configure application
app = Flask(__name__)

# Templates use it for the max attribute of number inputs (the server enforces the same limit).
app.jinja_env.globals["MAX_AMOUNT"] = int(MAX_AMOUNT)

# The secret key signs the CSRF tokens. Set SECRET_KEY in the environment; the fallback below
# is only meant for local development.
secret_key = os.environ.get("SECRET_KEY")
if not secret_key:
    secret_key = "dev-only-secret-key-change-me"
    app.logger.warning(
        "SECRET_KEY is not set; using an insecure development key. "
        "Set SECRET_KEY in the environment before deploying."
    )
app.config["SECRET_KEY"] = secret_key

# Configure session to use filesystem (instead of signed cookies)
# Sessions last 30 days so people stay signed in; Sign Out still ends the session immediately.
app.config["SESSION_PERMANENT"] = True
app.config["SESSION_TYPE"] = "filesystem"
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=30)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["MAX_CONTENT_LENGTH"] = MAX_REQUEST_BYTES
Session(app)

# CSRF protection for forms and fetch() calls (token sent as X-CSRFToken).
app.config["WTF_CSRF_TIME_LIMIT"] = None
csrf = CSRFProtect(app)

# Create the database on first run and migrate an existing one to the current schema.
init_db()

# Configure CS50 Library to use SQLite database
db = SQL(f"sqlite:///{DB}")


# Context processor (https://flask.palletsprojects.com/en/stable/templating/#context-processors):
# gives every template the signed-in user's name for the navbar. The name is cached in the
# session, so it costs one query per login instead of one per page.
@app.context_processor
def inject_current_user_name():
    user_name = session.get("user_name")
    if not user_name and session.get("user_id") is not None:
        rows = db.execute("SELECT name FROM users WHERE id = ?", session["user_id"])
        user_name = rows[0]["name"] if rows else ""
        if user_name:
            session["user_name"] = user_name
    return {"current_user_name": user_name or ""}


# The account may have been deleted from another device while this browser stayed signed in.
# Without this check the old session keeps opening pages and fails with a 500 when saving anything.
# It is a before_request hook, not part of login_required, because /login sends signed-in people
# to the home page: checking later would bounce between the two. User ids are AUTOINCREMENT and
# never reused, so an old id can never match a newer account.
@app.before_request
def sign_out_deleted_accounts():
    user_id = session.get("user_id")
    if user_id is None or request.endpoint == "static":
        return
    if not db.execute("SELECT 1 FROM users WHERE id = ?", user_id):
        session.clear()
        flash("That account no longer exists. Sign in or create a new account.", "danger")


@app.after_request
def after_request(response):
    """Ensure responses aren't cached"""
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Expires"] = "0"
        response.headers["Pragma"] = "no-cache"
    return response


# Message and wording for each error page. The handlers below send 400 (including CSRF failures),
# 404, 413 and 500 here.
def render_error_page(status_code):
    error_content = {
        400: (
            "We couldn't process that request",
            "Some information may be missing or no longer valid. Go back and try again.",
        ),
        413: (
            "That request is too large",
            "The information you submitted is larger than Dosely can accept. Shorten it and try again.",
        ),
        404: (
            "Page not found",
            "The page may have moved, or the address may be incorrect.",
        ),
        500: (
            "Something went wrong",
            "Dosely couldn't complete your request. Please try again in a moment.",
        ),
    }
    title, message = error_content[status_code]
    return render_template(
        "error.html",
        status_code=status_code,
        error_title=title,
        error_message=message,
    ), status_code


# Dedicated error URLs let HTTP errors redirect to the branded page and keep
# their original status code on the final response.
@app.route("/errors/<int:status_code>")
def show_error_page(status_code):
    if status_code not in {400, 404, 413, 500}:
        status_code = 404
    return render_error_page(status_code)


def redirect_to_error_page(status_code):
    return redirect(url_for("show_error_page", status_code=status_code))


@app.errorhandler(400)
def bad_request(error):
    return redirect_to_error_page(400)


@app.errorhandler(CSRFError)
def csrf_error(error):
    return redirect_to_error_page(400)


@app.errorhandler(404)
def page_not_found(error):
    return redirect_to_error_page(404)


@app.errorhandler(413)
def request_too_large(error):
    return redirect_to_error_page(413)


@app.errorhandler(500)
def internal_server_error(error):
    return redirect_to_error_page(500)

@app.route("/")
@login_required
def index():
    """Show today's scheduled doses and progress."""
    user_id = session["user_id"]
    today = date.today()
    today_text = today.isoformat()

    medications = db.execute(
        """SELECT id, name, dosage, form, notes
           FROM medications AS m
           WHERE m.user_id = ?
             AND (
               m.active = 1
               OR EXISTS (
                 SELECT 1 FROM schedules AS s
                 WHERE s.medication_id = m.id
                   AND s.start_date <= ? AND (s.end_date IS NULL OR s.end_date >= ?)
               )
             )
           ORDER BY name COLLATE NOCASE""",
        user_id,
        today_text,
        today_text,
    )
    schedules = db.execute(
        """SELECT s.id, s.medication_id, s.time, s.weekdays, s.quantity, s.start_date, s.start_time
           FROM schedules AS s
           JOIN medications AS m ON m.id = s.medication_id
           WHERE m.user_id = ?
             AND s.start_date <= ? AND (s.end_date IS NULL OR s.end_date >= ?)
             AND (m.active = 1 OR s.end_date = ?)
           ORDER BY s.time""",
        user_id,
        today_text,
        today_text,
        today_text,
    )

    for schedule in schedules:
        try:
            weekdays = {int(day.strip()) for day in schedule["weekdays"].split(",") if day.strip()}
        except (AttributeError, ValueError):
            weekdays = set()

        if today.weekday() in weekdays and is_dose_expected(
            schedule["start_date"], schedule["start_time"], today, schedule["time"]
        ):
            scheduled_at = f"{today_text}T{schedule['time']}"
            db.execute(
                """INSERT OR IGNORE INTO intakes (schedule_id, scheduled_at, status, quantity)
                   VALUES (?, ?, 'pending', ?)""",
                schedule["id"],
                scheduled_at,
                schedule["quantity"],
            )

    intake_rows = db.execute(
        """SELECT i.id, i.status, i.quantity, i.scheduled_at,
                  s.medication_id, s.time
           FROM intakes AS i
           JOIN schedules AS s ON s.id = i.schedule_id
           JOIN medications AS m ON m.id = s.medication_id
           WHERE m.user_id = ?
             AND substr(i.scheduled_at, 1, 10) = ?
             AND s.start_date <= ? AND (s.end_date IS NULL OR s.end_date >= ?)
             AND (m.active = 1 OR s.end_date = ?)
           ORDER BY s.time""",
        user_id,
        today_text,
        today_text,
        today_text,
        today_text,
    )

    intakes_by_medication = {medication["id"]: [] for medication in medications}
    total_quantity = 0.0
    taken_quantity = 0.0
    skipped_quantity = 0.0
    for intake in intake_rows:
        medication_id = intake["medication_id"]
        if medication_id not in intakes_by_medication:
            continue

        quantity = float(intake["quantity"])
        intake["quantity_label"] = str(int(quantity)) if quantity.is_integer() else f"{quantity:g}"
        intake["time_label"] = format_time_12h(intake["time"])
        intakes_by_medication[medication_id].append(intake)
        total_quantity += quantity
        if intake["status"] == "taken":
            taken_quantity += quantity
        elif intake["status"] == "skipped":
            skipped_quantity += quantity

    for medication in medications:
        medication["intakes"] = intakes_by_medication[medication["id"]]
        medication["unit_label"] = medication["form"] or "dose"
        medication["unit_plural_label"] = (
            medication["unit_label"]
            if medication["unit_label"].endswith("s")
            else f"{medication['unit_label']}s"
        )

    # Build one card per intake: dose and medication details, the care note, and the part of the day.
    today_doses = []
    now = datetime.now()
    for medication in medications:
        for intake in medication["intakes"]:
            scheduled_datetime = datetime.strptime(
                f"{today_text}T{intake['time'][:5]}",
                "%Y-%m-%dT%H:%M",
            )
            intake["medication_name"] = medication["name"]
            intake["dosage"] = medication["dosage"]
            intake["form"] = medication["form"]
            intake["care_note"] = medication["notes"] or "No care note added."
            intake["unit_label"] = medication["unit_label"]
            intake["unit_plural_label"] = medication["unit_plural_label"]
            intake["time_band_label"] = format_time_band(intake["time"])
            intake["is_overdue"] = intake["status"] == "pending" and scheduled_datetime < now
            today_doses.append(intake)
    today_doses.sort(key=lambda intake: (intake["time"], intake["medication_name"].casefold()))
    overdue_count = sum(1 for intake in today_doses if intake["is_overdue"])

    remaining_quantity = max(0.0, total_quantity - taken_quantity - skipped_quantity)
    completed_quantity = taken_quantity + skipped_quantity

    # Doses are the primary adherence metric on Today, matching the report.
    total_doses = len(today_doses)
    taken_doses = sum(1 for intake in today_doses if intake["status"] == "taken")
    skipped_doses = sum(1 for intake in today_doses if intake["status"] == "skipped")
    completed_doses = taken_doses + skipped_doses
    remaining_doses = max(0, total_doses - completed_doses)
    progress = round(completed_doses / total_doses * 100) if total_doses else 0

    return render_template(
        "index.html",
        medications=medications,
        today_doses=today_doses,
        overdue_count=overdue_count,
        low_stock=get_low_stock_medications(db, user_id),
        late_doses=get_late_intakes(db, user_id, now),
        late_cutoff_label=late_logging_cutoff_label(),
        today_label=f"{today.strftime('%A, %B')} {today.day}, {today.year}",
        total_doses=total_doses,
        taken_doses=taken_doses,
        skipped_doses=skipped_doses,
        completed_doses=completed_doses,
        remaining_doses=remaining_doses,
        total_quantity_label=f"{total_quantity:g}",
        completed_quantity_label=f"{completed_quantity:g}",
        taken_quantity_label=f"{taken_quantity:g}",
        skipped_quantity_label=f"{skipped_quantity:g}",
        remaining_quantity_label=f"{remaining_quantity:g}",
        progress=progress,
    )


# Adherence report. It is built from the versioned schedules plus the recorded intakes; doses that
# were never logged are derived on the fly and never stored.
@app.route("/report")
@login_required
def report():
    today = date.today()
    default_end = today
    default_start = today - timedelta(days=6)
    date_errors = []

    def read_report_date(field_name, fallback):
        value = request.args.get(field_name, "")
        if not value:
            return fallback
        try:
            parsed = date.fromisoformat(value)
            if parsed.isoformat() != value:
                raise ValueError
            return parsed
        except ValueError:
            date_errors.append("Enter valid start and end dates.")
            return fallback

    start_date = read_report_date("from_date", default_start)
    end_date = read_report_date("to_date", default_end)

    if end_date > today:
        date_errors.append("The report end date cannot be in the future.")
        end_date = today
    if start_date > end_date:
        date_errors.append("The start date must be on or before the end date.")
        start_date, end_date = default_start, default_end
    if (end_date - start_date).days > 366:
        date_errors.append("Choose a date range of one year or less.")
        start_date = end_date - timedelta(days=366)

    report_data = build_adherence_report(db, session["user_id"], start_date, end_date)
    return render_template(
        "report.html",
        report=report_data,
        from_date=start_date.isoformat(),
        to_date=end_date.isoformat(),
        today_date=today.isoformat(),
        date_errors=date_errors,
    )


# Medication list: supply status for each medication, plus the edit, refill and deactivate actions.
@app.route("/medications")
@login_required
def medications():
    user_id = session["user_id"]
    today_text = date.today().isoformat()
    medications = db.execute(
        """SELECT id, name, dosage, form, stock_current, stock_min, notes
           FROM medications
           WHERE user_id = ? AND active = 1
           ORDER BY name COLLATE NOCASE""",
        user_id,
    )
    medication_by_id = {medication["id"]: medication for medication in medications}
    for medication in medications:
        medication["schedules"] = []
        medication["weekly_quantity"] = 0.0
        medication["stock_label"] = f"{float(medication['stock_current']):g}"
        medication["unit_label"] = medication["form"] or "dose"
        medication["unit_plural_label"] = (
            medication["unit_label"]
            if medication["unit_label"].endswith("s")
            else f"{medication['unit_label']}s"
        )
        medication["stock_unit_label"] = (
            medication["unit_label"]
            if float(medication["stock_current"]) == 1
            else medication["unit_plural_label"]
        )

    schedule_rows = db.execute(
        """SELECT s.id, s.medication_id, s.time, s.weekdays, s.quantity
           FROM schedules AS s
           JOIN medications AS m ON m.id = s.medication_id
           WHERE m.user_id = ? AND m.active = 1
             AND s.start_date <= ? AND (s.end_date IS NULL OR s.end_date >= ?)
           ORDER BY s.time""",
        user_id,
        today_text,
        today_text,
    )
    weekday_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    for schedule in schedule_rows:
        medication = medication_by_id.get(schedule["medication_id"])
        if medication is None:
            continue
        try:
            days = sorted({
                int(value.strip())
                for value in (schedule["weekdays"] or "").split(",")
                if value.strip().isdigit() and 0 <= int(value.strip()) <= 6
            })
        except (AttributeError, ValueError):
            days = []
        quantity = float(schedule["quantity"])
        schedule["time_label"] = format_time_12h(schedule["time"])
        schedule["quantity_label"] = f"{quantity:g}"
        schedule["unit_label"] = medication["unit_label"] if quantity == 1 else medication["unit_plural_label"]
        schedule["days_label"] = ", ".join(weekday_names[day] for day in days) or "No days selected"
        medication["schedules"].append(schedule)
        medication["weekly_quantity"] += quantity * len(days)

    low_stock = []
    for medication in medications:
        weekly_quantity = medication["weekly_quantity"]
        daily_quantity = weekly_quantity / 7
        medication["days_left"] = calculate_days_left(medication["stock_current"], weekly_quantity)
        medication["daily_quantity_label"] = (
            f"{daily_quantity:g} {medication['unit_label'] if daily_quantity == 1 else medication['unit_plural_label']}"
            if daily_quantity > 0
            else "Not calculated"
        )
        medication["days_left_label"] = (
            f"{round(medication['days_left'], 1):g} days"
            if medication["days_left"] is not None
            else "Not calculated"
        )
        stock_min = float(medication["stock_min"] or 0)
        medication["stock_min_label"] = f"{stock_min:g}"
        medication["low_stock"] = is_low_stock(medication["days_left"], stock_min)
        if medication["low_stock"]:
            low_stock.append(medication)

    return render_template(
        "medications.html",
        medications=medications,
        low_stock=low_stock,
    )


# Deactivate (soft delete): clears the active flag and ends the schedules, but keeps all history so
# past reports stay accurate.
@app.route("/medications/<int:medication_id>/deactivate", methods=["POST"])
@login_required
def deactivate_medication(medication_id):
    try:
        medication_name = deactivate_medication_record(
            medication_id,
            session["user_id"],
        )
    except LookupError:
        abort(404)

    flash(
        f"{medication_name} was deactivated. Today's remaining doses stay available until midnight, "
        "and its medication, schedule, and dose history remain available in reports.",
        "success",
    )
    return redirect(url_for("medications"))


# Calendar export (.ics): one weekly recurring event per active schedule, in local time, so a phone
# can import the doses as reminders.
@app.route("/medications/calendar.ics")
@login_required
def export_calendar():
    user_id = session["user_id"]
    today = date.today()
    now = datetime.now()
    schedules = db.execute(
        """SELECT s.id, s.time, s.weekdays, s.quantity, s.start_date, s.end_date,
                  m.name, m.dosage, m.form, m.notes
           FROM schedules AS s
           JOIN medications AS m ON m.id = s.medication_id
           WHERE m.user_id = ? AND m.active = 1
             AND (s.end_date IS NULL OR s.end_date >= ?)
           ORDER BY m.name COLLATE NOCASE, s.time""",
        user_id,
        today.isoformat(),
    )
    weekday_codes = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Dosely//Medication Reminders//EN",
        "CALSCALE:GREGORIAN",
        "X-WR-CALNAME:Dosely Medication Reminders",
    ]
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    for schedule in schedules:
        try:
            weekdays = sorted({
                int(value.strip())
                for value in (schedule["weekdays"] or "").split(",")
                if value.strip().isdigit() and 0 <= int(value.strip()) <= 6
            })
            first_date = max(date.fromisoformat(str(schedule["start_date"])[:10]), today)
            end_date = date.fromisoformat(str(schedule["end_date"])[:10]) if schedule["end_date"] else None
            dose_time = datetime.strptime(schedule["time"][:5], "%H:%M").time()
        except (AttributeError, TypeError, ValueError):
            continue
        if not weekdays:
            continue

        while first_date.weekday() not in weekdays or (
            first_date == today and dose_time <= now.time().replace(second=0, microsecond=0)
        ):
            first_date += timedelta(days=1)
        if end_date is not None and first_date > end_date:
            continue

        quantity = float(schedule["quantity"])
        unit = schedule["form"] or "dose"
        unit_label = unit if quantity == 1 else (unit if unit.endswith("s") else f"{unit}s")
        title = f"Take {quantity:g} {unit_label} - {schedule['name']}"
        description = f"{schedule['name']} - {schedule['dosage']}"
        if schedule["notes"]:
            description += f" - Note: {schedule['notes']}"
        by_day = ",".join(weekday_codes[day] for day in weekdays)
        recurrence = f"RRULE:FREQ=WEEKLY;BYDAY={by_day}"
        if end_date is not None:
            recurrence += f";UNTIL={end_date:%Y%m%d}T235959"

        lines.extend([
            "BEGIN:VEVENT",
            f"UID:dosely-{user_id}-{schedule['id']}@dosely",
            f"DTSTAMP:{timestamp}",
            f"DTSTART:{first_date:%Y%m%d}T{schedule['time'][:2]}{schedule['time'][3:5]}00",
            "DURATION:PT5M",
            recurrence,
            f"SUMMARY:{escape_ical_text(title)}",
            f"DESCRIPTION:{escape_ical_text(description)}",
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            "TRIGGER:PT0M",
            f"DESCRIPTION:{escape_ical_text(title)}",
            "END:VALARM",
            "END:VEVENT",
        ])

    lines.append("END:VCALENDAR")
    calendar_data = "\r\n".join(fold_ical_line(line) for line in lines) + "\r\n"
    response = Response(calendar_data, content_type="text/calendar; charset=utf-8")
    response.headers["Content-Disposition"] = "attachment; filename=dosely-medication-reminders.ics"
    return response


@app.route("/intakes/<int:intake_id>/status", methods=["POST"])
@login_required
def update_intake_status(intake_id):
    # Two callers use this route: a plain form post (redirect + flash message) and the Today page's
    # fetch() call, which sends X-Requested-With: fetch and expects an HTML fragment of the new card.
    requested_status = request.form.get("status")
    if requested_status not in {"taken", "skipped", "pending"}:
        abort(400)

    is_fetch = request.headers.get("X-Requested-With") == "fetch"

    try:
        name = set_intake_status(intake_id, session["user_id"], requested_status)
    except LookupError:
        abort(404)
    except ValueError as error:
        if is_fetch:
            return str(error), 400, {"Content-Type": "text/plain; charset=utf-8"}
        flash(str(error), "danger")
        return redirect("/")

    if is_fetch:
        try:
            intake, medication = get_intake_view(db, intake_id, session["user_id"])
        except LookupError:
            abort(404)
        return render_template("_intake_card.html", intake=intake, medication=medication)

    messages = {
        "taken": f"{name} marked as taken.",
        "skipped": f"{name} marked as skipped.",
        "pending": f"{name} dose was undone.",
    }
    flash(messages[requested_status], "success")
    return redirect("/")


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id") is not None:
        return redirect("/")

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if len(username) > MAX_USERNAME_LENGTH or len(password) > MAX_PASSWORD_LENGTH:
            return render_template(
                "login.html",
                username=username[:MAX_USERNAME_LENGTH],
                errors=["The username or password is incorrect. Please try again."],
            )

        rows = db.execute("SELECT * FROM users WHERE username = ?", normalize_username(username))

        if len(rows) == 1 and check_password_hash(rows[0]["hash"], password):
            session.clear()
            session["user_id"] = rows[0]["id"]
            session["user_name"] = rows[0]["name"]
            return redirect("/")

        return render_template(
            "login.html",
            username=username,
            errors=["The username or password is incorrect. Please try again."],
        )

    return render_template("login.html", username="", errors=[])


@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id") is not None:
        return redirect("/")

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        username = request.form.get("username", "").strip()
        username_key = normalize_username(username)  # what gets stored and compared
        password = request.form.get("password", "")
        confirmation = request.form.get("confirmation", "")
        errors = []

        if not name:
            errors.append("Enter your name.")
        elif len(name) > MAX_USER_NAME_LENGTH:
            errors.append(f"Keep your name to {MAX_USER_NAME_LENGTH} characters or fewer.")
        if not username:
            errors.append("Choose a username.")
        elif len(username) > MAX_USERNAME_LENGTH:
            errors.append(f"Choose a username with {MAX_USERNAME_LENGTH} characters or fewer.")
        elif db.execute("SELECT id FROM users WHERE username = ?", username_key):
            errors.append("That username is already in use. Choose another one.")
        if len(password) < 8:
            errors.append("Choose a password with at least 8 characters.")
        elif len(password) > MAX_PASSWORD_LENGTH:
            errors.append(f"Choose a password with {MAX_PASSWORD_LENGTH} characters or fewer.")
        if len(confirmation) > MAX_PASSWORD_LENGTH:
            errors.append(f"The confirmation must be {MAX_PASSWORD_LENGTH} characters or fewer.")
        if password != confirmation:
            errors.append("The passwords do not match. Enter them again.")

        if not errors:
            try:
                user_id = db.execute(
                    "INSERT INTO users (username, hash, name) VALUES (?, ?, ?)",
                    username_key,
                    generate_password_hash(password),
                    name,
                )
            except ValueError as error:
                # cs50's SQL raises ValueError for constraint violations. The
                # check above covers the common case, but a concurrent request
                # can claim the username between that check and this insert; the
                # unique index then rejects it here instead of returning a 500.
                if "UNIQUE" not in str(error).upper():
                    raise
                errors.append("That username is already in use. Choose another one.")
            else:
                session.clear()
                session["user_id"] = user_id
                session["user_name"] = name
                return redirect("/")

        return render_template(
            "register.html",
            name=name,
            username=username,
            errors=errors,
        )

    return render_template("register.html", name="", username="", errors=[])


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect("/login")


# Permanently delete the signed-in account with all its medications, schedules and dose history
# (see delete_user_account), end the session and send the person back to the sign-in page.
@app.route("/account/delete", methods=["POST"])
@login_required
def delete_account():
    try:
        deleted_name = delete_user_account(session["user_id"])
    except LookupError:
        session.clear()
        return redirect(url_for("login"))

    session.clear()
    flash(
        f"{deleted_name}'s account and all of its medication data have been deleted.",
        "success",
    )
    return redirect(url_for("login"))


def append_medication_errors(values, errors, stock_current, stock_min):
    """Server-side limits shared by add and edit; HTML maxlength is only a hint."""
    if not values["name"]:
        errors.append("Enter the medication name.")
    elif len(values["name"]) > MAX_MEDICATION_NAME_LENGTH:
        errors.append(f"Keep the medication name to {MAX_MEDICATION_NAME_LENGTH} characters or fewer.")
    if not values["dosage"]:
        errors.append("Enter the strength, for example 500 mg.")
    elif len(values["dosage"]) > MAX_DOSAGE_LENGTH:
        errors.append(f"Keep the strength to {MAX_DOSAGE_LENGTH} characters or fewer.")
    if values["form"] not in MEDICATION_FORMS:
        errors.append("Choose a medication form.")
    if len(values["notes"]) > MAX_NOTES_LENGTH:
        errors.append(f"Keep the care note to {MAX_NOTES_LENGTH} characters or fewer.")
    if stock_current is None or stock_current < 0:
        errors.append(f"Enter a valid current stock amount (from zero to {int(MAX_AMOUNT)}).")
    if stock_min is None or stock_min < 0:
        errors.append(f"Enter a valid low-stock threshold (from zero to {int(MAX_AMOUNT)} days).")


@app.route("/add-medication", methods=["GET", "POST"])
@login_required
def add_medication():
    values = {
        "name": "",
        "dosage": "",
        "form": "tablet",
        "stock_current": "",
        "stock_min": "7",
        "schedule_rows": [{"time": "8:00 AM", "quantity": "1", "weekdays": [str(day) for day in range(7)]}],
        "notes": "",
    }

    if request.method == "POST":
        values.update(
            name=request.form.get("name", "").strip(),
            dosage=request.form.get("dosage", "").strip(),
            form=request.form.get("form", "").strip(),
            stock_current=request.form.get("stock_current", "").strip(),
            stock_min=request.form.get("stock_min", "").strip(),
            notes=request.form.get("notes", "").strip(),
        )
        values["schedule_rows"], parsed_schedules, errors = parse_schedule_form(request.form)
        stock_current = parse_amount(values["stock_current"])
        stock_min = parse_amount(values["stock_min"])
        append_medication_errors(values, errors, stock_current, stock_min)

        if errors:
            return render_template("add-medication.html", values=values, errors=errors)

        create_medication_record(
            session["user_id"],
            values["name"],
            values["dosage"],
            values["form"],
            stock_current,
            stock_min,
            values["notes"] or None,
            parsed_schedules,
        )

        flash(f"{values['name']} has been added to your medications.", "success")
        return redirect(url_for("medications"))

    return render_template("add-medication.html", values=values, errors=[])


@app.route("/medications/<int:medication_id>/edit", methods=["GET", "POST"])
@login_required
def edit_medication(medication_id):
    rows = db.execute(
        """SELECT id, name, dosage, form, stock_current, stock_min, notes
           FROM medications WHERE id = ? AND user_id = ? AND active = 1""",
        medication_id,
        session["user_id"],
    )
    if not rows:
        abort(404)
    medication = rows[0]
    today = date.today()
    today_text = today.isoformat()

    schedules = db.execute(
        """SELECT id, time, quantity, weekdays, start_date
           FROM schedules
           WHERE medication_id = ? AND start_date <= ?
             AND (end_date IS NULL OR end_date >= ?)
           ORDER BY time, id""",
        medication_id,
        today_text,
        today_text,
    )
    values = {
        "name": medication["name"],
        "dosage": medication["dosage"],
        "form": medication["form"] or "tablet",
        "stock_current": f"{float(medication['stock_current']):g}",
        # Stock as it was when the form opened; used to tell whether the person changed it.
        "original_stock": f"{float(medication['stock_current']):g}",
        "stock_min": f"{float(medication['stock_min']):g}",
        "schedule_rows": [
            {
                "time": format_time_12h(schedule["time"]),
                "quantity": f"{float(schedule['quantity']):g}",
                "weekdays": [day.strip() for day in (schedule["weekdays"] or "").split(",") if day.strip()],
            }
            for schedule in schedules
        ] or [{"time": "8:00 AM", "quantity": "1", "weekdays": [str(day) for day in range(7)]}],
        "notes": medication["notes"] or "",
    }

    if request.method == "POST":
        values.update(
            name=request.form.get("name", "").strip(),
            dosage=request.form.get("dosage", "").strip(),
            form=request.form.get("form", "").strip(),
            stock_current=request.form.get("stock_current", "").strip(),
            stock_min=request.form.get("stock_min", "").strip(),
            notes=request.form.get("notes", "").strip(),
            original_stock=request.form.get("original_stock", "").strip(),
        )
        values["schedule_rows"], parsed_schedules, errors = parse_schedule_form(request.form)
        stock_current = parse_amount(values["stock_current"])
        stock_min = parse_amount(values["stock_min"])
        append_medication_errors(values, errors, stock_current, stock_min)

        # Saving a form that still shows the stock it opened with must not overwrite doses
        # logged in the meantime (other tab or device).
        original_stock = parse_amount(values["original_stock"])
        stock_unchanged = (
            original_stock is not None and stock_current is not None and stock_current == original_stock
        )

        if not errors:
            try:
                update_medication_record(
                    medication_id,
                    session["user_id"],
                    values["name"],
                    values["dosage"],
                    values["form"],
                    None if stock_unchanged else stock_current,
                    stock_min,
                    values["notes"] or None,
                    parsed_schedules,
                    today=today,
                )
            except LookupError:
                abort(404)
            except ValueError as error:
                errors.append(str(error))

        if errors:
            return render_template(
                "edit-medication.html",
                medication=medication,
                values=values,
                errors=errors,
            )

        flash(f"{values['name']} has been updated. The new schedule applies today.", "success")
        return redirect(url_for("medications"))

    return render_template(
        "edit-medication.html",
        medication=medication,
        values=values,
        errors=[],
    )


@app.route("/medications/<int:medication_id>/refill", methods=["GET", "POST"])
@login_required
def refill_medication(medication_id):
    rows = db.execute(
        """SELECT id, name, form, stock_current
           FROM medications WHERE id = ? AND user_id = ? AND active = 1""",
        medication_id,
        session["user_id"],
    )
    if not rows:
        abort(404)
    medication = rows[0]
    current_stock = float(medication["stock_current"])
    medication["stock_current_label"] = f"{current_stock:g}"
    stock_unit = medication["form"] or "unit"
    plural_unit = stock_unit if stock_unit.endswith("s") else f"{stock_unit}s"
    medication["stock_unit_label"] = stock_unit if current_stock == 1 else plural_unit

    if request.method == "POST":
        amount_text = request.form.get("amount", "").strip()
        amount = parse_amount(amount_text)
        if amount is None or amount <= 0:
            return render_template(
                "refill-medication.html",
                medication=medication,
                amount=amount_text,
                errors=[f"Enter an amount greater than zero and at most {int(MAX_AMOUNT)}."],
            )

        if current_stock + float(amount) > float(MAX_AMOUNT):
            return render_template(
                "refill-medication.html",
                medication=medication,
                amount=amount_text,
                errors=[f"Stock cannot exceed {int(MAX_AMOUNT)}. You currently have {medication['stock_current_label']}."],
            )

        db.execute(
            "UPDATE medications SET stock_current = stock_current + ? WHERE id = ? AND user_id = ?",
            float(amount),
            medication_id,
            session["user_id"],
        )
        flash(f"Added {amount:g} more {medication['name']} to your stock.", "success")
        return redirect(url_for("medications"))

    return render_template("refill-medication.html", medication=medication, amount="", errors=[])
