# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""What the engine does with its stored data at each start (CONVERSION_PLAN.md, section 8).

The engine opens its database in its data folder. When the bridge has named
Home Assistant's config folder, the engine takes the legacy data once:

    1. It copies each legacy PadSpan store into `<data_dir>/pre-import/`, where no copy is there yet.
    2. It imports each engine-owned store by the rule of the table `imports`.
    3. It imports the Traceback segments, and it copies the capture sessions.

Before that, each start checks the database file. A file that fails the check
comes back from the newest snapshot that passes, and the bad file stays in the
data folder under another name (`open_checked`).

A second start imports nothing, and no original file changes. The report says
what each start did, for the engine's `padspan_engine/info` answer and for a repair
issue of the bridge.
"""
from __future__ import annotations

import os
import sqlite3
import time
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import compare, db, folders, importer, snapshots
from .importer import CHANGED, FAILED, IMPORTED, MISSING, UNCHANGED, Outcome

STORAGE_FOLDER = ".storage"
# The endings of the two files that SQLite keeps beside a database in WAL mode. They belong to one database file, so
# they move with it.
WAL_FILES = ("-wal", "-shm")


@dataclass(frozen=True)
class Recovery:
    """What a start did for a database that failed the check: the name under which the bad file is kept, the snapshot
    that the database came back from, each newer snapshot that did not pass, and the fault."""

    fault: str
    bad_file: str
    restored_from: str
    skipped: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {"fault": self.fault, "bad_file": self.bad_file, "restored_from": self.restored_from, "skipped": list(self.skipped)}


def _fault(path: Path) -> str | None:
    """Why the database file does not pass the check at a start, or None when it passes. A file that does not exist
    passes: the engine makes it.

    The check's connection is read-only. A connection that can write removes the two WAL files beside a file that
    is no database, when it closes, and the bad file must stay as it is for a repair. A read-only check keeps the
    WAL file, and it reads the rows that an unclean stop left in the WAL alone.
    """
    if not path.exists():
        return None
    try:
        conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    except sqlite3.Error as err:
        return f"{type(err).__name__}: {err}"
    try:
        rows = conn.execute("PRAGMA quick_check").fetchall()
    except sqlite3.DatabaseError as err:
        return f"{type(err).__name__}: {err}"
    finally:
        conn.close()
    return None if rows == [("ok",)] else f"SQLite's quick check found a fault: {rows[0][0] if rows else 'no answer'}"


def _passing_snapshot(path: Path, found: list[snapshots.Snapshot]) -> tuple[snapshots.Snapshot | None, Path, list[str]]:
    """The newest snapshot whose database passes the check, restored to a file beside the database, and each newer
    snapshot that did not pass."""
    candidate = path.with_name(path.name + ".restore")
    skipped: list[str] = []
    for snapshot in found:
        candidate.unlink(missing_ok=True)
        try:
            snapshots.restore_to(snapshot.path, candidate)
            passes = _fault(candidate) is None
        except (OSError, EOFError, zlib.error):
            passes = False
        if passes:
            return snapshot, candidate, skipped
        skipped.append(snapshot.name)
    candidate.unlink(missing_ok=True)
    return None, candidate, skipped


def open_checked(data_dir: Path, now: float | None = None) -> tuple[sqlite3.Connection, Recovery | None]:
    """The engine's database after the check at a start, and what the check did.

    A database that passes opens as it is. One that fails comes back from the newest snapshot that passes: the bad
    file and its two WAL files get another name, `padspan.db.bad-<UTC time>`, and stay in the data folder for a
    repair, and the snapshot's database takes the name. The bad file moves only after a snapshot passed. With no
    snapshot that passes, the bad file stays where it is and the open raises, so the engine stops and each later
    start finds the same file. The engine never starts on an empty database in the place of a broken one.
    """
    path = data_dir / db.DATABASE_NAME
    fault = _fault(path)
    if fault is None:
        return db.open_database(path), None
    found = snapshots.list_snapshots(data_dir / snapshots.FOLDER)
    snapshot, candidate, skipped = _passing_snapshot(path, found)
    if snapshot is None:
        raise sqlite3.DatabaseError(f"{fault}, and none of {len(found)} snapshots passes the check")
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime(time.time() if now is None else now))
    bad = path.with_name(f"{path.name}.bad-{stamp}")
    os.replace(path, bad)
    for ending in WAL_FILES:
        beside = path.with_name(path.name + ending)
        if beside.exists():
            os.replace(beside, bad.with_name(bad.name + ending))
    os.replace(candidate, path)
    return db.open_database(path), Recovery(fault=fault, bad_file=bad.name, restored_from=snapshot.name, skipped=tuple(skipped))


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
