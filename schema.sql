CREATE TABLE IF NOT EXISTS users (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    username    TEXT NOT NULL UNIQUE,
    hash        TEXT NOT NULL,
    name        TEXT NOT NULL,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS medications (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL REFERENCES users(id),
    name           TEXT NOT NULL,
    dosage         TEXT NOT NULL,            -- e.g. "500 mg"
    form           TEXT,                     -- 'pill' | 'syrup' | 'drops' ...
    stock_current  REAL NOT NULL DEFAULT 0   -- units left (never < 0)
                   CHECK (stock_current >= 0),
    stock_min      REAL NOT NULL DEFAULT 7   -- low-stock alert threshold, in days
                   CHECK (stock_min >= 0),
    notes          TEXT,                     -- "with food", "fasting" ...
    active         INTEGER NOT NULL DEFAULT 1
                   CHECK (active IN (0, 1)),
    created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- A schedule never changes meaning. To change it, close it with end_date and
-- create a new one: history keeps the schedule that was in force.
CREATE TABLE IF NOT EXISTS schedules (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    medication_id  INTEGER NOT NULL REFERENCES medications(id),
    time           TEXT NOT NULL,            -- "08:30" (local time)
    weekdays       TEXT NOT NULL DEFAULT '0,1,2,3,4,5,6',  -- 0 = Monday
    quantity       REAL NOT NULL DEFAULT 1   -- units per intake
                   CHECK (quantity > 0),
    start_date     DATE NOT NULL,
    end_date       DATE,                     -- NULL = currently in force
    start_time     TEXT,                     -- "17:05": on start_date only, doses before this
                                             -- time are not expected. NULL = the whole day
    CHECK (end_date IS NULL OR end_date >= start_date)
);

CREATE TABLE IF NOT EXISTS intakes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    schedule_id     INTEGER NOT NULL REFERENCES schedules(id),
    scheduled_at    TEXT NOT NULL,           -- local ISO "2026-11-07T08:30"
    status          TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'taken', 'skipped')),
    quantity        REAL NOT NULL            -- units per scheduled dose
                    CHECK (quantity > 0),
    stock_deducted  REAL NOT NULL DEFAULT 0  -- units actually removed from stock
                    CHECK (stock_deducted >= 0 AND stock_deducted <= quantity),
    logged_at       TEXT,                    -- when it was logged (local ISO)
    UNIQUE (schedule_id, scheduled_at)       -- avoids duplicates on generation
);

CREATE INDEX IF NOT EXISTS idx_medications_user
    ON medications(user_id, active);
CREATE INDEX IF NOT EXISTS idx_intakes_scheduled_at
    ON intakes(scheduled_at);
CREATE INDEX IF NOT EXISTS idx_schedules_medication_dates
    ON schedules(medication_id, start_date, end_date);

-- Usernames are identifiers, so ANA and ana must be the same account. The app stores them in
-- the canonical form of normalize_username() (NFKC + casefold, any alphabet) and compares only
-- that. This index is a safety net underneath: SQLite's UNIQUE is case-sensitive and LOWER()
-- only handles ASCII, so it stops a direct INSERT from creating an ASCII case variant.
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_nocase
    ON users(LOWER(username));
