# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""What all parts of an upgrade share while it runs: the database, the stores, the facts and the notes."""

from __future__ import annotations

import math
import re
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .contract import messages
from .storage.configuration_changes import Author
from .storage.database_file import SCRIPT
from .upgrade_device_keys import DeviceKey, parse
from .upgrade_files import StoreFiles
from .upgrade_notes import Notes
from .upgrade_readers import as_word

if TYPE_CHECKING:
    from .upgrade_furniture import Piece
    from .upgrade_vacuums import Vacuum

UPGRADE = Author("upgrade")
ENTITY_ID = re.compile(r"(?=.{1,255}$)[a-z0-9_]+\.[a-z0-9_]+")
# A column with a list of words, in the form that the tables' script has.
WORD_LIST = re.compile(r"CONSTRAINT (\w+)_words CHECK \(\w+ IN \(([^)]*)\)")


@cache
def word_lists() -> dict[str, frozenset[str]]:
    """The words that each column with such a list accepts, by the table and the column."""
    script = SCRIPT.read_text(encoding="utf-8")
    return {column: frozenset(re.findall(r"'([^']*)'", words)) for column, words in WORD_LIST.findall(script)}


@dataclass(frozen=True, slots=True)
class Facts:
    """What the bridge says about Home Assistant before the upgrade starts: each floor with its `floor_id`, `name` and
    `level`, each area with its `area_id`, `name` and `floor_id`, the device class of each entity that has one, and the
    device of each scanner that has one, with its `source`, `device_id` and `area_id`. `persons` has each
    person's name by the id of the person's entity. `notify_entities` has the id of each notify entity. The target
    that the pre-engine version picks for a notification with no target is `automatic_notify_target`.
    `wled_addresses` has the hardware address of each WLED controller by its device in Home Assistant, and `users` has the
    id of each person's user by the id of the person's entity."""

    floors: tuple[Mapping[str, Any], ...] = ()
    areas: tuple[Mapping[str, Any], ...] = ()
    entity_classes: Mapping[str, str] = field(default_factory=dict)
    scanners: tuple[Mapping[str, Any], ...] = ()
    persons: Mapping[str, str] = field(default_factory=dict)
    notify_entities: frozenset[str] = frozenset()
    automatic_notify_target: str = ""
    wled_addresses: Mapping[str, str] = field(default_factory=dict)
    time_zone: str = "UTC"
    users: Mapping[str, str] = field(default_factory=dict)

    @classmethod
    def from_bridge(cls, answer: messages.UpgradeFacts, time_zone: str) -> Facts:
        facts = messages.to_dict(answer)
        del facts["continue_without"]
        return cls(**facts, time_zone=time_zone)


NO_FACTS = Facts()


@dataclass(frozen=True, slots=True)
class Placement:
    """Where a floorplan is on its floor, as in the columns of `floorplan`. Each thing on its image has its place by it."""

    floor: str | None
    origin_x_m: float
    origin_y_m: float
    width_m: float
    depth_m: float
    rotation_degrees: float
    shear_degrees: float
    is_provisional: bool

    def place(self, x_fraction: float, y_fraction: float) -> tuple[float, float]:
        """The place on the floor for a place on the image."""
        along, down = math.radians(self.rotation_degrees), math.radians(self.rotation_degrees + self.shear_degrees)
        x, y = x_fraction * self.width_m, y_fraction * self.depth_m
        return (
            self.origin_x_m + x * math.cos(along) - y * math.sin(down),
            self.origin_y_m + x * math.sin(along) + y * math.cos(down),
        )

    def fractions(self, x_m: float, y_m: float) -> tuple[float, float]:
        """The place on the image for a place on the floor."""
        x, y = self._on_image(x_m - self.origin_x_m, y_m - self.origin_y_m)
        return x / self.width_m, y / self.depth_m

    def rotation_on_image(self, degrees: float) -> float:
        """The rotation on the image for a thing with this rotation on the floor. Its front gives the direction."""
        angle = math.radians(degrees)
        x, y = self._on_image(-math.sin(angle), math.cos(angle))
        return round(math.degrees(math.atan2(-x, y)), 6) % 360

    def _on_image(self, x: float, y: float) -> tuple[float, float]:
        """A distance on the floor as the distance to the right and the distance down on the image, both in meters."""
        along, down = math.radians(self.rotation_degrees), math.radians(self.rotation_degrees + self.shear_degrees)
        size = math.cos(math.radians(self.shear_degrees))
        return (
            (x * math.cos(down) + y * math.sin(down)) / size,
            (y * math.cos(along) - x * math.sin(along)) / size,
        )


@dataclass(frozen=True, slots=True)
class Outline:
    """One room's outline, for each later part that must know which room is at a place."""

    room_id: int
    floor: str
    shape: str
    corners: list[tuple[float, float]]
    bottom_z_m: float | None
    is_indoor: bool
    # The room's position in the old map's order.
    map_position: int

    def contains(self, x: float, y: float) -> bool:
        """Whether a place on the floor is in the room."""
        if self.shape == "circle":
            return math.dist(self.corners[0], (x, y)) < math.dist(*self.corners)
        inside = False
        for (x0, y0), (x1, y1) in zip(self.corners, [*self.corners[1:], self.corners[0]], strict=True):
            if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / (y1 - y0) + x0:
                inside = not inside
        return inside


@dataclass(slots=True)
class House:
    """The floors and the rooms that the new database has, for each later part."""

    floors: dict[str, int] = field(default_factory=dict)
    rooms: dict[str, int] = field(default_factory=dict)
    # The z of each floor's surface in the house.
    surfaces_m: dict[str, float] = field(default_factory=dict)
    # The outline of each room that has one, by the room's name.
    outlines: dict[str, Outline] = field(default_factory=dict)
    # Each floorplan's place and its row, by its old key.
    placements: dict[str, Placement] = field(default_factory=dict)
    floorplans: dict[str, int] = field(default_factory=dict)
    # The corners of each box that the starter house drew, by the room's name.
    starter_boxes: dict[str, list[tuple[float, float]]] = field(default_factory=dict)
    # Another key that a store can have for a floor.
    other_floor_keys: dict[str, str] = field(default_factory=dict)

    def floor_key(self, stored: Any) -> str | None:
        """The key for the floor that a record names. In a house with one floor, each record is on that floor."""
        key = str(stored or "")
        key = self.other_floor_keys.get(key, key)
        if key in self.floors:
            return key
        return next(iter(self.floors)) if len(self.floors) == 1 else None

    def room_of_the_past(self, run: Run, name: str, floor: str | None = None) -> int:
        """The `id` of a room by its old name. A name that the house does not have gets a retired room, so no record
        from the past loses its room. An empty name counts as the room `?`."""
        name = name or "?"
        if name not in self.rooms:
            floor_id = self.floors.get(floor or "")
            self.rooms[name] = run.add("room", name=name, floor_id=floor_id, retired_ms=run.now_ms)
        return self.rooms[name]


@dataclass(slots=True)
class Run:
    """One upgrade while it runs. Each part reads its stores from `stores`, creates rows with `add`, and says in `notes`
    what it omitted or changed."""

    db: sqlite3.Connection
    config_dir: Path
    stores: StoreFiles
    author_id: int
    now_ms: int
    facts: Facts = field(default_factory=Facts)
    # The engine's own folder, for the files beside the database.
    data_dir: Path = Path()
    notes: Notes = field(default_factory=Notes)
    # What the part for the house created. The later parts find a room and a floor here.
    house: House = field(default_factory=House)
    entities: dict[str, int] = field(default_factory=dict)
    # The `id` of each scanner by its old key.
    scanners: dict[str, int] = field(default_factory=dict)
    # The `id` of each device by each of its old keys, of each person by the person's entity, and of each recipient by its
    # target in lower case.
    devices: dict[DeviceKey, int] = field(default_factory=dict)
    persons: dict[str, int] = field(default_factory=dict)
    recipients: dict[str, int] = field(default_factory=dict)
    # Each piece of furniture that has its row, by its old key.
    pieces: dict[str, Piece] = field(default_factory=dict)
    # Each floor component's `id` by the old key of its opening or its wall.
    openings: dict[str, int] = field(default_factory=dict)
    # The `id` of each light group and of each subzone by its old key.
    light_groups: dict[str, int] = field(default_factory=dict)
    subzones: dict[str, int] = field(default_factory=dict)
    # The `id` of each calibration point by its old id.
    points: dict[str, int] = field(default_factory=dict)
    # Each vacuum by the id that an old record has for it.
    vacuums: dict[str, Vacuum] = field(default_factory=dict)
    # For each calibration point of a vacuum, by its old id: its outing, its standstill where that one has a place, and the
    # weight that the outing's influence gives.
    vacuum_points: dict[str, tuple[int, int | None, float]] = field(default_factory=dict)

    # Each AI session's `id` by its part in the old store and its key there.
    ai_sessions: dict[tuple[str, str], int] = field(default_factory=dict)

    def word(
        self, column: str, stored: Any, store: str, record_type: str, key: str, *, name: str | None = None
    ) -> str | None:
        """The word for a column that has a list of words, such as `floor_component_door_hinge_side`. None: the store has
        no word, or one that the list does not have, and then a note names it."""
        if stored in (None, ""):
            return None
        if as_word(stored) in word_lists()[column]:
            return as_word(stored)
        self.notes.add(store, record_type, "word_not_known", key, name=name, old_value=stored)
        return None

    def device(self, old_key: object) -> int | None:
        """The `id` of a device by any of its old keys. None: no device has the key."""
        key = parse(old_key)
        return self.devices.get(key) if key is not None else None

    def name_of(self, device_id: int | None) -> str | None:
        found = self.db.execute("SELECT name FROM device WHERE id = ?", (device_id,)).fetchone()
        return found[0] if found else None

    def person(self, entity_id: str) -> int | None:
        """The `id` of a person's row, which the first call for the person creates. None: the text names no person."""
        if entity_id not in self.persons:
            entity = self.entity(entity_id) if entity_id.startswith("person.") else None
            if entity is None:
                return None
            self.persons[entity_id] = self.add("person", entity_id=entity)
        return self.persons[entity_id]

    def entity(self, entity_id: str) -> int | None:
        """The `id` of an entity's row, which the first call for the entity creates. None: the text is no entity id."""
        if entity_id not in self.entities:
            if not ENTITY_ID.fullmatch(entity_id):
                return None
            self.entities[entity_id] = self.add("entity", home_assistant_entity_id=entity_id)
        return self.entities[entity_id]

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
