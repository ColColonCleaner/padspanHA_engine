# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The check at the start, and the restore of a snapshot (docs/08_BACKUP_AND_RECOVERY.md, 8.4, 8.5).

A restore builds a complete new file beside the present one: a copy of a snapshot, with what the present file alone
has. Only then does the new file take the database's name. So a stop in the middle leaves the present file.
"""

from __future__ import annotations

import logging
import os
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Callable

from . import database_file, migrations
from .configuration_changes import ENGINE, author_id, columns_of, tables_of
from .connection import DatabaseRefused, connect, pragma, set_pragma, transaction
from .snapshots import LEFT_OUT, snapshots_in

_LOGGER = logging.getLogger(__name__)
# The end of a counter that no file can give. No home creates so many rows between two snapshots.
COUNTER_STEP = 1_000_000
DAMAGE = frozenset({sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB})
VACATION_KEY = "configuration_key GLOB 'vacation_*'"


@dataclass(slots=True)
class Restored:
    """What a restore did, for the log, the repair issue and the diagnostics."""

    snapshot: Path
    # The damaged file under its new name. None: a person chose the restore, or no file was there.
    damaged: Path | None = None
    # Each part that the present file could not give.
    lost: list[str] = field(default_factory=list)


# -- the check at the start -------------------------------------------------------------------------------------------


def check_at_start(path: Path, snapshot_folder: Path, now_ms: int) -> Restored | None:
    """Makes sure that the database file is whole before the engine opens it. None: it is, or this is a new home.

    When the file is damaged or missing, the newest snapshot that passes the check replaces it. When no snapshot can,
    the error says so and no file moves.
    """
    if path.exists():
        fault = damage_of(path)
        if fault is None:
            return None
    elif snapshots_in(snapshot_folder):
        fault = "the file is missing"
    else:
        return None
    for snapshot in snapshots_in(snapshot_folder):
        part = database_file.new_part(path)
        try:
            lost = build(snapshot.path, path if path.exists() else None, part, now_ms)
        except (DatabaseRefused, sqlite3.Error, OSError) as error:
            _LOGGER.warning("The snapshot %s cannot replace the database: %s", snapshot.path.name, error)
            continue
        damaged = move_away(path, now_ms) if path.exists() else None
        database_file.finish_part(part, path)
        return Restored(snapshot.path, damaged, lost)
    raise DatabaseRefused(f"the database {path} is damaged, and no snapshot can replace it: {fault}")


def damage_of(path: Path) -> str | None:
    """What is wrong with the file. None: nothing. It opens the file only to read, because a connection that can write
    would delete the log beside a damaged file."""
    try:
        with closing(_open_to_read(path)) as db:
            database_file.schema_version(db)
            database_file.quick_check(db)
    except database_file.DatabaseDamaged as error:
        return str(error)
    except sqlite3.DatabaseError as error:
        if getattr(error, "sqlite_errorcode", sqlite3.SQLITE_OK) & 0xFF not in DAMAGE:
            raise
        return str(error)
    return None


def _open_to_read(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, autocommit=True)


def move_away(path: Path, now_ms: int) -> Path:
    """Gives a damaged file and its log a new name, so that a person can still repair them."""
    target = path.with_name(f"{path.name}.bad-{now_ms}")
    for ending in ("-wal", ""):
        file = path.with_name(path.name + ending)
        if file.exists() and file.stat().st_size:  # an empty log holds nothing to repair
            os.replace(file, target.with_name(target.name + ending))
        file.unlink(missing_ok=True)
    path.with_name(path.name + "-shm").unlink(missing_ok=True)
    return target


# -- the new file ------------------------------------------------------------------------------------------------------


def build(snapshot: Path, present: Path | None, part: Path, now_ms: int) -> list[str]:
    """Writes the restored database into `part` and checks it. Gives each part that the present file could not give."""
    check_file(snapshot)
    with closing(connect(part, create=True)) as db:
        with closing(_open_to_read(snapshot)) as source:
            source.backup(db)
        migrations.migrate(db, part, keep_copy=False)
        refuse_other_schema(db)
        set_pragma(db, "foreign_keys", "OFF", 0)
        damaged = None if present is None else _damage_for(db, present)
        if present is not None and damaged is not None:
            db.execute("ATTACH ? AS present", (f"{present.resolve().as_uri()}?mode=ro",))
            lost = _take_from_present(db, damaged, now_ms)
            db.execute("DETACH present")
        else:
            lost = ["everything since the snapshot"]
            with transaction(db):
                _raise_counters(db, None)
                db.execute("UPDATE device SET guest_tag = 0 WHERE guest_tag = 1")
        set_pragma(db, "foreign_keys", "ON", 1)
        database_file.full_check(db)
    return lost


def check_file(path: Path) -> None:
    """Refuses a file from elsewhere that is damaged or that is no database of PadSpan (docs/05_SQLITE_RULES.md, 5.7)."""
    with closing(_open_to_read(path)) as db:
        set_pragma(db, "trusted_schema", "OFF", 0)
        set_pragma(db, "cell_size_check", "ON", 1)
        set_pragma(db, "mmap_size", "0", 0)
        database_file.schema_version(db)
        database_file.full_check(db)


def refuse_other_schema(db: sqlite3.Connection) -> None:
    """Refuses a database whose tables, indexes, triggers or views differ from the script."""
    with closing(sqlite3.connect(":memory:", autocommit=True)) as script:
        script.executescript(database_file.SCRIPT.read_text(encoding="utf-8"))
        different = _schema_of(db) ^ _schema_of(script)
    if different:
        raise DatabaseRefused(
            f"the file differs from PadSpan's schema, such as in {min(name for _kind, name, _sql in different)}"
        )


def _schema_of(db: sqlite3.Connection) -> set[tuple[str, str, str]]:
    """Each part of one schema. A rename puts a table's name into quotes, which changes nothing."""
    rows = db.execute("SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite!_%' ESCAPE '!'")
    return {(kind, name, re.sub(r'^CREATE TABLE "(\w+)"', r"CREATE TABLE \1", sql)) for kind, name, sql in rows}


def _damage_for(db: sqlite3.Connection, present: Path) -> set[str] | None:
    """The damaged tables in the present file. None: nothing can read that file, or it has another schema version."""
    try:
        with closing(_open_to_read(present)) as other:
            if pragma(other, "user_version") != pragma(db, "user_version"):
                return None
        return unreadable_tables(present, [*tables_of(db), "sqlite_sequence"])
    except sqlite3.DatabaseError:
        return None


# -- what the present file alone has -----------------------------------------------------------------------------------


def unreadable_tables(present: Path, tables: list[str]) -> set[str]:
    """The tables with a damaged page. They are found on a connection of their own, because after one read of a damaged
    page, SQLite refuses each write on the same connection (measured)."""
    damaged = set()
    with closing(_open_to_read(present)) as db:
        for table in tables:
            try:
                fault = db.execute(f"PRAGMA quick_check({table})").fetchone()[0] != "ok"
            except sqlite3.DatabaseError:
                fault = True
            if fault:
                damaged.add(table)
    return damaged


def _take_from_present(db: sqlite3.Connection, damaged: set[str], now_ms: int) -> list[str]:
    """Copies each part whose tables are whole. Gives the name of each other part."""
    lost: list[str] = []

    def _part(name: str, tables: list[str], copy: Callable[[], None]) -> None:
        if damaged.intersection(tables):
            lost.append(name)
        else:
            copy()

    with transaction(db):
        _raise_counters(db, "present" if "sqlite_sequence" not in damaged else None)
        _part("the authors", ["author"], lambda: _copy_missing(db, "author", "1"))
        _part(
            "the things that only the history references", list(THINGS), lambda: _copy_referenced(db, damaged, now_ms)
        )
        for name, tables in HISTORY.items():
            _part(name, tables, partial(_copy_history, db, tables))
        stays = [table for table in LEFT_OUT if table.startswith("guest_stay")]
        _part("the guests' stays", [*stays, "device"], lambda: _copy_stays(db, stays))
        _part("the vacation mode's options", ["configuration_general", "entity"], lambda: _copy_vacation(db))
        _part(
            "the WLED lights' own sync configuration",
            ["light_wled", "light_wled_original_sync"],
            lambda: _copy_wled(db),
        )
        _set_guest_tags(db, now_ms)
    return lost


THINGS = ("scanner", "room", "floor")
HISTORY = {
    "the reports": ["positioning_signal_strength"],
    "the locations": ["positioning_device_location"],
    "the times in the rooms": ["positioning_room_span"],
    "the times when an address was heard": ["identifier_heard_span", "identifier_heard_span_scanner"],
    "the vacuums' tracks": ["vacuum_outing_track_point"],
}


def _raise_counters(db: sqlite3.Connection, other: str | None) -> None:
    """No `id` may mean two things. So each counter is at least the one in the other file. With no other file, it gets
    a number that no row of that file can have."""
    counted = [
        name
        for (name,) in db.execute(
            "SELECT name FROM main.sqlite_master WHERE type = 'table' AND sql LIKE '%AUTOINCREMENT%'"
        )
    ]
    for table in counted:
        row = db.execute("SELECT seq FROM main.sqlite_sequence WHERE name = ?", (table,)).fetchone()
        counter = row[0] if row else 0
        if other is None:
            counter += COUNTER_STEP
        else:
            found = db.execute(f"SELECT seq FROM {other}.sqlite_sequence WHERE name = ?", (table,)).fetchone()
            counter = max(counter, found[0] if found else 0)
        db.execute("DELETE FROM main.sqlite_sequence WHERE name = ?", (table,))
        if counter:
            db.execute("INSERT INTO main.sqlite_sequence (name, seq) VALUES (?, ?)", (table, counter))


def _copy_missing(db: sqlite3.Connection, table: str, condition: str, changes: dict[str, str] | None = None) -> None:
    """Copies the rows whose `id` the new file does not have. `changes` gives the SQL of each column that differs."""
    names = columns_of(db, table).names
    values = ", ".join((changes or {}).get(name, f"present.{table}.{name}") for name in names)
    db.execute(
        f"INSERT INTO main.{table} ({', '.join(names)}) SELECT {values} FROM present.{table}"
        f" WHERE id NOT IN (SELECT id FROM main.{table}) AND ({condition})"
    )


def _copy_referenced(db: sqlite3.Connection, damaged: set[str], now_ms: int) -> None:
    """Copies each scanner, room and floor that the history or a stay references, and retires it."""
    retired = {"retired_ms": f"coalesce(retired_ms, {now_ms})"}
    referenced: dict[str, set[int]] = {thing: set() for thing in THINGS}
    for table in LEFT_OUT:
        for name in columns_of(db, table).names:
            if (thing := name.removesuffix("_id")) in referenced and table not in damaged:
                referenced[thing].update(
                    _ids(db, f"SELECT DISTINCT {name} FROM present.{table} WHERE {name} IS NOT NULL")
                )
    source_is_new = "(feed_type, feed_source_id) NOT IN (SELECT feed_type, feed_source_id FROM main.scanner)"
    device = {"device_id": _if_there("scanner", "device_id", "device")}
    _copy_missing(db, "scanner", f"{_among(referenced['scanner'])} AND {source_is_new}", retired | device)
    referenced["room"].update(_ids(db, "SELECT room_id FROM main.scanner WHERE room_id IS NOT NULL"))
    _copy_missing(db, "room", _among(referenced["room"]), retired)
    referenced["floor"].update(_ids(db, "SELECT floor_id FROM main.room WHERE floor_id IS NOT NULL"))
    _copy_missing(db, "floor", _among(referenced["floor"]), retired)


def _ids(db: sqlite3.Connection, query: str) -> list[int]:
    return [number for (number,) in db.execute(query)]


def _among(ids: set[int]) -> str:
    """The condition that a row has one of these ids."""
    return f"id IN ({', '.join(map(str, sorted(ids)))})"


def _if_there(table: str, column: str, parent: str) -> str:
    """The SQL of a reference that becomes NULL when the new file does not have the parent."""
    return f"(SELECT id FROM main.{parent} WHERE id = present.{table}.{column})"


# A scanner that somebody deleted and added again has another `id` in each file, so its source finds it then.
SCANNER = (
    "coalesce((SELECT id FROM main.scanner WHERE id = scanner_id),"
    " (SELECT here.id FROM main.scanner here JOIN present.scanner there"
    " ON (here.feed_type, here.feed_source_id) = (there.feed_type, there.feed_source_id) WHERE there.id = scanner_id))"
)


def _copy_history(db: sqlite3.Connection, tables: list[str]) -> None:
    for table in tables:
        changes = {"scanner_id": SCANNER} if "scanner_id" in columns_of(db, table).names else {}
        _copy_rows(db, table, changes)


def _copy_rows(db: sqlite3.Connection, table: str, changes: dict[str, str]) -> None:
    """Copies the rows of a table that a snapshot leaves out. A row with a parent that the new file does not have stays
    behind. When both files have a row, the present file's row counts, because its period can end later there."""
    columns = columns_of(db, table)
    key, names = ", ".join(columns.key), ", ".join(columns.names)
    values = ", ".join(changes.get(name, name) for name in columns.names)
    db.execute(f"DELETE FROM main.{table} WHERE ({key}) IN (SELECT {key} FROM present.{table})")
    db.execute(
        f"INSERT INTO main.{table} ({names}) SELECT {values} FROM present.{table}"
        f" WHERE {_has_parents(db, table, changes)}"
    )


def _has_parents(db: sqlite3.Connection, table: str, changes: dict[str, str]) -> str:
    """The condition that the new file has each row that this row references. `changes` can give another reference."""
    keys: dict[int, tuple[str, list[str], list[str]]] = {}
    for number, _position, parent, here, there, *_rules in db.execute(f"PRAGMA main.foreign_key_list({table})"):
        entry = keys.setdefault(number, (parent, [], []))
        entry[1].append(changes.get(here, here))
        entry[2].append(there or "id")
    conditions = []
    for parent, here, there in keys.values():
        empty = " OR ".join(f"{value} IS NULL" for value in here)
        conditions.append(f"({empty} OR ({', '.join(here)}) IN (SELECT {', '.join(there)} FROM main.{parent}))")
    return " AND ".join(conditions)


def _copy_stays(db: sqlite3.Connection, tables: list[str]) -> None:
    """Each stay with its parts. A running stay needs its device, so a missing device comes with it. An ended stay stays
    without it."""
    parents = (("person_id", "person"), ("vacuum_id", "vacuum"), ("expected_room_id", "room"))
    here = {name: _if_there("device", name, parent) for name, parent in parents} | {"merged_into": "NULL"}
    _copy_missing(db, "device", "id IN (SELECT device_id FROM present.guest_stay WHERE end_ms IS NULL)", here)
    # The check of a running stay needs the mark at its device, so the mark comes before the stay.
    db.execute(
        "UPDATE main.device SET guest_tag = 1, person_id = NULL, vacuum_id = NULL, stationary = 0"
        " WHERE guest_tag = 0 AND id IN (SELECT device_id FROM present.guest_stay WHERE end_ms IS NULL)"
    )
    for table in tables:
        _copy_rows(db, table, {"device_id": "(SELECT id FROM main.device WHERE id = device_id)"})


def _set_guest_tags(db: sqlite3.Connection, now_ms: int) -> None:
    """A device whose stay ended since the snapshot is no guest tag."""
    db.execute(
        "UPDATE main.device SET guest_tag = 0, updated_ms = ?, updated_by = ? WHERE guest_tag = 1"
        " AND id NOT IN (SELECT device_id FROM main.guest_stay WHERE end_ms IS NULL)",
        (now_ms, author_id(db, ENGINE)),
    )


def _copy_vacation(db: sqlite3.Connection) -> None:
    """The vacation mode's options are about the present, so a restore never changes a mode that runs."""
    names = ", ".join(columns_of(db, "configuration_general").names)
    db.execute(f"DELETE FROM main.configuration_general WHERE {VACATION_KEY}")
    db.execute(
        f"INSERT INTO main.configuration_general ({names})"
        f" SELECT {names} FROM present.configuration_general WHERE {VACATION_KEY}"
    )
    chosen = "SELECT home_assistant_entity_id FROM present.entity WHERE vacation_evening_light = 1"
    is_new = "home_assistant_entity_id NOT IN (SELECT home_assistant_entity_id FROM main.entity)"
    _copy_missing(db, "entity", f"vacation_evening_light = 1 AND {is_new}")
    db.execute(
        f"UPDATE main.entity SET vacation_evening_light = (home_assistant_entity_id IN ({chosen}))"
        f" WHERE vacation_evening_light <> (home_assistant_entity_id IN ({chosen}))"
    )


def _copy_wled(db: sqlite3.Connection) -> None:
    """The sync configuration that each WLED light had before PadSpan controlled it, with the light's row."""
    _copy_missing(
        db,
        "light_wled",
        "id IN (SELECT light_wled_id FROM present.light_wled_original_sync)"
        " AND mac_address NOT IN (SELECT mac_address FROM main.light_wled)",
    )
    names = columns_of(db, "light_wled_original_sync").names
    db.execute("DELETE FROM main.light_wled_original_sync")
    # A light that somebody added again has another `id`, so its address finds it.
    light = (
        "(SELECT here.id FROM main.light_wled here JOIN present.light_wled there ON here.mac_address = there.mac_address"
        " WHERE there.id = light_wled_id)"
    )
    values = ", ".join(light if name == "light_wled_id" else name for name in names)
    db.execute(
        f"INSERT INTO main.light_wled_original_sync ({', '.join(names)})"
        f" SELECT {values} FROM present.light_wled_original_sync"
    )
