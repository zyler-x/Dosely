# Developed with help from Claude and then reviewed and tested by me
"""Create a fictional Dosely demo database for screenshots, the video, or a tour.

Run it 30-45 minutes before recording. The three medications are scheduled
relative to the moment the script runs, so by the time the camera is on, the
first doses are overdue and the last one is still upcoming.

Usage:
    python seed_demo.py
    python seed_demo.py --database demo.db
    python seed_demo.py --days 21
    python seed_demo.py --ago 35   # already-overdue doses, no waiting

The script writes to demo.db by default and refuses to touch pillbox.db or a
database that already contains other users unless --force is passed. Running it
again replaces only the demo account.

Sign in with username "demo" and password "demo1234".
"""

import argparse
import os
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from werkzeug.security import generate_password_hash

BASE = Path(__file__).resolve().parent
SCHEMA = BASE / "schema.sql"
DEFAULT_DB = BASE / "demo.db"

DEMO_USERNAME = "demo"
DEMO_NAME = "Ana Demo"
DEMO_PASSWORD = "demo1234"

# Minutes after the script runs. A dose that already passed at creation does not
# count as expected for today, so all three are in the future when they are
# inserted. After a 30-45 minute setup, the 5 and 20 minute doses are overdue and
# the 3 hour dose is still ahead. Change the 20 to 40 if you want the middle card
# to still read "Due" when recording starts.
MEDICATIONS = [
    {
        "name": "Levothyroxine",
        "dosage": "50 mcg",
        "form": "tablet",
        "stock_current": 2,  # two days left at one tablet a day: below stock_min
        "stock_min": 7,
        "notes": "Take on an empty stomach.",
        "history_time": "06:30",
        "today_offset_minutes": 5,
    },
    {
        "name": "Metformin",
        "dosage": "500 mg",
        "form": "tablet",
        "stock_current": 46,
        "stock_min": 7,
        "notes": "Take with food.",
        "history_time": "13:00",
        "today_offset_minutes": 20,
    },
    {
        "name": "Atorvastatin",
        "dosage": "20 mg",
        "form": "tablet",
        "stock_current": 18,
        "stock_min": 7,
        "notes": "Take with water.",
        "history_time": "21:00",
        "today_offset_minutes": 180,
    },
]

WEEKDAYS = "0,1,2,3,4,5,6"
QUANTITY = 1.0


def connect(db_path):
    connection = sqlite3.connect(db_path, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


def format_time_label(value):
    """Match the app's 12-hour labels without importing Flask."""
    hour, minute = (int(part) for part in str(value)[:5].split(":"))
    suffix = "AM" if hour < 12 else "PM"
    return f"{hour % 12 or 12}:{minute:02d} {suffix}"


def check_safety(connection, target, force):
    """Refuse to add demo data to a database that already has real users."""
    has_users = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'users'"
    ).fetchone()
    if not has_users:
        return

    other_users = connection.execute(
        "SELECT COUNT(*) AS count FROM users WHERE username <> ?",
        (DEMO_USERNAME,),
    ).fetchone()["count"]
    if other_users and not force:
        raise SystemExit(
            f"{target} already has {other_users} other user(s). Point --database "
            "at a separate demo file, or pass --force to add the demo account anyway."
        )


def remove_demo_account(connection):
    """Delete only the demo user and its children, so reruns stay clean."""
    row = connection.execute(
        "SELECT id FROM users WHERE username = ?", (DEMO_USERNAME,)
    ).fetchone()
    if row is None:
        return

    user_id = row["id"]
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


def status_for(day, schedule_number, missed_day):
    """A deterministic mix of taken, skipped, and missing history.

    A missing row is not inserted; the report derives it as unlogged. One whole
    day is left without rows so the report shows a day the app was not opened.
    """
    if day == missed_day:
        return None

    # Each schedule gets a repeating seven-day mix: five taken, one skipped,
    # one without a row. The missed day above adds a full unlogged day.
    marker = (day.toordinal() + schedule_number * 5) % 7
    if marker <= 4:
        return "taken"
    if marker == 5:
        return "skipped"
    return None


def seed(connection, days, now=None):
    now = now or datetime.now()
    today = now.date()
    yesterday = today - timedelta(days=1)
    history_start = today - timedelta(days=days)
    missed_day = today - timedelta(days=3)
    # Start the historical schedule well before the reported history so the
    # report never sees a schedule that begins mid-period.
    history_schedule_start = today - timedelta(days=days + 20)
    start_time = now.strftime("%H:%M")

    # Compute all three times first: refuse before writing anything if the last
    # dose would cross midnight, because Today only shows the current date.
    today_times = []
    for medication in MEDICATIONS:
        scheduled_at = now + timedelta(minutes=medication["today_offset_minutes"])
        if scheduled_at.date() != today:
            raise SystemExit(
                "The last demo dose would fall after midnight. Run "
                "seed_demo.py earlier in the day, at least three hours before "
                "midnight."
            )
        today_times.append(
            (medication["name"], scheduled_at.strftime("%H:%M"))
        )

    remove_demo_account(connection)

    user_id = connection.execute(
        "INSERT INTO users (username, hash, name) VALUES (?, ?, ?)",
        (DEMO_USERNAME, generate_password_hash(DEMO_PASSWORD), DEMO_NAME),
    ).lastrowid

    expected = 0
    recorded = 0
    taken = 0
    skipped = 0

    for number, medication in enumerate(MEDICATIONS, start=1):
        medication_id = connection.execute(
            """INSERT INTO medications
               (user_id, name, dosage, form, stock_current, stock_min, notes, active)
               VALUES (?, ?, ?, ?, ?, ?, ?, 1)""",
            (
                user_id,
                medication["name"],
                medication["dosage"],
                medication["form"],
                float(medication["stock_current"]),
                float(medication["stock_min"]),
                medication["notes"],
            ),
        ).lastrowid

        # Past days use a realistic, stable time so the report's time-of-day
        # table has morning, afternoon, and evening rows.
        history_schedule_id = connection.execute(
            """INSERT INTO schedules
               (medication_id, time, weekdays, quantity, start_date, end_date, start_time)
               VALUES (?, ?, ?, ?, ?, ?, NULL)""",
            (
                medication_id,
                medication["history_time"],
                WEEKDAYS,
                QUANTITY,
                history_schedule_start.isoformat(),
                yesterday.isoformat(),
            ),
        ).lastrowid

        day = history_start
        while day <= yesterday:
            expected += 1
            status = status_for(day, number, missed_day)
            if status is not None:
                scheduled = datetime.strptime(
                    f"{day.isoformat()}T{medication['history_time']}",
                    "%Y-%m-%dT%H:%M",
                )
                connection.execute(
                    """INSERT OR IGNORE INTO intakes
                       (schedule_id, scheduled_at, status, quantity,
                        stock_deducted, logged_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        history_schedule_id,
                        scheduled.strftime("%Y-%m-%dT%H:%M"),
                        status,
                        QUANTITY,
                        QUANTITY if status == "taken" else 0.0,
                        (scheduled + timedelta(minutes=12)).isoformat(timespec="minutes"),
                    ),
                )
                recorded += 1
                if status == "taken":
                    taken += 1
                else:
                    skipped += 1
            day += timedelta(days=1)

        # Today uses a version that starts at the moment the script runs. The
        # start_time is what makes the app treat these as today's doses even
        # though the historical schedule ends yesterday.
        today_time = today_times[number - 1][1]
        today_schedule_id = connection.execute(
            """INSERT INTO schedules
               (medication_id, time, weekdays, quantity, start_date, end_date, start_time)
               VALUES (?, ?, ?, ?, ?, NULL, ?)""",
            (
                medication_id,
                today_time,
                WEEKDAYS,
                QUANTITY,
                today.isoformat(),
                start_time,
            ),
        ).lastrowid
        connection.execute(
            """INSERT INTO intakes (schedule_id, scheduled_at, status, quantity)
               VALUES (?, ?, 'pending', ?)""",
            (today_schedule_id, f"{today.isoformat()}T{today_time}", QUANTITY),
        )

    return {
        "expected": expected,
        "recorded": recorded,
        "taken": taken,
        "skipped": skipped,
        "unlogged": expected - recorded,
        "today_times": today_times,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Create a fictional Dosely demo database."
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=Path(os.environ.get("PILLBOX_DB", DEFAULT_DB)),
        help="Where to write the demo database (default: demo.db or PILLBOX_DB).",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=14,
        help="Days of history to generate (default: 14).",
    )
    parser.add_argument(
        "--ago",
        type=int,
        default=0,
        metavar="MINUTES",
        help=(
            "Pretend the script ran this many minutes ago, so the first doses "
            "are already overdue when you open Today."
        ),
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow seeding pillbox.db or a database that has other users.",
    )
    args = parser.parse_args()

    if args.days < 7:
        parser.error("--days must be at least 7 so the report has useful history.")
    if args.ago < 0:
        parser.error("--ago cannot be negative.")

    real_now = datetime.now()
    seed_now = real_now - timedelta(minutes=args.ago)
    if seed_now.date() != real_now.date():
        parser.error("--ago must keep the simulated start on the same day.")

    target = args.database.expanduser()
    if not target.is_absolute():
        target = Path.cwd() / target
    target = target.resolve()

    if target.exists() and target.is_dir():
        parser.error(f"{target} is a directory, not a database file.")
    if target.name.lower() == "pillbox.db" and not args.force:
        raise SystemExit(
            "Refusing to seed pillbox.db. Use demo.db, set PILLBOX_DB to a demo "
            "file, or pass --force if you really mean it."
        )
    if not SCHEMA.exists():
        raise SystemExit(f"Could not find schema.sql next to {Path(__file__).name}.")

    target.parent.mkdir(parents=True, exist_ok=True)
    connection = connect(target)
    try:
        check_safety(connection, target, args.force)
        connection.executescript(SCHEMA.read_text(encoding="utf-8"))
        with connection:
            counts = seed(connection, args.days, now=seed_now)
    finally:
        connection.close()

    print(f"Demo database ready: {target}")
    print(f"Sign in as {DEMO_USERNAME!r} with password {DEMO_PASSWORD!r}.")
    if args.ago:
        print(f"Simulating a seed run {args.ago} minutes ago.")
    print(
        f"{len(MEDICATIONS)} medications, {counts['recorded']} recorded doses "
        f"({counts['taken']} taken, {counts['skipped']} skipped)."
    )
    print(
        f"{counts['unlogged']} expected doses were deliberately left without a row; "
        "the report derives them as unlogged."
    )
    print("Today's doses:")
    for name, time_value in counts["today_times"]:
        print(f"  {name} at {format_time_label(time_value)}")

    # Each medication takes one unit a day in this demo, so stock is also days left.
    low = next(
        (medication for medication in MEDICATIONS
         if medication["stock_current"] < medication["stock_min"]),
        None,
    )
    if low is not None:
        unit = low["form"] or "dose"
        unit_label = unit if unit.endswith("s") else f"{unit}s"
        print(
            f"{low['name']} has {low['stock_current']:g} {unit_label} left "
            f"({low['stock_current']:g} days at its current schedule), below its "
            f"{low['stock_min']:g}-day threshold, "
            'so Today shows "Medication running low".'
        )
    print("The data is fictional. Point PILLBOX_DB at this file before starting the app.")


if __name__ == "__main__":
    main()
