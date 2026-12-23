# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""What the engine does with its stored data at each start (CONVERSION_PLAN.md, section 8).

The engine opens its database in its data folder. When the bridge has named
Home Assistant's config folder, the engine takes the legacy data once:

    1. It copies each legacy PadSpan store into `<data_dir>/pre-import/`, where no copy is there yet.
    2. It imports each engine-owned store by the rule of the table `imports`.
    3. It imports the Traceback segments, and it copies the capture sessions.

A second start imports nothing, and no original file changes. The report says
what each start did, for the engine's `padspan_engine/info` answer and for a repair
issue of the bridge.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import compare, db, folders, importer
from .importer import CHANGED, FAILED, IMPORTED, MISSING, UNCHANGED, Outcome

STORAGE_FOLDER = ".storage"


def round_trip(conn: sqlite3.Connection, storage_dir: Path) -> tuple[dict[str, list[str]], list[str]]:
    """Compares each engine-owned store file of a folder with the export of the same store from the database.

    Returns each store that differs with its differences, and the name of each store that the folder lacks. A
    difference names a place and a kind, never a value (compare.py). The settings count by their engine part, because
    the bridge owns the other keys.
    """
    differs: dict[str, list[str]] = {}
    lacking: list[str] = []
    for name in sorted(importer.mappers()):
        path = storage_dir / name
        if not path.is_file():
            lacking.append(name)
            continue
        try:
            data, _version = importer.read_store(path.read_bytes(), name)
        except importer.ImportError_ as err:
            differs[name] = [f"the file does not read: {err}"]
            continue
        expected = importer.engine_part_of_settings(data) if name == importer.SETTINGS_STORE else data
        allowed = {**importer.LOAD_CHANGES.get(name, {}), **importer.NOT_CARRIED.get(name, {})}
        found = compare.differences(expected, importer.export_store(conn, name), allowed)
        if found:
            differs[name] = found
    return differs, lacking


@dataclass(frozen=True, slots=True)
class Report:
    """One start's work on the stored data."""

    database_id: str
    schema_version: str
    journal_mode: str
    healthy: bool
    originals_copied: int
    outcomes: tuple[Outcome, ...]

    def names(self, action: str) -> list[str]:
        return [o.name for o in self.outcomes if o.action == action]

    def as_dict(self) -> dict[str, Any]:
        return {
            "database_id": self.database_id, "schema_version": self.schema_version, "journal_mode": self.journal_mode,
            "healthy": self.healthy, "originals_copied": self.originals_copied,
            "imported": self.names(IMPORTED), "unchanged": len(self.names(UNCHANGED)), "missing": len(self.names(MISSING)),
            "changed": self.names(CHANGED),
            "failed": [{"name": o.name, "reason": o.reason} for o in self.outcomes if o.action == FAILED],
            "notes": [{"name": o.name, "note": o.reason} for o in self.outcomes if o.action == IMPORTED and o.reason],
        }


def open_database(data_dir: Path) -> sqlite3.Connection:
    """The engine's database in its data folder, with each table that it lacks."""
    return db.open_database(data_dir / db.DATABASE_NAME)


def take_legacy_data(conn: sqlite3.Connection, config_dir: Path, data_dir: Path) -> Report:
    """Runs the three steps above, and gives the report. A config folder with no `.storage` gives a report with no outcome."""
    storage_dir = config_dir / STORAGE_FOLDER
    copied: list[str] = []
    outcomes: list[Outcome] = []
    if storage_dir.is_dir():
        copied = importer.copy_originals(storage_dir, data_dir)
        outcomes += importer.import_all(conn, storage_dir)
        outcomes += folders.import_traceback_segments(conn, storage_dir)
        outcomes += folders.copy_capture_sessions(conn, storage_dir, data_dir)
    return Report(database_id=db.meta(conn, "database_id") or "", schema_version=db.meta(conn, "schema_version") or "",
                  journal_mode=db.journal_mode(conn), healthy=db.quick_check(conn), originals_copied=len(copied),
                  outcomes=tuple(outcomes))
