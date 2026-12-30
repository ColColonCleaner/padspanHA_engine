# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A new database in memory with the engine's schema, for the tests of the schema."""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = Path(__file__).resolve().parents[2] / "custom_components" / "padspan_ha" / "engine" / "storage" / "schema.sql"


def new_database() -> sqlite3.Connection:
    """An empty database with each table, index and trigger. Each statement is a transaction of its own."""
    db = sqlite3.connect(":memory:", isolation_level=None)
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA.read_text(encoding="utf-8"))
    return db
