# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The database as a file: its creation, its identity, its checks and its copy (docs/05_SQLITE_RULES.md, 5.5 and 5.6).

A new file and a copy have the ending `.part` until they are complete and on the disk. So a file without that ending
is always whole.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
from pathlib import Path

from .connection import DatabaseRefused, connect, pragma, transaction

DATABASE_NAME = "padspan.db"
PART = ".part"
SCRIPT = Path(__file__).with_name("schema.sql")
# The schema version that `schema.sql` creates.
SCHEMA_VERSION = 59
# The four bytes `PdSp` in the file's head. They say that the file is a database of PadSpan.
APPLICATION_ID = 0x50645370
# A migration needs room for a copy of the whole file, and for the log of one step, which can hold each page once.
FILE_SIZES_FOR_A_MIGRATION = 2


class DatabaseDamaged(DatabaseRefused):
    """The file is no whole database of PadSpan, so a snapshot can replace it."""


def create_database(path: Path) -> None:
    """Creates an empty database with the script's tables. An existing file is an error."""
    if path.exists():
        raise DatabaseRefused(f"the file {path} exists, so PadSpan creates no new database there")
    part = new_part(path)
    create_tables(part)
    finish_part(part, path)


def create_tables(path: Path) -> None:
    """Creates a file with the script's tables and no row. The caller owns the file until it has its final name."""
    path.parent.mkdir(parents=True, exist_ok=True)
    db = connect(path, create=True)
    try:
        with transaction(db):
            db.executescript(SCRIPT.read_text(encoding="utf-8"))
            set_identity(db, SCHEMA_VERSION)
    finally:
        db.close()


def set_identity(db: sqlite3.Connection, version: int) -> None:
    """Writes into the file's head that it is a database of PadSpan, with its schema version."""
    db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
    db.execute(f"PRAGMA user_version = {version}")


def schema_version(db: sqlite3.Connection, newest: int = SCHEMA_VERSION) -> int:
    """The schema version that a file has. A file of another program and a file of a newer PadSpan are refused."""
    if pragma(db, "application_id") != APPLICATION_ID:
        raise DatabaseDamaged("the file is not a database of PadSpan HA")
    version = int(pragma(db, "user_version"))
    if version > newest:
        raise DatabaseRefused(
            f"a newer PadSpan HA wrote the database: its schema has version {version}, and this one knows {newest}"
        )
    return version


def quick_check(db: sqlite3.Connection) -> None:
    """Refuses a file whose pages are damaged."""
    _refuse_faults(db, "quick_check")


def full_check(db: sqlite3.Connection) -> None:
    """Refuses a file with a damaged page, an index that differs from its table, or a reference to a missing row."""
    _refuse_faults(db, "integrity_check")
    lost = db.execute("PRAGMA foreign_key_check").fetchall()
    if lost:
        raise DatabaseRefused(
            f"{len(lost)} rows reference a row that does not exist, the first one in the table {lost[0][0]}"
        )


def _refuse_faults(db: sqlite3.Connection, check: str) -> None:
    faults = [text for (text,) in db.execute(f"PRAGMA {check}")]
    if faults != ["ok"]:
        raise DatabaseDamaged(f"SQLite's {check} found a fault: {faults[0]}")


def need_free_space(db: sqlite3.Connection, path: Path) -> None:
    """Refuses a migration when the disk has no room for it."""
    needed = FILE_SIZES_FOR_A_MIGRATION * pragma(db, "page_count") * pragma(db, "page_size")
    free = shutil.disk_usage(path.parent).free
    if free < needed:
        raise DatabaseRefused(
            f"the disk has {free // 1_000_000}MB free, and the database's migration needs {needed // 1_000_000 + 1}MB"
        )


def copy_database(db: sqlite3.Connection, target: Path) -> None:
    """Writes a whole, checked copy of an open database. It replaces an older file with the same name."""
    part = new_part(target)
    copy = connect(part, create=True)
    try:
        db.backup(copy)
        quick_check(copy)
    finally:
        copy.close()
    finish_part(part, target)


def checkpoint(db: sqlite3.Connection) -> bool:
    """Moves the whole log into the database file and empties the log. False when a reader blocked it."""
    blocked, _pages_in_log, _pages_moved = db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    return not blocked


def new_part(target: Path) -> Path:
    """The name for an unfinished file. Each leftover file of an earlier try is deleted."""
    part = target.with_name(target.name + PART)
    for ending in ("", "-journal", "-wal", "-shm"):
        part.with_name(part.name + ending).unlink(missing_ok=True)
    return part


def finish_part(part: Path, target: Path) -> None:
    """Gives the finished file its name. The caller closed each connection to it."""
    with open(part, "r+b") as file:
        os.fsync(file.fileno())
    os.replace(part, target)
    if os.name != "nt":  # Windows cannot open a folder to sync it
        folder = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)
