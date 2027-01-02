# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the last correction of each floorplan becomes an act that a person can undo (docs/07_UPGRADE.md, 7.5.2).

The pre-engine version kept a copy of each record that a correction changed, in the form of its own stores. So the upgrade
puts these copies into the stores again, converts the house a second time into a file of its own, and compares the two
databases. Each difference becomes a change in that act.
"""

from __future__ import annotations

import copy
import hashlib
import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from typing import Any, Callable, Iterator, Mapping

from .storage import database_file
from .storage.configuration_changes import author_id, columns_of
from .storage.connection import connect, transaction
from .upgrade_files import PREFIX, StoreFiles
from .upgrade_readers import as_dict, as_list, dict_of, time_ms
from .upgrade_run import UPGRADE, Run

MODEL = "padspan_ha.model"
STORES = {"maps": "maps", "fabric": "fabric", "zones": "subzones", "house3d": "house3d", "cal": "calibration"}
# The tables with the things that a correction moves. A part of a line or of an outline has no id that stays, so its
# parent and its position name it.
TABLES: dict[str, tuple[str, ...]] = {
    "floor": ("id",),
    "floorplan": ("id",),
    "floorplan_known_length": ("floorplan_id", "known_length_number"),
    "room": ("id",),
    "room_corner": ("room_id", "outline_position"),
    "floor_component": ("id",),
    "floor_component_point": ("floor_component_id", "line_position"),
    "house_object": ("id",),
    "house_object_strip_point": ("house_object_id", "line_position"),
    "subzone": ("id",),
    "subzone_corner": ("subzone_id", "outline_position"),
    "calibration_point": ("id",),
}
Row = dict[str, Any]
# The value of a record that did not exist.
GONE = object()


def create(run: Run, house_parts: tuple[Callable[[Run], None], ...]) -> None:
    """One act for each correction. `house_parts` converts everything that a correction can move."""
    corrections = as_dict(run.stores.data("model"), "scan_corrections")
    for key in sorted(corrections, key=lambda key: str(dict_of(corrections[key]).get("at"))):
        correction = dict_of(corrections[key])
        before = _stores_before(run.stores, key, correction)
        if before is None or not _add_act(run, before, correction, house_parts):
            run.notes.add(MODEL, "floorplan", "correction_cannot_be_undone", key)


# -- the stores before the correction -------------------------------------------------------------------------------------


def _stores_before(stores: StoreFiles, key: str, correction: Mapping[str, Any]) -> StoreFiles | None:
    """The stores again, with each record as it was. A record that changed since then stays. None: somebody moved the
    floorplan since then, and the old version could not undo such a correction either."""
    data = {name: copy.deepcopy(stores.data(name)) for name in (*STORES.values(), "model")}
    placements = as_dict(data["model"], "map_transforms")
    for name, stored in as_dict(correction, "placements").items():
        placement = dict_of(stored)
        floorplan = key if name == "plan" else name.partition(":")[2] or str(correction.get("scan_id"))
        if _fingerprint(placements.get(floorplan, GONE)) != placement.get("after"):
            if name == "plan":
                return None
        elif isinstance(placement.get("before"), dict):
            placements[floorplan] = placement["before"]
        else:
            del placements[floorplan]
    if "plan" not in as_dict(correction, "placements"):
        return None
    for item in map(dict_of, as_list(correction, "items")):
        store, path = STORES.get(str(item.get("store"))), as_list(item, "path")
        holder, step = _find(data[store], path) if store else (None, None)
        if holder is None or _fingerprint(holder[step]) != item.get("after"):
            continue
        old = as_list(item, "before")
        if old:
            holder[step] = old[0]
        else:
            del holder[step]
    files = dict(stores.files)
    for name, content in data.items():
        if PREFIX + name in files:
            files[PREFIX + name] = replace(files[PREFIX + name], data=content)
    return StoreFiles(files)


def _find(data: Any, path: list[Any]) -> tuple[Any, Any]:
    """The object or the list that holds a record, and the record's key in it. A step such as `{"id": "a"}` is the entry with
    that id in a list. None twice: the record does not exist."""
    holder, step = None, None
    for part in path:
        if holder is not None:
            data = holder[step]
        if isinstance(part, dict):
            entries = data if isinstance(data, list) else []
            step = next((at for at, entry in enumerate(entries) if dict_of(entry).get("id") == part.get("id")), None)
        else:
            step = part if isinstance(data, dict) and part in data else None
        if step is None:
            return None, None
        holder = data
    return holder, step


def _fingerprint(record: Any) -> str:
    """The text by which the old version knew whether a record changed since the correction."""
    if record is GONE:
        return hashlib.sha256(b"null").hexdigest()[:20] + "-"
    if isinstance(record, dict):
        record = {name: value for name, value in record.items() if name != "size_note_hidden"}
    return hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()[:20]


# -- the act --------------------------------------------------------------------------------------------------------------


def _add_act(
    run: Run, stores: StoreFiles, correction: Mapping[str, Any], house_parts: tuple[Callable[[Run], None], ...]
) -> bool:
    """False: the second conversion gave other things, so nothing says which row was which."""
    part = database_file.new_part(run.data_dir / "correction")
    try:
        database_file.create_tables(part)
        with closing(connect(part)) as db, transaction(db):
            before = Run(db, run.config_dir, stores, author_id(db, UPGRADE), run.now_ms, run.facts, run.data_dir)
            for fill in house_parts:
                fill(before)
            changes = list(_changes(before.db, run.db))
    except (_OtherThings, sqlite3.IntegrityError):
        return False
    finally:
        database_file.new_part(run.data_dir / "correction")
    if changes:
        act = run.db.execute(
            "INSERT INTO configuration_act (act_type, acted_by, acted_ms) VALUES ('floorplan_correction', ?, ?)",
            (run.author_id, time_ms(correction.get("at")) or run.now_ms),
        )
        for table, old, new in changes:
            _add_change(run.db, act.lastrowid or 0, table, old, new)
    return True


class _OtherThings(Exception):
    """The two databases do not have the same things."""


def _changes(before: sqlite3.Connection, after: sqlite3.Connection) -> Iterator[tuple[str, Row, Row]]:
    """The table, the old row and the new row of each difference. An empty row: there was none, or there is none."""
    for table, names in TABLES.items():
        old_rows, new_rows = _rows(before, table, names), _rows(after, table, names)
        if names == ("id",) and old_rows.keys() != new_rows.keys():
            raise _OtherThings
        for key in {**old_rows, **new_rows}:
            old, new = old_rows.get(key, {}), new_rows.get(key, {})
            if old and new and "id" in old:
                old["id"] = new["id"]
            if old != new:
                yield table, old, new


def _rows(db: sqlite3.Connection, table: str, names: tuple[str, ...]) -> dict[tuple[Any, ...], Row]:
    """The rows of a table by their names. A vacuum's calibration points stay out, because no correction moved them."""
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
