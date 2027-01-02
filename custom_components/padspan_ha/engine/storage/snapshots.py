# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The snapshots: what each one holds, its file, and which ones the engine keeps (docs/08_BACKUP_AND_RECOVERY.md, 8.2).

A snapshot is a database file with the house's setup, the configuration changes and the calibration's results. It has
every table, and the tables of `LEFT_OUT` are empty in it, apart from the rows that say where each
device was last.
"""

from __future__ import annotations

import re
import shutil
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from . import database_file
from .configuration_changes import RECORDED, columns_of, tables_of
from .connection import connect, set_pragma, transaction

FOLDER = "snapshots"
# Why a snapshot exists. An act that can lose something gives its own word, such as `room_merge`.
DAILY = "daily"
BEFORE_UPGRADE = "before_upgrade"
AFTER_UPGRADE = "after_upgrade"
BEFORE_RESTORE = "before_restore"

DAY_MS = 86_400_000
DAYS_KEPT = 7
WEEKS_KEPT = 4
OTHERS_KEPT = 3
MOST_BYTES = 1_000_000_000
MOST_OF_THE_FREE_SPACE = 0.1

# The tables whose rows a snapshot does not hold, as the head of `schema.sql` lists them. For two of them, the value is
# the condition for the rows that it still holds: the newest location and the newest time in a room of each device.
LEFT_OUT: dict[str, str | None] = {
    "positioning_signal_strength": None,
    "positioning_device_location": "(device_id, solved_ms) IN"
    " (SELECT device_id, max(solved_ms) FROM live.positioning_device_location GROUP BY device_id)",
    "positioning_room_span": "(device_id, start_ms) IN"
    " (SELECT device_id, max(start_ms) FROM live.positioning_room_span WHERE room_id IS NOT NULL GROUP BY device_id)",
    "identifier_heard_span": None,
    "identifier_heard_span_scanner": None,
    "vacuum_outing_track_point": None,
    "guest_stay": None,
    "guest_stay_room_span": None,
    "guest_stay_pre_engine_total": None,
    "guest_stay_pre_engine_total_room": None,
    "guest_stay_off_limits_room": None,
    "guest_stay_recipient": None,
    "guest_stay_notification": None,
}
# The engine updates these tables all the time, so a change in them alone asks for no daily snapshot.
ALWAYS_CHANGING = ("identifier_", "positioning_", "client_", "device")

_NAME = re.compile(r"padspan-(\d{8}-\d{6}-\d{3})-([a-z][a-z0-9_]*)\.db")
_TIME = "%Y%m%d-%H%M%S"


@dataclass(frozen=True, slots=True)
class Snapshot:
    """One snapshot, as its file's name describes it."""

    path: Path
    created_ms: int
    reason: str


def snapshot_path(folder: Path, reason: str, now_ms: int) -> Path:
    """The file for a new snapshot. Its name holds the time in UTC and the reason."""
    time = datetime.fromtimestamp(now_ms // 1000, timezone.utc).strftime(_TIME)
    path = folder / f"padspan-{time}-{now_ms % 1000:03d}-{reason}.db"
    if not _NAME.fullmatch(path.name):
        raise ValueError(f"a snapshot's reason is a word in lower case: {reason}")
    return path


def snapshots_in(folder: Path) -> list[Snapshot]:
    """The snapshots in a folder, the newest one first."""
    found = []
    for path in folder.glob("padspan-*.db"):
        if match := _NAME.fullmatch(path.name):
            second = datetime.strptime(match[1][:-4], _TIME).replace(tzinfo=timezone.utc)
            found.append(Snapshot(path, int(second.timestamp()) * 1000 + int(match[1][-3:]), match[2]))
    return sorted(found, key=lambda snapshot: (snapshot.created_ms, snapshot.path.name), reverse=True)


def create_snapshot(live: Path, folder: Path, reason: str, now_ms: int) -> Snapshot:
    """Writes one snapshot from the database file `live`, which stays in use. It reads the file in one transaction."""
    target = snapshot_path(folder, reason, now_ms)
    folder.mkdir(parents=True, exist_ok=True)
    part = database_file.new_part(target)
    with closing(connect(part, create=True)) as db:
        set_pragma(db, "foreign_keys", "OFF", 0)
        db.execute("ATTACH ? AS live", (f"{live.resolve().as_uri()}?mode=ro",))
        with transaction(db):
            _copy(db)
        db.execute("DETACH live")
        database_file.full_check(db)
    database_file.finish_part(part, target)
    return Snapshot(target, now_ms, reason)


def _copy(db: sqlite3.Connection) -> None:
    """Copies the schema and the rows. The indexes come after the rows, because that is faster, and the triggers come
    last, because no trigger may run for a copied row."""
    objects = db.execute(
        "SELECT type, name, sql FROM live.sqlite_master WHERE sql IS NOT NULL ORDER BY rowid"
    ).fetchall()
    for kind, name, sql in objects:
        if kind == "table" and not name.startswith("sqlite_"):
            db.execute(sql)
    for table in tables_of(db):
        condition = LEFT_OUT.get(table, "1")
        if condition is not None:
            names = ", ".join(columns_of(db, table).names)
            db.execute(f"INSERT INTO main.{table} ({names}) SELECT {names} FROM live.{table} WHERE {condition}")
    db.execute("DELETE FROM main.sqlite_sequence")
    db.execute("INSERT INTO main.sqlite_sequence (name, seq) SELECT name, seq FROM live.sqlite_sequence")
    for wanted in ("index", "view", "trigger"):
        for kind, _name, sql in objects:
            if kind == wanted:
                db.execute(sql)
    database_file.set_identity(db, db.execute("PRAGMA live.user_version").fetchone()[0])


def setup_changed_since(db: sqlite3.Connection, since_ms: int) -> bool:
    """True when a person or the engine changed the setup or the calibration after this time."""
    if db.execute("SELECT 1 FROM configuration_act WHERE acted_ms > ? LIMIT 1", (since_ms,)).fetchone():
        return True
    return any(
        db.execute(f"SELECT 1 FROM {table} WHERE updated_ms > ? LIMIT 1", (since_ms,)).fetchone()
        for table in tables_of(db)
        if (table in RECORDED or table.startswith(("calibration_", "accuracy_", "furniture_", "floorplan_")))
        and not table.startswith(ALWAYS_CHANGING)
    )


def delete_old_snapshots(folder: Path, now_ms: int, *, free_bytes: Callable[[Path], int] | None = None) -> list[Path]:
    """Deletes each snapshot that the engine need not keep, and each unfinished file. Gives the deleted files.

    It keeps the newest one of each of the last 7 days and of the last 4 weeks, and the 3 newest ones from before an act
    or an upgrade. Together they stay below the two size limits. The newest snapshot of all always stays.
    """
    deleted = []
    for part in folder.glob(f"*{database_file.PART}*"):
        part.unlink(missing_ok=True)
        deleted.append(part)
    existing = snapshots_in(folder)
    kept: list[Snapshot] = []
    days: set[int] = set()
    weeks: set[int] = set()
    others = 0
    for snapshot in existing:
        day, week = snapshot.created_ms // DAY_MS, snapshot.created_ms // (7 * DAY_MS)
        is_other = snapshot.reason != DAILY and others < OTHERS_KEPT
        is_of_a_day = day > now_ms // DAY_MS - DAYS_KEPT and day not in days
        is_of_a_week = week > now_ms // (7 * DAY_MS) - WEEKS_KEPT and week not in weeks
        if is_other or is_of_a_day or is_of_a_week or not kept:
            kept.append(snapshot)
            others += is_other
            days.add(day)
            weeks.add(week)
    sizes = {snapshot.path: snapshot.path.stat().st_size for snapshot in kept}
    free = free_bytes(folder) if free_bytes else shutil.disk_usage(folder).free if kept else 0
    # The kept files count as free here, or the limit would shrink with each snapshot.
    limit = min(MOST_BYTES, MOST_OF_THE_FREE_SPACE * (free + sum(sizes.values())))
    while len(kept) > 1 and sum(sizes[snapshot.path] for snapshot in kept) > limit:
        kept.pop()
    for snapshot in existing:
        if snapshot not in kept:
            snapshot.path.unlink(missing_ok=True)
            deleted.append(snapshot.path)
    return deleted
