# Dosely

Dosely is a small medication tracker built with Flask and SQLite. It keeps your medication list in order, turns each schedule into a checklist for the day, tracks how much stock you have left, and produces a printable adherence report for appointments. It started as my final project for CS50x.

It is deliberately small: no push notifications, no analytics, no extra dashboards. Just your routine, your stock, and a record you can trust.

> Dosely only records what you enter. It doesn't diagnose, interpret health information, or replace your doctor or pharmacist.

<p align="center">
  <img src="docs/screenshots/today.png" alt="Dosely's Today page with progress, an overdue dose, a low-stock warning, and dose cards" width="720">
</p>

## What it does

- Builds **Today** from your schedules: one card per dose, with large Taken and Skipped buttons and an undo action.
- Supports several schedules per medication, each with its own time, weekdays, and quantity. Editing a schedule keeps the old version, so past reports stay accurate.
- Tracks stock: taking a dose deducts it, undoing restores it, and a per-medication low-stock warning (in days) appears on Today and Medications.
- Flags overdue doses and keeps the count current while Today is open.
- Builds adherence reports by day, medication, and time of day, and prints cleanly.
- Exports active schedules as a weekly `.ics` calendar file with display alarms.
- Works on phones and with a keyboard.

## Using it

1. Create an account.
2. Add a medication with its strength, form, current stock, and one or more schedules. Set the low-stock threshold in days (7 by default).
3. Open **Today** and mark each dose as taken or skipped.
4. Use **Medications** to refill stock, export your schedule to a calendar, edit a schedule, or deactivate something you no longer take.
5. Use **Report** to pick a date range, review adherence, and print it.

## How the report counts adherence

<p align="center">
  <img src="docs/screenshots/report.png" alt="Dosely's Report page with adherence summary and doses by day" width="720">
</p>

Every dose that was due ends as `taken`, `skipped`, or `unlogged`. _Unlogged_ means the time passed and nothing was recorded: a statement about the record, not proof that the medication was missed. Adherence is `taken / (taken + skipped + unlogged)`, and doses not yet due are left out. Each past day follows the schedule version that was in force then. Progress counts doses, not units, so two tablets in one dose is one dose.

## Good to know

- **Usernames ignore capitalization.** `Ana`, `ANA`, and the full-width `ａｎａ` are one account, and so are `José` and `JOSÉ`. Accents are not removed, so `Jose` and `José` are different. Usernames are stored in normalized form; your display name keeps its capitalization.
- **Deleting an account is permanent.** _Delete account_ in the account menu removes your medications, schedules, and dose history. Any other browser still signed in to that account is signed out on its next request.
- **A new medication starts when you add it.** Doses scheduled earlier that same day aren't expected: they don't appear on Today and don't count as missed. The same goes for a new time added to an existing medication; changing only the amount or weekdays of an existing time keeps that dose as it was.
- **Yesterday's doses can be logged until 6:00 AM.** After midnight, a "Yesterday's doses" section lists the unlogged ones, plus any you logged since midnight so you can undo them. They don't count toward today's progress. Change `LATE_LOGGING_UNTIL` in `helpers.py` to move the cutoff.
- **Deactivation starts tomorrow.** Today's remaining doses stay available until midnight, and history remains in reports.
- **Logged doses are protected.** If you edit a schedule, you cannot remove or move a dose already logged today until you undo it on Today.
- **Stock follows the actual dose.** Taking a dose removes what is available; undoing it restores exactly that amount, even if stock was zero when taken. The low-stock threshold belongs to each medication, and the report uses the same calculation.
- **Amounts are capped at 100000** (stock, dose amount, refill, and low-stock days).

## Getting started

You need Python 3.12+. Node.js 20+ is only needed if you want to rebuild the styles, because the compiled CSS is included. Flowbite, Flatpickr, and the font load from CDNs, so keep an internet connection for the full interface.

```sh
git clone https://github.com/zyler-x/Dosely.git
cd Dosely
```

On Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python init_db.py
$env:SECRET_KEY = python -c "import secrets; print(secrets.token_hex(32))"
flask --app app run --debug
```

On macOS or Linux:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python init_db.py
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
flask --app app run --debug
```

Open <http://127.0.0.1:5000>, create an account, and add a medication. `init_db.py` is optional: the app creates the database on first run if it's missing.

**Editing the styles (optional).** Run `npm install` once, then keep `npm run css:watch` running in a separate terminal. For a one-off rebuild: `npx @tailwindcss/cli -i ./assets/input.css -o ./static/css/output.css`.

## Configuration

| Variable     | Purpose                        | Default                                       |
| ------------ | ------------------------------ | --------------------------------------------- |
| `SECRET_KEY` | Signs sessions and CSRF tokens | Insecure development fallback, with a warning |
| `PILLBOX_DB` | SQLite database file path      | `pillbox.db` in the project directory         |

The fallback secret is for local development only; set a real `SECRET_KEY` before putting the app online. A signed-in session lasts 30 days, and _Sign out_ ends it immediately. To demo or record a video without touching real data, point `PILLBOX_DB` at a second file, for example `$env:PILLBOX_DB = "demo.db"`.

## Tests

```sh
python -m pip install -r requirements-dev.txt
python -m pytest
```

The suite has 106 tests. It runs against a temporary database and a frozen clock, so it never touches `pillbox.db`. It covers accounts and access, usernames, stock, late logging, schedule editing, the calendar export, and account deletion.

## Project layout

```text
app.py              Routes, accounts, error pages, and the calendar export
helpers.py          Schedules, stock, dose updates, and the adherence report
init_db.py          Database creation, transactions, and username normalization
schema.sql          SQLite tables, checks, and indexes
templates/          Jinja pages and shared partials
static/             Compiled CSS, JavaScript, and images
assets/input.css    Tailwind entry point
tests/              Pytest suite (see Tests)
requirements*.txt   Python dependencies
package.json        Tailwind CLI, used only to rebuild styles
```

## Design notes

- **Missed doses are derived, not stored.** Only doses that Today shows become rows; the rest are reconstructed from schedule versions and the clock when the report is built, so adherence doesn't depend on which days the app was opened.
- **Status and stock change together.** Marking a dose and updating stock happen in one transaction, and the update depends on the previous status, so a double tap can't deduct twice.
- **Server-rendered pages with a little JavaScript.** `fetch()` only changes a dose status without a reload, and the server answers with the rendered card.

## Troubleshooting

- **Styles not updating?** Rebuild `static/css/output.css` or keep `npm run css:watch` running.
- **Menu or time picker not working?** They need the CDN assets, so check your connection.
- **Starting over?** Delete `pillbox.db` and `flask_session/`; the database is recreated on the next run.
- **Database from an older version?** Startup creates missing tables and indexes but does not alter existing ones. Back up `pillbox.db`, then either add the missing column by hand (for example `ALTER TABLE schedules ADD COLUMN start_time TEXT;`) or delete it so it is recreated. A database with both `ana` and `ANA` cannot start, because usernames are unique ignoring case: rename or delete one of those accounts first.
- Passwords are hashed, forms are CSRF-protected, and inputs have server-side limits. Don't commit `pillbox.db`: it can contain real medication data. It, `flask_session/`, and `.env` are already ignored.

## Use of AI

Claude and ChatGPT were used as help and consultation throughout the project: to plan it, to compare implementation options for several features, to review the code, to test the final version, and to help draft this README. Where a piece of code was substantially shaped by an AI suggestion, a comment in the source says so. The code was reviewed, run, and tested by the author, who is responsible for all of it.

## Made with

Flask, SQLite, Jinja, the CS50 library, Tailwind CSS 4, Flowbite, Flatpickr, and JavaScript. The typeface is Atkinson Hyperlegible Next.

---

Dosely doesn't tell you what to take. It just helps you keep the record straight.
