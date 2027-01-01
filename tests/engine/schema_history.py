# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The configuration changes, as part 1 of storage/schema.sql describes them, for the tests of the schema.

`record` creates the TEMP triggers. `act` opens one act, and `write` opens a write that is not an act. For each row that an act
creates, updates or deletes, the triggers create one row of `configuration_change`, with one row of `configuration_change_value` for each
column. After each update in an act or in a write, a trigger sets who last updated the row and when. `undo` undoes acts.
"""
from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager

from schema_db import SCHEMA

# Who last updated a row, and when. The act says both, so no change to the two is in the history.
LAST_UPDATE = ("updated_ms", "updated_by")
OTHER_ROW_IS_THERE = {"SQLITE_CONSTRAINT_UNIQUE", "SQLITE_CONSTRAINT_PRIMARYKEY", "SQLITE_CONSTRAINT_ROWID"}


def lists() -> dict[str, list[str]]:
    """The three lists of tables in the comment of part 1, by the first words of each list."""
    part = SCHEMA.read_text(encoding="utf-8").partition("-- Each table of the database is in one of three lists:")[2].partition("CREATE TABLE")[0]
    found: dict[str, list[str]] = {}
    for line in part.splitlines():
        if start := re.match(r"--   (needs an act|recorded with an act|never recorded)", line):
            tables = found.setdefault(start[1], [])
        elif re.fullmatch(r"--     [a-z0-9_ ]+", line):
            tables += line[2:].split()
    return found


def columns_of(db: sqlite3.Connection, table: str) -> tuple[list[str], list[str]]:
    """The stored columns of a table, and the columns of its key in their order."""
    info = [row for row in db.execute(f"PRAGMA table_xinfo({table})") if row[6] == 0]
    return [row[1] for row in info], [row[1] for row in sorted((r for r in info if r[5]), key=lambda r: r[5])]


def recorded_columns_of(db: sqlite3.Connection, table: str) -> list[str]:
    """The columns whose changes the history records."""
    return [column for column in columns_of(db, table)[0] if column not in LAST_UPDATE]


def foreign_keys_of(db: sqlite3.Connection, table: str) -> list[tuple[str, list[str], list[str], str]]:
    """Each foreign key of a table: the parent, the columns here, the columns there, and what it does on a delete."""
    found: dict[int, tuple[str, list[str], list[str], str]] = {}
    for number, _seq, parent, here, there, _on_update, on_delete, _match in db.execute(f"PRAGMA foreign_key_list({table})"):
        foreign_key = found.setdefault(number, (parent, [], [], on_delete))
        foreign_key[1].append(here)
        foreign_key[2].append(there or columns_of(db, parent)[1][0])
    return list(found.values())


def record(db: sqlite3.Connection) -> None:
    """Create the triggers. A table that needs an act refuses a change without one, and a table in the second list is silent then."""
    db.execute("CREATE TEMP TABLE open_write (author_id INTEGER NOT NULL, now_ms INTEGER NOT NULL, configuration_act_id INTEGER)")
    named = lists()
    for table in [table for tables in named.values() for table in tables]:
        _stamp(db, table)
    for table in [*named["needs an act"], *named["recorded with an act"]]:
        columns, key = recorded_columns_of(db, table), columns_of(db, table)[1]
        for event, change_type in (("INSERT", "create"), ("UPDATE", "update"), ("DELETE", "delete")):
            old, new = event != "INSERT", event != "DELETE"
            side = "OLD" if old else "NEW"
            changed = " OR ".join(f"OLD.{c} IS NOT NEW.{c}" for c in columns) if event == "UPDATE" else "1"
            values = " UNION ALL ".join(
                f"SELECT '{c}', {f'OLD.{c}' if old else 'NULL'}, {f'NEW.{c}' if new else 'NULL'} WHERE "
                + (f"OLD.{c} IS NOT NEW.{c}" if event == "UPDATE" else f"{side}.{c} IS NOT NULL") for c in columns)
            row_key = f"json_array({', '.join(f'{side}.{c}' for c in key)})"
            db.execute(f"CREATE TEMP TRIGGER config_{table}_{change_type} AFTER {event} ON main.{table}"
                       f" WHEN ({changed}) AND EXISTS (SELECT 1 FROM open_write WHERE configuration_act_id IS NOT NULL) BEGIN"
                       " INSERT INTO configuration_change (configuration_act_id, table_name, row_key, change_type)"
                       f" SELECT configuration_act_id, '{table}', {row_key}, '{change_type}' FROM open_write;"
                       " INSERT INTO configuration_change_value (configuration_change_id, column_name, before_value, after_value)"
                       f" SELECT (SELECT max(id) FROM configuration_change), * FROM ({values}); END")
            if table in named["needs an act"]:
                db.execute(f"CREATE TEMP TRIGGER config_{table}_{change_type}_needs_act BEFORE {event} ON main.{table}"
                           " WHEN NOT EXISTS (SELECT 1 FROM open_write WHERE configuration_act_id IS NOT NULL) BEGIN"
                           " SELECT RAISE(ABORT, 'a change to the configuration needs an act'); END")


def _stamp(db: sqlite3.Connection, table: str) -> None:
    """The trigger that sets who last updated a row and when. An update outside an act or a write is an error."""
    columns, key = columns_of(db, table)
    if not set(LAST_UPDATE) <= set(columns):
        return
    where = " AND ".join(f"{c} = NEW.{c}" for c in key)
    db.execute(f"CREATE TEMP TRIGGER last_update_{table} AFTER UPDATE ON main.{table}"
               " WHEN NOT EXISTS (SELECT 1 FROM open_write WHERE author_id = NEW.updated_by AND now_ms = NEW.updated_ms) BEGIN"
               " SELECT RAISE(ABORT, 'an update needs an author') WHERE NOT EXISTS (SELECT 1 FROM open_write);"
               f" UPDATE {table} SET (updated_ms, updated_by) = (SELECT now_ms, author_id FROM open_write) WHERE {where}; END")


@contextmanager
def _transaction(db: sqlite3.Connection):
    """One transaction. A fault undoes all of it."""
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.execute("DELETE FROM open_write")
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise


@contextmanager
def write(db: sqlite3.Connection, *, author: int, now: int):
    """A write that is not an act, such as one of the engine's own."""
    with _transaction(db):
        db.execute("INSERT INTO open_write VALUES (?, ?, NULL)", (author, now))
        yield


@contextmanager
def act(db: sqlite3.Connection, word: str, *, first: int | None = None, undoes: int | None = None, author: int = 1, now: int = 1):
    """One act in one transaction."""
    with _transaction(db):
        number = db.execute("INSERT INTO configuration_act (first_act_id, undoes_act_id, act_type, acted_by, acted_ms)"
                            " VALUES (?, ?, ?, ?, ?)", (first, undoes, word, author, now)).lastrowid
        db.execute("INSERT INTO open_write VALUES (?, ?, ?)", (author, now, number))
        yield number


def undo(db: sqlite3.Connection, acts: list[int], *, author: int = 1, now: int = 1) -> list[tuple[str, str, str]]:
    """Undo these acts in one new act, the newest change first. Give each row that is not as it was before, and why."""
    differs: list[tuple[str, str, str]] = []
    marks = ", ".join("?" * len(acts))
    changes = db.execute(f"SELECT id, table_name, row_key, change_type FROM configuration_change WHERE configuration_act_id IN ({marks}) ORDER BY id DESC", acts).fetchall()
    with act(db, "undo", undoes=min(acts), author=author, now=now):
        db.execute("PRAGMA defer_foreign_keys = ON")
        for change, table, row_key, change_type in changes:
            values = db.execute("SELECT column_name, before_value, after_value FROM configuration_change_value WHERE configuration_change_id = ?", (change,)).fetchall()
            if why := _undo_change(db, table, row_key, change_type, values):
                differs.append((table, row_key, why))
        while any(_mend(db, table, differs) for table in {change[1] for change in changes}):
            pass
    return differs


def undo_to(db: sqlite3.Connection, number: int) -> list[tuple[str, str, str]]:
    """Undo each act after this one."""
    later = [i for (i,) in db.execute("SELECT id FROM configuration_act WHERE id > ?", (number,))]
    return undo(db, later) if later else []


def _undo_change(db: sqlite3.Connection, table: str, row_key: str, change_type: str, values: list[tuple]) -> str | None:
    """Undo one change. Give the reason where the row is not as it was before."""
    columns, key = columns_of(db, table)
    names, before, after = [v[0] for v in values], [v[1] for v in values], [v[2] for v in values]
    where = " AND ".join(f"{c} IS json_extract(?1, '$[{i}]')" for i, c in enumerate(key))
    where += "".join(f" AND {c} IS ?{i + 2}" for i, c in enumerate(names) if change_type != "delete")
    try:
        if change_type == "delete":
            last = [c for c in LAST_UPDATE if c in columns]
            values_of_undo = db.execute("SELECT now_ms, author_id FROM open_write").fetchone() if last else ()
            db.execute(f"INSERT INTO {table} ({', '.join([*names, *last])}) VALUES ({', '.join('?' * len([*names, *last]))})", [*before, *values_of_undo])
            return None
        if change_type == "create":
            if _is_referenced(db, table, where, [row_key, *after]):
                if "retired_ms" not in columns:
                    return "referenced"
                db.execute(f"UPDATE {table} SET retired_ms = 1 WHERE {where}", [row_key, *after])
                return "retired"
            done = db.execute(f"DELETE FROM {table} WHERE {where}", [row_key, *after])
        else:
            put = ", ".join(f"{c} = ?{i + 2 + len(names)}" for i, c in enumerate(names))
            done = db.execute(f"UPDATE {table} SET {put} WHERE {where}", [row_key, *after, *before])
    except sqlite3.IntegrityError as error:
        if error.sqlite_errorname not in OTHER_ROW_IS_THERE:
            raise
        return "place taken"
    return None if done.rowcount else "changed later"


def _is_referenced(db: sqlite3.Connection, table: str, where: str, values: list) -> bool:
    """Whether a row of another table references this row by a foreign key that refuses its delete."""
    for (child,) in db.execute("SELECT name FROM main.sqlite_master WHERE type = 'table'").fetchall():
        for parent, here, there, on_delete in foreign_keys_of(db, child):
            if parent != table or on_delete != "RESTRICT":
                continue
            joined = " AND ".join(f"child.{h} = parent.{t}" for h, t in zip(here, there, strict=True))
            if db.execute(f"SELECT 1 FROM (SELECT * FROM {table} WHERE {where}) AS parent JOIN {child} AS child ON {joined} LIMIT 1", values).fetchone():
                return True
    return False


def _mend(db: sqlite3.Connection, table: str, differs: list[tuple[str, str, str]]) -> bool:
    """Apply each foreign key's own delete rule where no undo creates the parent again. One that refuses a delete fails at the commit."""
    mended = False
    key = columns_of(db, table)[1]
    for parent, here, there, on_delete in foreign_keys_of(db, table):
        joined = " AND ".join(f"parent.{t} = {table}.{h}" for h, t in zip(here, there, strict=True))
        lost = " AND ".join(f"{h} IS NOT NULL" for h in here) + f" AND NOT EXISTS (SELECT 1 FROM {parent} AS parent WHERE {joined})"
        rows = [k for (k,) in db.execute(f"SELECT json_array({', '.join(key)}) FROM {table} WHERE {lost}")]
        if rows and on_delete == "CASCADE":
            db.execute(f"DELETE FROM {table} WHERE {lost}")
        elif rows and on_delete == "SET NULL":
            db.execute(f"UPDATE {table} SET {', '.join(f'{h} = NULL' for h in here)} WHERE {lost}")
        else:
            continue
        differs += [(table, k, "parent deleted") for k in rows]
        mended = True
    return mended
