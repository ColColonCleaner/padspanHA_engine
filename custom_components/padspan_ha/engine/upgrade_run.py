# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""What all parts of an upgrade share while it runs: the database, the stores, the facts and the notes."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from typing import Any, Mapping

from .storage.configuration_changes import Author
from .upgrade_files import StoreFiles
from .upgrade_notes import Notes

UPGRADE = Author("upgrade")


@dataclass(frozen=True, slots=True)
class Facts:
    """What the bridge says about Home Assistant before the upgrade starts: each floor with its `floor_id`, `name` and
    `level`, and each area with its `area_id`, `name` and `floor_id`."""

    floors: tuple[Mapping[str, Any], ...] = ()
    areas: tuple[Mapping[str, Any], ...] = ()


@dataclass(slots=True)
class House:
    """The floors and the rooms that the new database has, for each later part."""

    floors: dict[str, int] = field(default_factory=dict)
    rooms: dict[str, int] = field(default_factory=dict)
    # The z of each floor's surface in the house.
    surfaces_m: dict[str, float] = field(default_factory=dict)

    def room_of_the_past(self, run: Run, name: str, floor: str | None = None) -> int:
        """The `id` of a room by its old name. A name that the house does not have gets a retired room, so no record
        from the past loses its room."""
        if name not in self.rooms:
            floor_id = self.floors.get(floor or "")
            self.rooms[name] = run.add("room", name=name, floor_id=floor_id, retired_ms=run.now_ms)
        return self.rooms[name]


@dataclass(slots=True)
class Run:
    """One upgrade while it runs. Each part reads its stores from `stores`, creates rows with `add`, and says in `notes`
    what it omitted or changed."""

    db: sqlite3.Connection
    stores: StoreFiles
    author_id: int
    now_ms: int
    facts: Facts = field(default_factory=Facts)
    notes: Notes = field(default_factory=Notes)
    # What the part for the house created. The later parts find a room and a floor here.
    house: House = field(default_factory=House)

    def add(self, table: str, *, at_ms: int | None = None, **values: Any) -> int:
        """Creates one row and gives its `id`. `at_ms` is the time in the old file, where it has one."""
        time = self.now_ms if at_ms is None else at_ms
        row = values | {
            "created_ms": time,
            "created_by": self.author_id,
            "updated_ms": time,
            "updated_by": self.author_id,
        }
        done = self.db.execute(
            f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values())
        )
        return done.lastrowid or 0
