"""
core/database.py
Central SQLite database — schema creation, migrations, low-level helpers.
All higher-level modules import from here rather than opening their own connections.
"""

import sqlite3
import os
import logging
from contextlib import contextmanager
from typing import Any, List, Tuple

import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from config import DB_PATH, BASE_DIR

logger = logging.getLogger("neuralOS.db")


# ── Schema ─────────────────────────────────────────────────────────────────

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

-- Raw activity events (window switches, file opens, typing bursts …)
CREATE TABLE IF NOT EXISTS activity_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          REAL    NOT NULL,          -- unix timestamp
    event_type  TEXT    NOT NULL,          -- 'window_focus'|'file_open'|'clipboard'|'typing_burst'|'idle'
    app_name    TEXT,
    window_title TEXT,
    file_path   TEXT,
    extra_json  TEXT                       -- arbitrary JSON blob
);

-- Aggregated work sessions
CREATE TABLE IF NOT EXISTS sessions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    start_ts    REAL    NOT NULL,
    end_ts      REAL,
    primary_app TEXT,
    project_tag TEXT,
    focus_score REAL,                      -- 0–1 computed from events
    event_count INTEGER DEFAULT 0
);

-- Cognitive state snapshots received from Person 1
CREATE TABLE IF NOT EXISTS cognitive_states (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          REAL    NOT NULL,
    state       TEXT    NOT NULL,
    load_score  REAL,
    confidence  REAL,
    factors_json TEXT,
    session_id  INTEGER REFERENCES sessions(id)
);

-- Layout decisions
CREATE TABLE IF NOT EXISTS layout_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          REAL    NOT NULL,
    trigger     TEXT,                      -- 'cognitive_state'|'prediction'|'manual'|'project_restore'
    layout_name TEXT    NOT NULL,
    state_at_trigger TEXT,
    session_id  INTEGER REFERENCES sessions(id)
);

-- Per-project saved layout snapshots
CREATE TABLE IF NOT EXISTS project_layouts (
    project_tag TEXT    PRIMARY KEY,
    layout_json TEXT    NOT NULL,
    last_used   REAL
);

-- Knowledge graph node metadata
CREATE TABLE IF NOT EXISTS graph_nodes (
    node_id     TEXT    PRIMARY KEY,
    label       TEXT    NOT NULL,
    node_type   TEXT    NOT NULL,          -- 'concept'|'app'|'file'|'url'
    frequency   INTEGER DEFAULT 1,
    last_seen   REAL,
    first_seen  REAL
);

-- SDK context events (published by third-party apps)
CREATE TABLE IF NOT EXISTS sdk_context_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          REAL    NOT NULL,
    app_id      TEXT    NOT NULL,
    context_type TEXT   NOT NULL,
    payload_json TEXT,
    session_id  INTEGER REFERENCES sessions(id)
);

-- Session replay frames
CREATE TABLE IF NOT EXISTS replay_frames (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  INTEGER NOT NULL REFERENCES sessions(id),
    ts          REAL    NOT NULL,
    frame_type  TEXT    NOT NULL,
    data_json   TEXT
);

CREATE INDEX IF NOT EXISTS idx_events_ts          ON activity_events(ts);
CREATE INDEX IF NOT EXISTS idx_events_app         ON activity_events(app_name);
CREATE INDEX IF NOT EXISTS idx_cog_ts             ON cognitive_states(ts);
CREATE INDEX IF NOT EXISTS idx_layout_ts          ON layout_history(ts);
CREATE INDEX IF NOT EXISTS idx_sdk_app            ON sdk_context_events(app_id);
"""


# ── Connection helpers ─────────────────────────────────────────────────────

def _ensure_dir():
    os.makedirs(BASE_DIR, exist_ok=True)


def get_connection() -> sqlite3.Connection:
    """Return a *persistent* connection (caller must close it)."""
    _ensure_dir()
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def db_cursor():
    """Context manager: yields a cursor, commits on success, rolls back on error."""
    _ensure_dir()
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.cursor()
        yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ── Init ───────────────────────────────────────────────────────────────────

def init_db():
    """Create all tables if they don't exist."""
    _ensure_dir()
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.executescript(SCHEMA)
        conn.commit()
        logger.info("Database initialised at %s", DB_PATH)
    finally:
        conn.close()


# ── Generic helpers ────────────────────────────────────────────────────────

def insert_one(table: str, data: dict) -> int:
    """Insert a single row, return the new rowid."""
    cols   = ", ".join(data.keys())
    placeholders = ", ".join(["?"] * len(data))
    sql    = f"INSERT INTO {table} ({cols}) VALUES ({placeholders})"
    with db_cursor() as cur:
        cur.execute(sql, list(data.values()))
        return cur.lastrowid


def fetch_all(sql: str, params: tuple = ()) -> List[sqlite3.Row]:
    with db_cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def fetch_one(sql: str, params: tuple = ()) -> Any:
    with db_cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()


def execute(sql: str, params: tuple = ()):
    with db_cursor() as cur:
        cur.execute(sql, params)


def executemany(sql: str, rows: List[Tuple]):
    with db_cursor() as cur:
        cur.executemany(sql, rows)
