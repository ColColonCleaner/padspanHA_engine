# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How something that the pre-engine version could undo becomes an act (docs/07_UPGRADE.md, 7.5.2).

The pre-engine version kept a copy of each record that it changed, in the form of its own stores. So another part puts these
copies into the stores again. This module converts the house a second time into a file of its own, and compares the two
databases. Each difference becomes a change in that act.

A thing that the act created stays in the second house, because without it each later row of its table would get another id.
The act then has a change that creates it, with all its rows.
"""

from __future__ import annotations

import copy
import json
import sqlite3
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import closing
from dataclasses import dataclass, field, replace
from typing import Any

from .storage import database_file
from .storage.configuration_changes import author_id, columns_of
from .storage.connection import connect, transaction
from .upgrade_files import PREFIX, StoreFiles
from .upgrade_run import UPGRADE, Run

# The tables with the things that such an act changes, each parent before its parts. A part of a line or of an outline has no
# id that stays, so its parent and its position name it. The first column of a part names its parent.
TABLES: dict[str, tuple[str, ...]] = {
    "floor": ("id",),
    "floorplan": ("id",),
    "floorplan_known_length": ("floorplan_id", "known_length_number"),
    "room": ("id",),
    "room_corner": ("room_id", "outline_position"),
    "floor_component": ("id",),
    "floor_component_point": ("floor_component_id", "line_position"),
    "floor_component_door": ("floor_component_id",),
    "house_object": ("id",),
    "house_object_color": ("house_object_id", "color_position"),
    "house_object_stairs": ("house_object_id",),
    "house_object_strip_point": ("house_object_id", "line_position"),
    "subzone": ("id",),
    "subzone_corner": ("subzone_id", "outline_position"),
    "calibration_point": ("id",),
}
Row = dict[str, Any]
# The `id` of each row that an act created, by its table.
Created = dict[str, set[int]]


@dataclass(slots=True)
class PastAct:
    """One act before it has a row. `note` names it in the list for a person when it cannot become one: the store, the
    record's type, the note's type and the key."""

    act_type: str
    acted_ms: int
    note: tuple[str, str, str, str]
    # The stores before the act. None: the old version could not undo it either.
    stores: StoreFiles | None
    created: Created = field(default_factory=dict)
    # The session of an AI that the act belongs to.
    ai_session_id: int | None = None


def copy_of(stores: StoreFiles, names: Iterable[str]) -> dict[str, Any]:
    """What these stores hold, as a copy that a part can change."""
    return {name: copy.deepcopy(stores.data(name)) for name in names}


def with_data(stores: StoreFiles, data: Mapping[str, Any]) -> StoreFiles:
    """The same store files with other content."""
    files = dict(stores.files)
    for name, content in data.items():
        if PREFIX + name in files:
            files[PREFIX + name] = replace(files[PREFIX + name], data=content)
    return StoreFiles(files)


def create(run: Run, house_parts: tuple[Callable[[Run], None], ...], acts: Iterable[PastAct]) -> None:
    """Creates the acts in the order of their times. `house_parts` converts everything that an act can change."""
    for past in sorted(acts, key=lambda past: past.acted_ms):
        if past.stores is None or not _add_act(run, past, past.stores, house_parts):
            store, record_type, note_type, key = past.note
            run.notes.add(store, record_type, note_type, key)


def _add_act(run: Run, past: PastAct, stores: StoreFiles, house_parts: tuple[Callable[[Run], None], ...]) -> bool:
    """False: nothing is left to undo, or the second conversion gave other things and nothing says which row was which."""
    part = database_file.new_part(run.data_dir / "before_act")
    try:
        database_file.create_tables(part)
        with closing(connect(part)) as db, transaction(db):
            before = Run(db, run.config_dir, stores, author_id(db, UPGRADE), run.now_ms, run.facts, run.data_dir)
            for fill in house_parts:
                fill(before)
            changes = list(_changes(before.db, run.db, past.created))
    except (_OtherThings, sqlite3.IntegrityError):
        return False
    finally:
        database_file.new_part(run.data_dir / "before_act")
    if not changes:
        return False
    act = run.db.execute(
        "INSERT INTO configuration_act (act_type, acted_by, acted_ms) VALUES (?, ?, ?)",
        (past.act_type, run.author_id, past.acted_ms),
    )
    for table, old, new in changes:
        _add_change(run.db, act.lastrowid or 0, table, old, new)
    run.db.execute("UPDATE floorplan_ai_session SET first_act_id = ? WHERE id = ?", (act.lastrowid, past.ai_session_id))
    return True


class _OtherThings(Exception):
    """The two databases do not have the same things."""


def _changes(before: sqlite3.Connection, after: sqlite3.Connection, created: Created) -> Iterator[tuple[str, Row, Row]]:
    """The table, the old row and the new row of each difference. An empty row: there was none, or there is none."""
    for table, names in TABLES.items():
        old_rows, new_rows = _rows(before, table, names), _rows(after, table, names)
        if names == ("id",) and old_rows.keys() != new_rows.keys():
            raise _OtherThings
        new_things = created.get(table if names == ("id",) else names[0].removesuffix("_id"), set())
        for key in {**old_rows, **new_rows}:
            old, new = old_rows.get(key, {}), new_rows.get(key, {})
            if key[0] in new_things:
                old = {}
            if old and new and "id" in old:
                old["id"] = new["id"]
            if old != new:
                yield table, old, new


def _rows(db: sqlite3.Connection, table: str, names: tuple[str, ...]) -> dict[tuple[Any, ...], Row]:
    """The rows of a table by their names. A vacuum's calibration points stay out, because no act moved them."""
    columns = columns_of(db, table).recorded
    where = " WHERE creation_method <> 'vacuum'" if table == "calibration_point" else ""
    rows = db.execute(f"SELECT {', '.join(columns)} FROM {table}{where} ORDER BY {', '.join(names)}")
    found = (dict(zip(columns, row, strict=True)) for row in rows)
    return {tuple(row[name] for name in names): row for row in found}


def _add_change(db: sqlite3.Connection, act_id: int, table: str, old: Row, new: Row) -> None:
    """The rows of one change, as the triggers of `configuration_changes.py` write them."""
    if not new and "id" in old:
        # The old row gets an id that no row has, so that an undo can create it again.
        db.execute("UPDATE sqlite_sequence SET seq = seq + 1 WHERE name = ?", (table,))
        old["id"] = db.execute("SELECT seq FROM sqlite_sequence WHERE name = ?", (table,)).fetchone()[0]
    change_type = "update" if old and new else "delete" if old else "create"
    row_key = json.dumps([(new or old)[name] for name in columns_of(db, table).key], separators=(",", ":"))
    change = db.execute(
        "INSERT INTO configuration_change (configuration_act_id, table_name, row_key, change_type) VALUES (?, ?, ?, ?)",
        (act_id, table, row_key, change_type),
    )
    db.executemany(
        "INSERT INTO configuration_change_value (configuration_change_id, column_name, before_value, after_value)"
        " VALUES (?, ?, ?, ?)",
        [
            (change.lastrowid, name, old.get(name), new.get(name))
            for name in new or old
            if old.get(name) != new.get(name)
        ],
    )
