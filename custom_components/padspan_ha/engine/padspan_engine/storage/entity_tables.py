# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The larger stores: each collection of a store is a table with one row for each entity.

A legacy store keeps its entities in a list or in an object by key: the
calibration points, the devices, the rooms of a floor. The engine reads and
changes one entity at a time, so each such collection gets a table:

    key    the entity's id: the object's key, the item's id field, or the item's place in the list
    ord    the entity's place, so a list comes back in its order
    doc    the whole entity as JSON, which is the one source of its data
    ...    one column for each field that the engine queries, copied from the document

The rest of a store, each key that is no collection, is one JSON value in the
table `json_rows` under the store's name. That row also records which
collections the store held and how each was keyed, so the store comes back
exactly: a missing key stays missing, and an empty list stays an empty list.

A value that does not fit its collection stays in the rest. So the import
loses nothing when a file holds a form that this module does not expect.
"""
from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass
from typing import Any

ROOT = ""
LIST = "list"
OBJECT = "object"


@dataclass(frozen=True, slots=True)
class Collection:
    """One collection of a store. `field` is its key in the store's data, or ROOT when the data itself is the collection."""

    field: str
    table: str
    id_field: str | None = None
    indexes: tuple[str, ...] = ()


SPECS: dict[str, tuple[Collection, ...]] = {
    "padspan_ha.adaptive": (
        Collection("room_fingerprints", "adaptive_room_fingerprints"),
        Collection("transition_counts", "adaptive_transition_counts"),
        Collection("floor_pairs", "adaptive_floor_pairs"),
        Collection("floor_transitions", "adaptive_floor_transitions"),
    ),
    "padspan_ha.calibration": (
        Collection("points", "calibration_points", "id", ("floor_id", "room", "map_id", "device_id", "collected_at")),
    ),
    "padspan_ha.devices": (
        Collection("devices", "devices", None, ("label", "device_type")),
    ),
    "padspan_ha.fabric": (
        Collection("scanner_positions_m", "fabric_scanner_positions", None, ("floor_id",)),
        Collection("beacon_positions_m", "fabric_beacon_positions", None, ("floor_id", "room", "kind")),
        Collection("light_positions_m", "fabric_light_positions", None, ("floor_id",)),
        Collection("rf_barriers_m", "fabric_rf_barriers", "id", ("floor_id",)),
        Collection("floors", "fabric_floors"),
        Collection("history", "fabric_history", None, ("ts", "op", "floor_id", "room")),
    ),
    "padspan_ha.forensics": (
        Collection("addrs", "forensics_addrs"),
    ),
    "padspan_ha.guests": (
        Collection("sessions", "guest_sessions", None, ("pid", "start", "ended")),
        Collection("tags", "guest_tags", None, ("pid", "kind")),
    ),
    "padspan_ha.house3d": (
        Collection("pieces", "house3d_pieces", None, ("floor_id", "library_id")),
        Collection("openings", "house3d_openings", None, ("floor_id", "kind")),
        Collection("lights", "house3d_lights", None, ("kind",)),
        Collection("devices", "house3d_devices"),
        Collection("figures", "house3d_figures"),
        Collection("library", "house3d_library"),
    ),
    "padspan_ha.lost_and_found": (
        Collection(ROOT, "lost_and_found"),
    ),
    "padspan_ha.maps": (
        Collection("maps", "maps", "id", ("floor_id", "name")),
    ),
    "padspan_ha.model": (
        Collection("floors", "model_floors", "id", ("level",)),
        Collection("room_meta", "model_room_meta", None, ("floor_id",)),
        Collection("map_transforms", "model_map_transforms", None, ("floor_id",)),
        Collection("room_adjacency", "model_room_adjacency"),
        Collection("room_geometry_m", "model_room_geometry"),
        Collection("scanners", "model_scanners"),
    ),
    "padspan_ha.movement_history": (
        Collection(ROOT, "movement_history", None, ("ts", "device", "padspan_id", "to")),
    ),
    "padspan_ha.object_history": (
        Collection(ROOT, "object_history", None, ("kind", "identified", "_last_seen_ts", "name")),
    ),
    "padspan_ha.objects": (
        Collection(ROOT, "objects", None, ("label",)),
    ),
    "padspan_ha.subzones": (
        Collection("zones", "subzones", None, ("floor_id", "room", "piece_id")),
    ),
}


def ddl() -> str:
    """The statements that make each collection's table and the index of each of its columns."""
    statements: list[str] = []
    for collections in SPECS.values():
        for spec in collections:
            columns = "".join(f', "{name}"' for name in spec.indexes)
            statements.append(f'CREATE TABLE IF NOT EXISTS "{spec.table}" (key TEXT PRIMARY KEY, ord INTEGER NOT NULL, doc TEXT NOT NULL{columns}) '
                              "WITHOUT ROWID;")
            statements.append(f'CREATE INDEX IF NOT EXISTS "{spec.table}_ord" ON "{spec.table}" (ord);')
            statements += [f'CREATE INDEX IF NOT EXISTS "{spec.table}_{name}" ON "{spec.table}" ("{name}");' for name in spec.indexes]
    return "\n".join(statements)


def _dump(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def _scalar(value: Any) -> Any:
    """A value for an index column: a number or a text as it is, a truth value as 0 or 1, and nothing else."""
    if isinstance(value, bool):
        return int(value)
    return value if isinstance(value, (int, float, str)) else None


def _keyed_by_id(items: list, id_field: str | None) -> bool:
    """True when each item of a list is an object with its own text id, so the id can be the row's key."""
    if id_field is None or not items:
        return False
    ids = [item.get(id_field) if isinstance(item, dict) else None for item in items]
    return all(isinstance(i, str) and i for i in ids) and len(set(ids)) == len(ids)


class CollectionMapper:
    """The final form of one larger store."""

    def __init__(self, name: str, collections: tuple[Collection, ...]) -> None:
        self.name = name
        self.collections = collections

    def _rows(self, conn: sqlite3.Connection, spec: Collection, value: Any) -> dict | None:
        """Writes one collection's rows, and gives its record for the rest row. None when the value is no collection."""
        if isinstance(value, dict):
            record = {"kind": OBJECT}
            entries = list(value.items())
        elif isinstance(value, list):
            by_id = _keyed_by_id(value, spec.id_field)
            record = {"kind": LIST, "by_id": by_id}
            entries = [(item[spec.id_field] if by_id else f"{place:09d}", item) for place, item in enumerate(value)]
        else:
            return None
        if any(not isinstance(key, str) for key, _ in entries):
            return None
        columns = "".join(f', "{name}"' for name in spec.indexes)
        marks = ", ?" * len(spec.indexes)
        for place, (key, item) in enumerate(entries):
            fields = [(_scalar(item.get(name)) if isinstance(item, dict) else None) for name in spec.indexes]
            conn.execute(f'INSERT INTO "{spec.table}" (key, ord, doc{columns}) VALUES (?, ?, ?{marks})', (key, place, _dump(item), *fields))
        return record

    def write(self, conn: sqlite3.Connection, data: Any) -> None:
        for spec in self.collections:
            conn.execute(f'DELETE FROM "{spec.table}"')
        held: dict[str, dict] = {}
        root = next((spec for spec in self.collections if spec.field == ROOT), None)
        if root is not None:
            record = self._rows(conn, root, data)
            rest: Any = None
            if record is None:
                rest = data
            else:
                held[ROOT] = record
        elif isinstance(data, dict):
            rest = {}
            by_field = {spec.field: spec for spec in self.collections}
            for key, value in data.items():
                record = self._rows(conn, by_field[key], value) if key in by_field else None
                if record is None:
                    rest[key] = value
                else:
                    held[key] = record
        else:
            rest = data
        order = list(data) if isinstance(data, dict) and root is None else []
        conn.execute("INSERT OR REPLACE INTO json_rows (name, data, updated_at) VALUES (?, ?, ?)",
                     (self.name, _dump({"rest": rest, "collections": held, "order": order}), time.time()))

    def remove(self, conn: sqlite3.Connection) -> None:
        """Takes the store out of the database, so it reads as a store that was never written."""
        for spec in self.collections:
            conn.execute(f'DELETE FROM "{spec.table}"')
        conn.execute("DELETE FROM json_rows WHERE name = ?", (self.name,))

    def written(self, conn: sqlite3.Connection) -> bool:
        """Whether the database holds the store, with no read of its data: each write puts the store's row into
        `json_rows`, and a removal takes it out, so `read` gives None exactly when this is False."""
        return conn.execute("SELECT 1 FROM json_rows WHERE name = ?", (self.name,)).fetchone() is not None

    def _collection(self, conn: sqlite3.Connection, spec: Collection, record: dict) -> Any:
        rows = conn.execute(f'SELECT key, doc FROM "{spec.table}" ORDER BY ord').fetchall()
        if record["kind"] == OBJECT:
            return {key: json.loads(doc) for key, doc in rows}
        return [json.loads(doc) for _, doc in rows]

    def read(self, conn: sqlite3.Connection) -> Any:
        row = conn.execute("SELECT data FROM json_rows WHERE name = ?", (self.name,)).fetchone()
        if row is None:
            return None
        saved = json.loads(row[0])
        by_field = {spec.field: spec for spec in self.collections}
        held = saved["collections"]
        if ROOT in held:
            return self._collection(conn, by_field[ROOT], held[ROOT])
        if not isinstance(saved["rest"], dict):
            return saved["rest"]
        merged = dict(saved["rest"])
        for field, record in held.items():
            merged[field] = self._collection(conn, by_field[field], record)
        return {key: merged[key] for key in saved["order"] if key in merged} | {k: v for k, v in merged.items() if k not in saved["order"]}


def mappers() -> dict[str, CollectionMapper]:
    return {name: CollectionMapper(name, collections) for name, collections in SPECS.items()}
