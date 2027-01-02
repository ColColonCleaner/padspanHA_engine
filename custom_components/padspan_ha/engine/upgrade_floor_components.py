# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the built walls, the doors, the windows and the open edges are upgraded (docs/07_UPGRADE.md, 7.5.2 and 7.5.3).

The pre-engine version kept them in two stores. `fabric` has the walls that weaken a signal, and a door or a window there is
such a wall with a sensor or a name. `house3d` has the openings that a person drew in the 3D house, and the facts that a door
or a window of `fabric` has only there.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any

from .upgrade_house import FABRIC, HOUSE3D
from .upgrade_readers import as_color, as_dict, as_list, as_number, as_points, as_size, as_z, in_range
from .upgrade_run import Outline, Run

Point = tuple[float, float]

MATERIALS = ("brick", "concrete", "drywall", "glass", "metal", "stone", "tile", "wood")
# The losses that the pre-engine version filled in for a material. Each other one had 6.
USUAL_LOSS_DB = {"brick": 4.0, "concrete": 8.0, "metal": 12.0}
OTHER_LOSS_DB = 6.0
HIGHEST_LOSS_DB = 30.0
ENCLOSE_LOSS_DB = 3.0
# A side of a room and the wall that Enclose made along it have the same two ends, except for rounded numbers.
SAME_CORNER_M = 0.05
# The usual heights in the pre-engine version's 3D house.
SILL_M, WINDOW_TOP_M, DOOR_TOP_M = 0.9, 2.1, 2.03
# The pre-engine version stored an opening with no wall above it as a doorway with this height.
NO_WALL_ABOVE_M = 10.0
# Two lines are one line of a wall when they have almost one direction and are this close to each other.
ONE_DIRECTION = math.cos(math.radians(8))
ONE_LINE_M = 0.46
# How far from a door the two places are that say which rooms it connects.
BESIDE_M = 0.45
# What a person chose for a door in the 3D house, by its old key: the column with a list of words.
DOOR_WORDS = {
    "type": "door_type",
    "hinge": "hinge_side",
    "swing": "swing_direction",
    "slide": "slide_direction",
    "face": "facing_direction",
}
OPENING_ID = re.compile(r"(win|door|doorway)_[0-9a-f]{8}")


@dataclass(slots=True)
class Opening:
    """One door, window, doorway or open edge, or one built wall, before it has a row."""

    store: str
    key: str
    floor: str
    component_type: str
    points: list[Point]
    name: str | None = None
    material: str | None = None
    loss_db: float | None = None
    railing: str | None = None
    # The entities by their job, and the facts from the 3D house.
    entities: dict[str, str] = field(default_factory=dict)
    state_inverted: bool = False
    facts: dict[str, Any] = field(default_factory=dict)
    is_in_both_stores: bool = False
    # Its key in the 3D house, where the map has it too.
    other_key: str | None = None


def create(run: Run) -> None:
    """Creates the floor components with their points, their entities and the facts of each door."""
    walls = [wall for wall in as_list(run.stores.data("fabric"), "rf_barriers_m") if isinstance(wall, dict)]
    walls = _without_enclosed_rooms(run, walls)
    stored = as_dict(run.stores.data("house3d"), "openings")
    found = [opening for wall in walls for opening in _from_a_wall(run, wall, stored)]
    keys = {str(wall.get("id")) for wall in walls}
    for key in sorted(stored):
        if OPENING_ID.fullmatch(key):
            _add_drawn_opening(run, found, key, stored[key])
        elif key not in keys:
            run.notes.add(HOUSE3D, "opening", "opening_of_a_deleted_wall", key)
    for opening in found:
        _add_rows(run, opening)


# -- the walls that Enclose made ------------------------------------------------------------------------------------------


def _without_enclosed_rooms(run: Run, walls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Gives a room the loss that Enclose gave the walls along all of its sides. Returns every other wall."""
    for name, outline in run.house.outlines.items():
        if outline.shape != "polygon":
            continue
        free = [
            wall
            for wall in walls
            if run.house.floor_key(wall.get("floor_id")) == outline.floor
            and str(wall.get("material") or "custom") == "custom"
            and as_number(wall.get("attenuation_dbm")) == ENCLOSE_LOSS_DB
            and not _entities(wall)
        ]
        # Two rooms can have a wall each at one place. Each room takes the one with its own name first.
        free.sort(key=lambda wall: not str(wall.get("name") or "").startswith(f"{name} wall "))
        taken: list[dict[str, Any]] = []
        for start, end in zip(outline.corners, [*outline.corners[1:], outline.corners[0]], strict=True):
            side = next((wall for wall in free if _has_ends(_points(wall), start, end)), None)
            if side is None:
                break
            taken.append(side)
        else:
            run.db.execute("UPDATE room SET wall_attenuation_db = ? WHERE id = ?", (ENCLOSE_LOSS_DB, outline.room_id))
            walls = [wall for wall in walls if not _is_in(wall, taken)]
    return walls


def _is_in(wall: dict[str, Any], walls: list[dict[str, Any]]) -> bool:
    return any(wall is other for other in walls)


def _has_ends(points: list[Point], start: Point, end: Point) -> bool:
    return len(points) == 2 and any(
        math.dist(one, start) <= SAME_CORNER_M and math.dist(other, end) <= SAME_CORNER_M
        for one, other in (points, reversed(points))
    )


# -- a wall on the map ----------------------------------------------------------------------------------------------------


def _from_a_wall(run: Run, wall: dict[str, Any], stored: Mapping[str, Any]) -> list[Opening]:
    """The components for one wall on the map. When the line of an opening has a corner, each part is an opening."""
    key, name = str(wall.get("id") or ""), str(wall.get("name") or "").strip()
    floor, points = run.house.floor_key(wall.get("floor_id")), _points(wall)
    if floor is None:
        run.notes.add(FABRIC, "wall", "wall_on_no_floor", key, name=name, old_value=wall.get("floor_id"))
        return []
    if len(points) < 2:
        run.notes.add(FABRIC, "wall", "wall_line_not_readable", key, name=name)
        return []
    word = str(wall.get("material") or "").strip().lower()
    entities = _entities(wall)
    component_type = _component_type(run, wall, word, name)
    sensor = str(wall.get("linked_entity_id") or "")
    if sensor.startswith("lock.") and entities["lock"] != sensor:
        run.notes.add(FABRIC, "wall", "second_lock", key, name=name, old_value=sensor, new_value=entities["lock"])
    material = word if word in MATERIALS else None
    if word not in (*MATERIALS, "custom", "open", ""):
        name = f"{name} ({word})"
        run.notes.add(FABRIC, "wall", "material_not_known", key, name=name, old_value=word)
    if component_type == "built_wall":
        lines = [points]
    else:
        lines = [[start, end] for start, end in pairwise(points)]
        if len(lines) > 1:
            run.notes.add(FABRIC, "wall", "opening_in_parts", key, name=name, new_value=len(lines))
    made = [
        Opening(
            FABRIC,
            key,
            floor,
            component_type,
            line,
            name=name or None,
            material=material,
            loss_db=_loss_db(run, wall, word, component_type, name),
            railing=(
                str(wall["rail"]) if component_type == "open_edge" and wall.get("rail") in ("glass", "none") else None
            ),
            entities=dict(entities) if component_type in ("door", "window") else {},
            state_inverted=wall.get("invert_state") is True,
            facts=dict(as_dict(stored, key)) if component_type in ("door", "window") else {},
        )
        for line in lines
    ]
    if as_dict(stored, key) and component_type not in ("door", "window"):
        run.notes.add(HOUSE3D, "opening", "opening_is_now_a_wall", key, name=name)
    return made


def _points(wall: Mapping[str, Any]) -> list[Point]:
    """The points of a wall's line, without a point that equals the one before it."""
    found: list[Point] = []
    for point in as_points(wall, "points_m"):
        if not found or found[-1] != point:
            found.append(point)
    return found


def _entities(wall: Mapping[str, Any]) -> dict[str, str]:
    """The entities of a wall, by their job. A lock can stand where a sensor does, and it says nothing about the state."""
    jobs = {"state": "linked_entity_id", "opener": "linked_opener_entity_id", "lock": "linked_lock_entity_id"}
    found = {job: str(wall[key]) for job, key in jobs.items() if wall.get(key)}
    if found.get("state", "").startswith("lock."):
        lock = found.pop("state")
        found.setdefault("lock", lock)
    return found


def _component_type(run: Run, wall: Mapping[str, Any], material: str, name: str) -> str:
    """What the pre-engine version showed the wall as: by the class of its sensor, and then by its material and its name."""
    sensor, has_entity = str(wall.get("linked_entity_id") or ""), bool(_entities(wall))
    sensor_class = run.facts.entity_classes.get(sensor)
    if sensor_class == "window":
        return "window"
    if sensor_class in ("door", "garage_door", "opening") or sensor.startswith("lock."):
        return "door"
    if material == "open" and not has_entity:
        return "open_edge"
    if material == "glass" or "window" in name.lower():
        return "window"
    if has_entity or re.search(r"\b(door|gate)\b", name, re.IGNORECASE):
        return "door"
    return "built_wall"


def _loss_db(run: Run, wall: Mapping[str, Any], word: str, component_type: str, name: str) -> float | None:
    """The loss that a person typed. The usual loss of a material is none, where the row can say that material."""
    loss = as_number(wall.get("attenuation_dbm"))
    if loss is None or component_type == "open_edge":
        return None
    # An opening with no material and no loss would count as the wall around it, so it keeps the number.
    if loss == USUAL_LOSS_DB.get(word, OTHER_LOSS_DB) and (word in MATERIALS or component_type == "built_wall"):
        return None
    kept = min(max(loss, 0.0), HIGHEST_LOSS_DB)
    if kept != loss:
        run.notes.add(
            FABRIC, "wall", "loss_out_of_range", str(wall.get("id")), name=name, old_value=loss, new_value=kept
        )
    return kept


# -- an opening in the 3D house -------------------------------------------------------------------------------------------


def _add_drawn_opening(run: Run, found: list[Opening], key: str, entry: Any) -> None:
    """Adds an opening that a person drew in the 3D house. When the map has it too, the one from the map gets its facts."""
    entry = entry if isinstance(entry, dict) else {}
    floor = run.house.floor_key(entry.get("floor_id"))
    points = _points({"points_m": [entry.get("a_m"), entry.get("b_m")]})
    if floor is None or len(points) < 2:
        reason = "opening_on_no_floor" if floor is None else "opening_line_not_readable"
        run.notes.add(HOUSE3D, "opening", reason, key, old_value=entry.get("floor_id"))
        return
    component_type = {"win": "window", "door": "door", "doorway": "doorway"}[key.partition("_")[0]]
    if component_type == "doorway" and (as_number(entry.get("head_m")) or 0) >= NO_WALL_ABOVE_M:
        found.append(Opening(HOUSE3D, key, floor, "open_edge", points, railing="none"))
        return
    for other in found:
        is_free = other.store == FABRIC and not other.is_in_both_stores
        if (
            is_free
            and (other.floor, other.component_type) == (floor, component_type)
            and _overlap(other.points, points)
        ):
            other.facts = entry | other.facts
            other.is_in_both_stores, other.other_key = True, key
            if not _has_ends(points, other.points[0], other.points[-1]):
                run.notes.add(HOUSE3D, "opening", "place_from_the_map", key, name=other.name)
            return
    found.append(Opening(HOUSE3D, key, floor, component_type, points, facts=dict(entry)))


def _overlap(one: list[Point], other: list[Point]) -> bool:
    """Whether two openings are in one wall, and share more than half of the shorter one's length."""
    length, other_length = math.dist(*one), math.dist(*other)
    along = ((one[1][0] - one[0][0]) / length, (one[1][1] - one[0][1]) / length)
    direction = ((other[1][0] - other[0][0]) / other_length, (other[1][1] - other[0][1]) / other_length)
    if abs(along[0] * direction[0] + along[1] * direction[1]) < ONE_DIRECTION:
        return False
    places = []
    for end in other:
        x, y = end[0] - one[0][0], end[1] - one[0][1]
        if abs(y * along[0] - x * along[1]) > ONE_LINE_M:
            return False
        places.append(x * along[0] + y * along[1])
    shared = min(length, max(places)) - max(0.0, min(places))
    return shared > min(length, other_length) / 2


# -- the rows -------------------------------------------------------------------------------------------------------------


def _add_rows(run: Run, opening: Opening) -> None:
    is_opening = opening.component_type in ("door", "window", "doorway")
    beside = _rooms_beside(run, opening) if is_opening else ([], [])
    bottom = top = None
    sill, head = as_z(opening.facts.get("sill_m")), as_size(opening.facts.get("head_m"))
    if is_opening:
        # The old heights count from the surface where the opening is, which can be a raised room.
        surface = _surface_m(beside)
        usual_top = WINDOW_TOP_M if opening.component_type == "window" else DOOR_TOP_M
        if opening.component_type == "window":
            usual_sill = SILL_M if head is None else min(SILL_M, head / 2)
            bottom = surface + (usual_sill if sill is None else sill)
            usual_top = max(usual_top, bottom - surface + 0.1)
            if head is not None and surface + head <= bottom:
                head = None  # a top below the bottom says nothing
        top = in_range(surface + (usual_top if head is None else head))
        if bottom is not None:
            bottom = min(in_range(bottom), top - 0.1)
    component_id = run.add(
        "floor_component",
        floor_id=run.house.floors[opening.floor],
        name=opening.name,
        floor_component_type=opening.component_type,
        material=opening.material,
        attenuation_db=opening.loss_db,
        railing_type=opening.railing,
        bottom_z_m=bottom,
        bottom_z_is_provisional=int(bottom is not None and sill is None),
        top_z_m=top,
        top_z_is_provisional=int(top is not None and head is None),
    )
    for key in filter(None, (opening.key, opening.other_key)):
        run.openings.setdefault(key, component_id)
    points = opening.points
    if opening.component_type == "door" and _in_was_on_the_left(beside):
        points = points[::-1]
    for position, (x, y) in enumerate(points):
        run.add(
            "floor_component_point",
            floor_component_id=component_id,
            floor_component_type=opening.component_type,
            line_position=position,
            x_m=x,
            y_m=y,
        )
    if opening.component_type == "door":
        _add_door(run, component_id, opening)
    _add_entities(run, component_id, opening)


def _rooms_beside(run: Run, opening: Opening) -> tuple[list[Outline], list[Outline]]:
    """The rooms on the left side and on the right side of an opening, in the old map's order. The y goes down the map,
    so the right side of a line from left to right is below it."""
    (x0, y0), (x1, y1) = opening.points[0], opening.points[-1]
    length = math.dist(*opening.points)
    step_x, step_y = -(y1 - y0) / length * BESIDE_M, (x1 - x0) / length * BESIDE_M
    x, y = (x0 + x1) / 2, (y0 + y1) / 2
    rooms = [outline for outline in run.house.outlines.values() if outline.floor == opening.floor]
    left = [room for room in rooms if room.contains(x - step_x, y - step_y)]
    return left, [room for room in rooms if room.contains(x + step_x, y + step_y)]


def _surface_m(beside: tuple[list[Outline], list[Outline]]) -> float:
    """The z that the surface has at an opening. Between a raised room and a usual one, it is the usual one's."""
    rooms = [*beside[1], *beside[0]]
    if any(room.is_indoor and not room.bottom_z_m for room in rooms):
        return 0.0
    return next((room.bottom_z_m for room in rooms if room.bottom_z_m), 0.0)


def _in_was_on_the_left(beside: tuple[list[Outline], list[Outline]]) -> bool:
    """Whether `in` was the left side for the old version, where it is the right side for the new one. Where only one side
    has an indoor room, that side is `in` for both. Where both sides have one, the old version took the first room's."""
    left = [room for room in beside[0] if room.is_indoor]
    right = [room for room in beside[1] if room.is_indoor]
    return bool(left and right) and left[0].map_position < right[0].map_position


def _add_door(run: Run, component_id: int, opening: Opening) -> None:
    facts, key = opening.facts, opening.other_key or opening.key
    shown, panels = facts.get("shown"), as_number(facts.get("panels"))
    words = {column: facts.get(old) for old, column in DOOR_WORDS.items()} | {
        "shown_state": "closed" if shown == "shut" else shown
    }
    door: dict[str, Any] = {
        column: run.word(f"floor_component_door_{column}", word, HOUSE3D, "opening", key, name=opening.name)
        for column, word in words.items()
    } | {
        "panel_count": None if panels is None else min(max(int(panels), 1), 4),
        "glazed": {True: 1, False: 0}.get(facts["glass"]) if isinstance(facts.get("glass"), bool) else None,
        "color": as_color(facts.get("color")),
    }
    if any(value is not None for value in door.values()):
        run.add("floor_component_door", floor_component_id=component_id, **door)


def _add_entities(run: Run, component_id: int, opening: Opening) -> None:
    """The entities of a door or a window. The one from the map counts before the one from the 3D house."""
    linked = opening.facts.get("link")
    if linked and opening.entities.setdefault("state", str(linked)) != linked:
        run.notes.add(
            HOUSE3D,
            "opening",
            "entity_from_the_map",
            opening.key,
            name=opening.name,
            old_value=linked,
            new_value=opening.entities["state"],
        )
    for job, entity in opening.entities.items():
        entity_id = run.entity(entity)
        if entity_id is None:
            run.notes.add(
                opening.store, "opening", "entity_id_not_readable", opening.key, name=opening.name, old_value=entity
            )
            continue
        run.add(
            "floor_component_entity",
            floor_component_id=component_id,
            floor_component_type=opening.component_type,
            component_job=job,
            entity_id=entity_id,
            state_inverted=int(job == "state" and opening.state_inverted),
        )
