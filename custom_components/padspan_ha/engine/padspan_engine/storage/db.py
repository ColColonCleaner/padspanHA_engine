# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's database: one SQLite file in WAL mode, with the tables that every store needs.

    meta               the schema version and the database's identifier, which never changes for a file
    imports            one row for each legacy file that the importer took: its name, hash, size and time
    json_rows          each small store that is always read whole, as one JSON value
    settings_choices   each settings key that is a person's choice
    settings_state     each settings key that is the product's own state

entity_tables.py adds one table for each collection of the larger stores.
"""
from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path

from . import entity_tables

SCHEMA_VERSION = 1
DATABASE_NAME = "padspan.db"
BASE_DDL = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS imports (
    name TEXT PRIMARY KEY,
    sha256 TEXT NOT NULL,
    size INTEGER NOT NULL,
    store_version TEXT NOT NULL,
    imported_at REAL NOT NULL,
    result TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS json_rows (
    name TEXT PRIMARY KEY,
    data TEXT NOT NULL,
    updated_at REAL NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS settings_choices (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS settings_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
) WITHOUT ROWID;
"""
# The Traceback history: one row for each frame of a legacy daily segment file, with the time for retention.
FOLDER_DDL = """
CREATE TABLE IF NOT EXISTS traceback_frames (
    segment TEXT NOT NULL,
    ord INTEGER NOT NULL,
    ts REAL,
    doc TEXT NOT NULL,
    PRIMARY KEY (segment, ord)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS traceback_frames_ts ON traceback_frames (ts);
"""


def open_database(path: Path) -> sqlite3.Connection:
    """Opens the database, makes each base table that it lacks, and gives it an identifier at its first open.

    The connection runs in WAL mode where the file system takes it. On a file system that refuses WAL, SQLite keeps
    its rollback journal, and `journal_mode(conn)` says which one runs.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level="DEFERRED")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(BASE_DDL)
    conn.executescript(entity_tables.ddl())
    conn.executescript(FOLDER_DDL)
    with conn:
        conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
        conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('database_id', ?)", (uuid.uuid4().hex,))
    return conn


def journal_mode(conn: sqlite3.Connection) -> str:
    return str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()


def meta(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row[0] if row else None


def quick_check(conn: sqlite3.Connection) -> bool:
    """True when SQLite's quick check finds no fault in the file."""
    try:
        rows = conn.execute("PRAGMA quick_check").fetchall()
    except sqlite3.DatabaseError:
        return False
    return rows == [("ok",)]
