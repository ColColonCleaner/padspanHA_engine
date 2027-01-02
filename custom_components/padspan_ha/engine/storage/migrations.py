# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The migration of a database file to this engine's schema version (docs/05_SQLITE_RULES.md, 5.6).

A step is a function that changes an open database from one schema version to the next. Each step is one transaction
with its new version inside, so a stop in the middle leaves the file at a whole version. The foreign keys are off
during a step, because a drop of a table would otherwise delete each row that references it. So a step that deletes a
row also deletes the rows that reference it. The checks run before the commit, so a step that damages something
leaves the file as it was.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable, Mapping
from pathlib import Path

from . import database_file
from .connection import DatabaseRefused, pragma, set_pragma, transaction

Step = Callable[[sqlite3.Connection], None]

# Each step by the version from which it starts. Version 59 is the first version that a home can have.
STEPS: dict[int, Step] = {}
COPY_NAME = "{name}.version-{version}"


def migrate(
    db: sqlite3.Connection,
    path: Path,
    *,
    steps: Mapping[int, Step] = STEPS,
    newest: int = database_file.SCHEMA_VERSION,
    keep_copy: bool = True,
) -> bool:
    """Brings an open database to the newest version. True when a step ran.

    Before the first step it writes a checked copy beside the file, such as `padspan.db.version-59`. The next start
    that needs no step deletes the copy. A file that is a copy itself needs none, so `keep_copy` is false there.
    """
    version = database_file.schema_version(db, newest)
    if version == newest:
        for old in path.parent.glob(COPY_NAME.format(name=path.name, version="*")):
            old.unlink()
        return False
    missing = [number for number in range(version, newest) if number not in steps]
    if missing:
        raise DatabaseRefused(
            f"the database has schema version {version}, and PadSpan HA has no step from version {missing[0]}"
        )
    database_file.need_free_space(db, path)
    if keep_copy:
        database_file.copy_database(db, path.with_name(COPY_NAME.format(name=path.name, version=version)))
    set_pragma(db, "foreign_keys", "OFF", 0)
    try:
        for number in range(version, newest):
            with transaction(db):
                steps[number](db)
                db.execute(f"PRAGMA user_version = {number + 1}")
                database_file.full_check(db)
    finally:
        set_pragma(db, "foreign_keys", "ON", 1)
    database_file.checkpoint(db)
    return True


def recreate_table(db: sqlite3.Connection, table: str, new_table: str, columns: Mapping[str, str]) -> None:
    """Gives a table a form that ALTER TABLE cannot give, inside a step: a new table with the old rows.

    `new_table` is the whole CREATE TABLE statement with the table's own name. `columns` gives the SQL expression
    that computes each new column from the old row. The table's indexes come back as they were, and so do all triggers
    and views. A step that changes an index, a trigger or a view does that afterwards.
    """
    if pragma(db, "foreign_keys") != 0 or not db.in_transaction:
        raise RuntimeError("a table is created again only inside a step, with the foreign keys off")
    temporary = f"{table}_new"
    statement, found = re.subn(
        rf"^\s*CREATE TABLE {re.escape(table)}\b", f"CREATE TABLE {temporary}", new_table, count=1
    )
    if not found:
        raise ValueError(f"the statement does not create the table {table}")
    # A rename fails while a trigger or a view names the table, so each one is dropped first. An index goes with its table.
    others = db.execute(
        "SELECT type, name, sql FROM sqlite_master WHERE type IN ('trigger', 'view') ORDER BY rowid"
    ).fetchall()
    indexes = db.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'index' AND tbl_name = ? AND sql IS NOT NULL ORDER BY rowid",
        (table,),
    ).fetchall()
    has_counter = db.execute("SELECT 1 FROM sqlite_master WHERE name = 'sqlite_sequence'").fetchone()
    counter = db.execute("SELECT seq FROM sqlite_sequence WHERE name = ?", (table,)).fetchone() if has_counter else None
    for kind, name, _sql in others:
        db.execute(f"DROP {kind} {name}")
    db.execute(statement)
    db.execute(f"INSERT INTO {temporary} ({', '.join(columns)}) SELECT {', '.join(columns.values())} FROM {table}")
    db.execute(f"DROP TABLE {table}")
    db.execute(f"ALTER TABLE {temporary} RENAME TO {table}")
    if counter:
        # The new table has a counter only after its first row, and that counter can be lower than the old one.
        db.execute("DELETE FROM sqlite_sequence WHERE name = ?", (table,))
        db.execute("INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)", (table, counter[0]))
    for (sql,) in indexes:
        db.execute(sql)
    for _kind, _name, sql in others:
        db.execute(sql)
