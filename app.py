import os

from cs50 import SQL
from datetime import timedelta
from flask import Flask, flash, redirect, render_template, request, session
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
    """"Home page"""
    return render_template("index.html")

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
    
