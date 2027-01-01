# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A new database in memory with the engine's schema, for the tests of the schema."""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

SCHEMA = Path(__file__).resolve().parents[2] / "custom_components" / "padspan_ha" / "engine" / "storage" / "schema.sql"
CAPTURE = SCHEMA.with_name("capture.sql")


def new_database(*, as_written: bool = False) -> sqlite3.Connection:
    """An empty database with each table, index and trigger. Each statement is a transaction of its own.

    The script gives the four columns of who and when no default. Here each one has the default 1, and author 1 is a person, so
    that a statement of a test names only what the test is about. `as_written` gives the script itself, with no author.
    """
    text = SCHEMA.read_text(encoding="utf-8")
    if not as_written:
        text = re.sub(r"^(    (?:created|updated)(?:_ms|_by) +INTEGER NOT NULL)", r"\1 DEFAULT 1", text, flags=re.M)
        text += "INSERT INTO author (id, author_type, home_assistant_user_id, name) VALUES (1, 'person', 'made-up-user', 'Made-up person');"
    db = sqlite3.connect(":memory:", isolation_level=None)
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(text)
    return db
