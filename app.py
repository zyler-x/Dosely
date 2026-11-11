import os

from cs50 import SQL
from datetime import date, datetime, timedelta
from flask import Flask, abort, flash, redirect, render_template, request, session
from flask_session import Session
from flask_wtf.csrf import CSRFError, CSRFProtect
from init_db import init_db, DB
from werkzeug.security import check_password_hash, generate_password_hash

from helpers import login_required

# Configure application
app = Flask(__name__)

# Configure session to use filesystem (instead of signed cookies)
secret_key = os.environ.get("SECRET_KEY")
if not secret_key:
    secret_key = "dev-only-secret-key-change-me"
    app.logger.warning(
        "SECRET_KEY is not set; using an insecure development key. "
        "Set SECRET_KEY in the environment before deploying."
    )
app.config["SECRET_KEY"] = secret_key

app.config["SESSION_PERMANENT"] = False
app.config["SESSION_TYPE"] = "filesystem"
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=30)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
Session(app)

# CSRF protection for forms and fetch() calls (token sent as X-CSRFToken).
app.config["WTF_CSRF_TIME_LIMIT"] = None
csrf = CSRFProtect(app)

if not DB.exists():
    init_db()

# Configure CS50 Library to use SQLite database
db = SQL(f"sqlite:///{DB}")


@app.after_request 
def after_request(response):
    """Ensure responses aren't cached"""
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Expires"] = "0"
        response.headers["Pragma"] = "no-cache"
    return response

@app.route("/")
@login_required
def index():
    """Show today's medication plan and remaining supplies."""
    user_id = session["user_id"]
    today = date.today()
    today_text = today.isoformat()

    medications = db.execute(
        """SELECT id, name, dosage, form, stock_current, stock_min, notes
           FROM medications
           WHERE user_id = ? AND active = 1
           ORDER BY name COLLATE NOCASE""",
        user_id,
    )
    schedules = db.execute(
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

    schedules_by_medication = {medication["id"]: [] for medication in medications}
    for schedule in schedules:
        try:
            weekdays = {int(day.strip()) for day in schedule["weekdays"].split(",") if day.strip()}
        except (AttributeError, ValueError):
            weekdays = set()

        if schedule["medication_id"] in schedules_by_medication:
            schedules_by_medication[schedule["medication_id"]].append((schedule, weekdays))

        if today.weekday() in weekdays:
            scheduled_at = f"{today_text}T{schedule['time']}"
            db.execute(
                """INSERT OR IGNORE INTO intakes (schedule_id, scheduled_at, status, quantity)
                   VALUES (?, ?, 'pending', ?)""",
                schedule["id"],
                scheduled_at,
                schedule["quantity"],
            )

    intake_rows = db.execute(
        """SELECT i.id, i.status, i.quantity, i.notes, i.scheduled_at,
                  s.medication_id, s.time
           FROM intakes AS i
           JOIN schedules AS s ON s.id = i.schedule_id
           JOIN medications AS m ON m.id = s.medication_id
           WHERE m.user_id = ? AND m.active = 1
             AND substr(i.scheduled_at, 1, 10) = ?
           ORDER BY s.time""",
        user_id,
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
        intake["time_label"] = intake["time"][:5]
        intakes_by_medication[medication_id].append(intake)
        total_quantity += quantity
        if intake["status"] == "taken":
            taken_quantity += quantity
        elif intake["status"] == "skipped":
            skipped_quantity += quantity

    low_stock = []
    for medication in medications:
        daily_quantity = 0.0
        for schedule, weekdays in schedules_by_medication[medication["id"]]:
            daily_quantity += float(schedule["quantity"]) * len(weekdays) / 7

        medication["days_left"] = None
        medication["days_left_label"] = "Not calculated"
        medication["low_stock"] = False
        if daily_quantity > 0:
            days_left = max(0.0, float(medication["stock_current"])) / daily_quantity
            medication["days_left"] = days_left
            rounded_days = round(days_left, 1)
            medication["days_left_label"] = f"{rounded_days:g} days left"
            medication["low_stock"] = days_left < 7
            if medication["low_stock"]:
                low_stock.append(medication)

        medication["intakes"] = intakes_by_medication[medication["id"]]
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

    remaining_quantity = max(0.0, total_quantity - taken_quantity - skipped_quantity)
    progress = round(taken_quantity / total_quantity * 100) if total_quantity else 0

    return render_template(
        "index.html",
        medications=medications,
        low_stock=low_stock,
        today_label=f"{today.strftime('%A, %B')} {today.day}, {today.year}",
        total_quantity_label=f"{total_quantity:g}",
        taken_quantity_label=f"{taken_quantity:g}",
        skipped_quantity_label=f"{skipped_quantity:g}",
        remaining_quantity_label=f"{remaining_quantity:g}",
        progress=progress,
    )


@app.route("/intakes/<int:intake_id>/status", methods=["POST"])
@login_required
def update_intake_status(intake_id):
    requested_status = request.form.get("status")
    if requested_status not in {"taken", "skipped", "pending"}:
        abort(400)

    rows = db.execute(
        """SELECT i.id, i.status, i.quantity, m.id AS medication_id, m.name
           FROM intakes AS i
           JOIN schedules AS s ON s.id = i.schedule_id
           JOIN medications AS m ON m.id = s.medication_id
           WHERE i.id = ? AND m.user_id = ?""",
        intake_id,
        session["user_id"],
    )
    if not rows:
        abort(404)

    intake = rows[0]
    previous_status = intake["status"]
    quantity = float(intake["quantity"])
    medication_id = intake["medication_id"]

    if previous_status == "taken" and requested_status != "taken":
        db.execute(
            "UPDATE medications SET stock_current = stock_current + ? WHERE id = ? AND user_id = ?",
            quantity,
            medication_id,
            session["user_id"],
        )
    elif previous_status != "taken" and requested_status == "taken":
        db.execute(
            "UPDATE medications SET stock_current = MAX(0, stock_current - ?) WHERE id = ? AND user_id = ?",
            quantity,
            medication_id,
            session["user_id"],
        )

    logged_at = datetime.now().isoformat(timespec="minutes") if requested_status != "pending" else None
    db.execute(
        "UPDATE intakes SET status = ?, logged_at = ? WHERE id = ?",
        requested_status,
        logged_at,
        intake_id,
    )

    message = {
        "taken": f"{intake['name']} marked as taken.",
        "skipped": f"{intake['name']} marked as skipped.",
        "pending": f"{intake['name']} dose was undone.",
    }[requested_status]
    flash(message, "success")
    return redirect("/")


@app.route("/medications/<int:medication_id>/note", methods=["POST"])
@login_required
def update_medication_note(medication_id):
    rows = db.execute(
        "SELECT id FROM medications WHERE id = ? AND user_id = ? AND active = 1",
        medication_id,
        session["user_id"],
    )
    if not rows:
        abort(404)

    note = request.form.get("note", "").strip()[:280]
    db.execute(
        "UPDATE medications SET notes = ? WHERE id = ? AND user_id = ?",
        note or None,
        medication_id,
        session["user_id"],
    )
    flash("Medication note saved.", "success")
    return redirect("/")

@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id") is not None:
        return redirect("/")

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        rows = db.execute("SELECT * FROM users WHERE username = ?", username)

        if len(rows) == 1 and check_password_hash(rows[0]["hash"], password):
            session.clear()
            session["user_id"] = rows[0]["id"]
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
        password = request.form.get("password", "")
        confirmation = request.form.get("confirmation", "")
        errors = []

        if not name:
            errors.append("Enter your name.")
        if not username:
            errors.append("Choose a username.")
        elif db.execute("SELECT id FROM users WHERE username = ?", username):
            errors.append("That username is already in use. Choose another one.")
        if len(password) < 8:
            errors.append("Choose a password with at least 8 characters.")
        if password != confirmation:
            errors.append("The passwords do not match. Enter them again.")

        if not errors:
            user_id = db.execute(
                "INSERT INTO users (username, hash, name) VALUES (?, ?, ?)",
                username,
                generate_password_hash(password),
                name,
            )
            session.clear()
            session["user_id"] = user_id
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
    
