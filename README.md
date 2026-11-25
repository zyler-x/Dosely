# Dosely

English | [Español](README.es.md)

Dosely is a small medication tracker built with Flask. It keeps your medication list in order, schedules doses by time and weekday, tracks how much you have left, and makes a simple report for appointments.

It's deliberately small: no push notifications, no extra dashboards, no analytics. Just your routine, your stock, and a report you can print.

> Dosely only records what you enter. It doesn't diagnose, interpret health information, or replace your doctor or pharmacist.

## What it does

- Shows today's doses and lets you mark them as taken or skipped.
- Tracks stock and warns you when a medication is running low, on both Today and Medications.
- Supports multiple schedules per medication, each with its own time, weekdays, and quantity.
- Counts progress by dose, with units shown as secondary detail.
- Builds adherence reports by medication, day, and time of day.
- Refreshes overdue doses automatically while Today is open.
- Exports reminders as an `.ics` file for your calendar.
- Prints a clean report to take to an appointment.
- Works on phones and with a keyboard.

## Using it

1. Create an account.
2. Add a medication with its strength, form, current stock, and one or more schedules. Set the low-stock threshold in days (7 by default).
3. Open **Today** and mark each dose as taken or skipped.
4. Check **Medications** to refill stock, export your schedule to a calendar, or deactivate something you no longer take.
5. Use **Report** to pick a date range, review adherence, and print it.

## Good to know

- **Progress counts doses, not units.** A dose of 2 tablets counts as one dose; units appear as secondary detail.
- **Usernames ignore capitalization and accents.** `Ana`, `ANA` and `ａｎａ` are one account, and so are `José` and `JOSÉ`. They are stored in that normalized form (your display name keeps its capitalization).
- **Deleting an account is permanent.** *Delete account* in the account menu removes your medications, schedules and dose history. Any other browser still signed in to that account is signed out on its next request.
- **A new medication starts when you add it.** Doses scheduled earlier that same day aren't expected: they don't appear on Today and don't count as missed in the report. The same goes for a new time you add to an existing medication; changing only the amount or weekdays of an existing time keeps that dose as it was.
- **Yesterday's doses can be logged until 6:00 AM.** Right after midnight, a "Yesterday's doses" section lists the ones still unlogged (plus any you logged since midnight, so you can undo them). They don't count toward today's progress. Change `LATE_LOGGING_UNTIL` in `helpers.py` to move the cutoff.
- **Deactivation starts tomorrow.** Today's remaining doses stay available until midnight, and history remains in reports.
- **Logged doses are protected.** If you edit a schedule, you cannot remove or move a dose already logged today until you undo it on Today.
- **Stock follows the actual dose.** Taking a dose removes what is available; undoing it restores exactly that amount, even if stock was zero when taken.
- **Low-stock alerts are per medication.** Each medication has its own threshold in days, shown on Today and Medications, and the report uses the same calculation.
- **Amounts are capped at 100000** (stock, dose amount, refill and low-stock days).

## Getting started

You'll need Python 3.12+ and Node.js 20+. Flowbite, Flatpickr, and the font load from CDNs, so keep an internet connection for the full UI.

```sh
git clone https://github.com/zyler-x/Dosely.git
cd Dosely
```

On Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
npm install
python init_db.py
```

On macOS or Linux:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
npm install
python init_db.py
```

`init_db.py` is optional: the app creates the database on first run if it's missing.

Start the Tailwind watcher in one terminal:

```sh
npm run css:watch
```

In another terminal, set a secret key and run the app.

PowerShell:

```powershell
$env:SECRET_KEY = python -c "import secrets; print(secrets.token_hex(32))"
flask --app app run --debug
```

macOS or Linux:

```sh
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
flask --app app run --debug
```

Open <http://127.0.0.1:5000>, create an account, and add a medication.

## Configuration

| Variable | Purpose | Default |
| --- | --- | --- |
| `SECRET_KEY` | Signs sessions and CSRF tokens | Insecure development fallback |
| `PILLBOX_DB` | SQLite database file path | `pillbox.db` in the project directory |

The fallback secret is for local development only.

## Tests

```sh
python -m pip install -r requirements-dev.txt
python -m pytest
```

Tests run against a temporary database and a frozen clock, so they never touch `pillbox.db`. They cover accounts and access, usernames, stock, late logging, schedule editing, the calendar export and account deletion.

## Project layout

```text
app.py            Routes, accounts, and the calendar export
helpers.py        Schedules, stock, intake updates, and reports
init_db.py        Database creation and transaction helpers
templates/        Jinja pages and shared partials
static/           Compiled CSS, JavaScript, and images
schema.sql        SQLite tables
assets/input.css  Tailwind entry point
tests/            Pytest suite (see Tests)
```

## Notes

- **Styles not updating?** Rebuild `static/css/output.css` with `npx @tailwindcss/cli -i ./assets/input.css -o ./static/css/output.css`, or keep `npm run css:watch` running.
- **Menu or time picker not working?** They need the CDN assets, so check your connection.
- **Starting over?** Delete `pillbox.db` and `flask_session/`; the database is recreated on the next run.
- **Schema changes?** Startup creates any missing tables and indexes, but it does not alter tables that already exist. If you upgrade from an older version whose database lacks newer columns (for example `schedules.start_time`), back up `pillbox.db` and either add them by hand (`ALTER TABLE schedules ADD COLUMN start_time TEXT;`) or delete `pillbox.db` so it is recreated. The same applies after any other change to `schema.sql`.
- **Upgrading a database with duplicate usernames?** Usernames are unique ignoring case, so a database that contains both `ana` and `ANA` cannot start. Rename or delete one of those accounts first.
- Passwords are hashed, forms are CSRF-protected, inputs have server-side limits, and everything stays on your machine. Set a real `SECRET_KEY` before putting it online.
- Made with Flask, SQLite, Jinja, Tailwind CSS 4, Flowbite, Flatpickr, and JavaScript.

That's it. Dosely doesn't tell you what to take—it just helps you keep the record straight.
