# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The one function that opens a connection to a SQLite file, and the transaction (docs/05_SQLITE_RULES.md, 5.3 and 5.4).

SQLite ignores an unknown pragma with no error. So `connect` sets each pragma and reads it again.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any

LOWEST_SQLITE_VERSION = (3, 45, 3)
BUSY_TIMEOUT_MS = 5000
WAL = "wal"

# Each pragma of every connection, with the value to set and the value that SQLite then gives.
PRAGMAS: dict[str, tuple[str, int]] = {
    "foreign_keys": ("ON", 1),
    "synchronous": ("FULL", 2),
    "busy_timeout": (str(BUSY_TIMEOUT_MS), BUSY_TIMEOUT_MS),
    "trusted_schema": ("OFF", 0),
    "mmap_size": ("0", 0),
    "secure_delete": ("FAST", 2),
}


class DatabaseRefused(Exception):
    """The engine cannot use the database file, or the SQLite library. The sentence says why."""


def check_library(version: tuple[int, ...] = sqlite3.sqlite_version_info) -> None:
    """Refuses a SQLite library that is older than the lowest version for the schema."""
    if version < LOWEST_SQLITE_VERSION:
        raise DatabaseRefused(
            f"the SQLite library has version {'.'.join(map(str, version))}, and PadSpan needs "
            f"{'.'.join(map(str, LOWEST_SQLITE_VERSION))} or later"
        )


def pragma(db: sqlite3.Connection, name: str) -> Any:
    """The present value of one pragma."""
    row = db.execute(f"PRAGMA {name}").fetchone()
    return row[0] if row else None


def set_pragma(db: sqlite3.Connection, name: str, value: str, expected: int) -> None:
    """Sets one pragma and reads it again."""
    db.execute(f"PRAGMA {name} = {value}").fetchall()
    found = pragma(db, name)
    if found != expected:
        raise DatabaseRefused(f"SQLite did not take the pragma {name} = {value}. Its value is {found}")


def connect(
    path: Path, *, create: bool = False, read_only: bool = False, other_thread_closes: bool = False
) -> sqlite3.Connection:
    """A connection with each pragma of 5.3.2. A file that does not exist is an error, unless `create` is true.

    With `read_only`, each statement that writes is an error. With `other_thread_closes`, Python does not check which
    thread uses the connection, so the caller makes sure that only one thread uses it at a time.
    """
    check_library()
    db = sqlite3.connect(
        f"{path.resolve().as_uri()}?mode={'rwc' if create else 'rw'}",
        uri=True,
        autocommit=True,
        timeout=BUSY_TIMEOUT_MS / 1000,
        check_same_thread=not other_thread_closes,
    )
    try:
        for name, (value, expected) in PRAGMAS.items():
            set_pragma(db, name, value, expected)
        if read_only:
            set_pragma(db, "query_only", "ON", 1)
    except BaseException:
        db.close()
        raise
    return db


def use_write_ahead_log(db: sqlite3.Connection) -> bool:
    """Turns the write-ahead log on. False when the disk does not support it, such as a network share. The file then
    keeps the rollback journal, and `synchronous` is FULL with both."""
    # After an error, the last line reads which mode the file has now.
    with suppress(sqlite3.OperationalError):
        db.execute(f"PRAGMA journal_mode = {WAL}").fetchall()
    return bool(pragma(db, "journal_mode") == WAL)


@contextmanager
def transaction(db: sqlite3.Connection) -> Iterator[None]:
    """One transaction that writes. After an error, the database is as it was before."""
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.execute("COMMIT")
    except BaseException:
        # SQLite can have rolled back by itself, such as after a full disk.
        with suppress(sqlite3.Error):
            db.execute("ROLLBACK")
        raise
