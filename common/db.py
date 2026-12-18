"""SQLite schema and connection.

candidates: raw items found by collectors (not yet verified).
events:     verified events extracted from official pages (what the site shows).
"""
from __future__ import annotations

import sqlite3

from common.config import DATA_DIR, DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS candidates (
    id            INTEGER PRIMARY KEY,
    source_id     TEXT NOT NULL,
    url           TEXT NOT NULL UNIQUE,
    title         TEXT,
    published_at  TEXT,
    raw_json      TEXT,
    found_at      TEXT NOT NULL DEFAULT (datetime('now')),
    status        TEXT NOT NULL DEFAULT 'new'   -- new | extracted | rejected | error
);

CREATE TABLE IF NOT EXISTS events (
    id              INTEGER PRIMARY KEY,
    candidate_id    INTEGER REFERENCES candidates(id),
    title           TEXT NOT NULL,
    start_date      TEXT,
    end_date        TEXT,
    time_text       TEXT,
    venue           TEXT,
    area            TEXT,
    lat             REAL,
    lng             REAL,
    price           TEXT,
    entry           TEXT,
    deadline        TEXT,
    category        TEXT,
    subcategory     TEXT,
    tags            TEXT,      -- JSON array
    official_url    TEXT NOT NULL UNIQUE,
    source_id       TEXT,
    summary         TEXT,      -- own words, <= 80 chars
    verified        INTEGER NOT NULL DEFAULT 0,
    fetched_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Peatix pages already fetched (incl. out-of-area / online ones), so they are not fetched again
CREATE TABLE IF NOT EXISTS peatix_seen (
    url       TEXT PRIMARY KEY,
    seen_at   TEXT NOT NULL DEFAULT (datetime('now'))
);

-- スポーツエントリー race pages: entry items (fee, start time, closed or not) and the entry deadline
CREATE TABLE IF NOT EXISTS race_details (
    url         TEXT PRIMARY KEY,   -- = events.official_url
    items_json  TEXT NOT NULL,      -- [{name, fee, fee_text, start, closed, soon}]
    kinds       TEXT,               -- JSON: the site's kinds, e.g. ["マラソン大会・ランニング", "10Km", "5Km未満"]
    deadline    TEXT,               -- YYYY-MM-DD, end of the entry period when the page states one
    fetched_at  TEXT NOT NULL       -- JST
);

CREATE INDEX IF NOT EXISTS idx_events_dedupe ON events(title, start_date, venue);
CREATE INDEX IF NOT EXISTS idx_events_start ON events(start_date);
"""


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


MIGRATIONS = [
    "ALTER TABLE candidates ADD COLUMN note TEXT",  # verdict / reason / error from stage 2
    "ALTER TABLE events ADD COLUMN address TEXT",
]


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        for sql in MIGRATIONS:
            try:
                conn.execute(sql)
            except sqlite3.OperationalError:  # already applied
                pass
