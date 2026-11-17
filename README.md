# Dosely

Dosely is a medication schedule and adherence tracker built with Flask. It helps people keep an up-to-date medication list, record scheduled doses, monitor available stock, and prepare a clear report to share with a healthcare professional.

> Dosely records information entered by the user. It does not diagnose, interpret health information, or replace advice from a doctor or pharmacist.

## Features

- Create an account and keep each user's medication information separate.
- Add, edit, deactivate, and restock medications. Deactivation removes a medication from active schedules while preserving its records for historical reports.
- Record medication strength, form, stock, care instructions, and dose schedules by time and weekday.
- Mark a scheduled dose as **Taken** or **Skipped**, or undo the entry.
- See daily progress and alerts for medications with fewer than seven scheduled days of stock remaining.
- Review adherence by date range, medication, day, and time of day.
- Calculate overdue doses without a recorded status as **Unlogged**; future doses are excluded until they are due.
- Export recurring medication reminders as an iCalendar (`.ics`) file.
- Print a compact medication report to bring to a medical appointment.

## Tech stack

- **Backend:** Python, Flask, Flask-Session, Flask-WTF, CS50 SQL
- **Database:** SQLite
- **Frontend:** Jinja templates, Tailwind CSS 4, Flowbite, and vanilla JavaScript
- **Time picker:** Flatpickr
- **Typography:** Atkinson Hyperlegible Next, with a system font fallback

Python package versions are pinned in `requirements.txt`. Tailwind dependencies are managed by npm in `package.json`. Flowbite and Flatpickr are loaded from jsDelivr, and the font is loaded from Google Fonts.

## Requirements

- Python 3.14.6 (the version used by the project's current virtual environment)
- Node.js and npm
- An internet connection for the Flowbite, Flatpickr, and Google Fonts CDN assets

## Run locally

Clone the repository and open a terminal in the project directory.

Create and activate a virtual environment:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

On macOS or Linux, activate it with:

```sh
source .venv/bin/activate
```

Install the Python and frontend dependencies, then initialize the local database:

```sh
python -m pip install -r requirements.txt
npm install
python init_db.py
```

The app also initializes the database automatically when the configured database file does not exist.

Start the Tailwind CSS watcher in one terminal. It generates `static/css/output.css` from `assets/input.css` and the templates:

```sh
npm run css:watch
```

In a second terminal, activate the virtual environment, set a development secret key, and start Flask.
In PowerShell:

```powershell
$env:SECRET_KEY = python -c "import secrets; print(secrets.token_hex(32))"
flask --app app run --debug
```

On macOS or Linux:

```sh
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
flask --app app run --debug
```

Open <http://127.0.0.1:5000>, create an account, and add a medication to get started.

## Configuration

| Variable | Purpose | Default |
| --- | --- | --- |
| `SECRET_KEY` | Signs sessions and protects Flask-WTF CSRF tokens. Set a private, randomly generated value. | Development-only fallback in `app.py` |
| `PILLBOX_DB` | SQLite database file path. Its parent directory must already exist. | `pillbox.db` in the project directory |

The default secret key is only for local development. Set `SECRET_KEY` before deploying the app. Database files and Flask filesystem sessions are excluded from Git by `.gitignore`.

## Project layout

```text
app.py                 Flask routes and request handling
helpers.py             Schedule, intake, and report helpers
init_db.py             Local database initialization
schema.sql             SQLite schema
templates/             Jinja pages and reusable components
static/css/app.css     Shared styles and print rules
static/js/             Dashboard and report interactions
assets/input.css       Tailwind CSS entry point
```

The adherence report is descriptive. It presents recorded and calculated dose counts without suggesting causes or treatment changes.
