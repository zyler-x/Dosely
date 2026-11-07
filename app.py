import os

from cs50 import SQL
from datetime import timedelta
from flask import Flask, flash, redirect, render_template, request, session
from flask_session import Session
from init_db import init_db, DB
from werkzeug.security import check_password_hash, generate_password_hash

from helpers import apology, login_required, lookup, usd

# Configure application
app = Flask(__name__)

# Configure session to use filesystem (instead of signed cookies)
app.config["SESSION_PERMANENT"] = False
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=30)
app.config["SESSION_TYPE"] = "filesystem"
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SECRET_KEY"] = os.environ["SECRET_KEY"]
Session(app)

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