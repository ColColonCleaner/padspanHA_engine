# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the floors, the rooms and their outlines are upgraded (docs/07_UPGRADE.md, 7.5.1 and 7.5.3).

The pre-engine version kept the floors and the rooms' values in the store `model`, each outline in the store `fabric`, and
the finishes for the 3D house in the store `house3d`. A room's name was its key everywhere. So this part also gives every later part the `id` of a room by its name,
and the `id` of a floor by its old key.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from . import upgrade_floorplans
from .upgrade_notes import Notes
from .upgrade_readers import (
    FREE_WORD,
    as_color,
    as_dict,
    as_list,
    as_number,
    as_points,
    as_size,
    as_word,
    as_z,
    time_ms,
)
from .upgrade_run import Outline, Run

MODEL = "padspan_ha.model"
FABRIC = "padspan_ha.fabric"
HOUSE3D = "padspan_ha.house3d"
MAIN_FLOOR = "main"
OUTDOOR_FLOOR = "__outside__"
OUTDOOR_FLOORS = (OUTDOOR_FLOOR, "outside", "outdoor", "outdoors", "exterior", "garden", "yard")
# A room with such a name was an outdoor one for the old version, until a person said something else.
OUTDOOR_ROOM = re.compile(
    r"\b(deck|patio|porch|balcony|terrace|veranda|yard|garden|lawn|driveway|outside|outdoor)\b",
    re.IGNORECASE | re.ASCII,
)
# The old 3D house drew a round wall as this many flat ones, and a person could give each one a color.
ROUND_WALL_PARTS = 24
# The floor list of a home in which nobody changed it.
DEFAULT_FLOOR = {"id": MAIN_FLOOR, "name": "Main Floor"}
USUAL_FLOOR_HEIGHT_M = 2.8
# A corner of the starter house is at its place, except for a rounded number.
SAME_BOX_M = 0.002
# The level that a floor's old key suggests, where nothing else gives one.
USUAL_LEVELS = {
    **dict.fromkeys(("subbasement", "sub_basement"), -2),
    **dict.fromkeys(("cellar", "basement", "lower", "downstairs", "lower_floor"), -1),
    **dict.fromkeys(("ground", "main", "first", "mainfloor", "main_floor", "ground_floor", "first_floor"), 0),
    **dict.fromkeys(OUTDOOR_FLOORS, 0),
    **dict.fromkeys(("upper", "upstairs", "second", "middle", "upper_floor", "second_floor"), 1),
    **dict.fromkeys(("third", "third_floor", "loft"), 2),
    "attic": 3,
    "roof": 4,
}


@dataclass(frozen=True, slots=True)
class OldFloor:
    """One floor before it has a row."""

    key: str
    name: str
    level: int | None
    surface_m: float | None
    height_m: float | None
    is_home_assistants: bool


def create(run: Run) -> None:
    """Creates the floors, the rooms and their corners."""
    model, fabric = run.stores.data("model"), run.stores.data("fabric")
    known = [floor.get("floor_id") for floor in run.facts.floors]
    known += [floor.get("id") for floor in as_list(model, "floors") if isinstance(floor, dict)]
    if "outside" in known:
        # The old version had one outdoor floor, and it used Home Assistant's floor with this key for it.
        run.house.other_floor_keys[OUTDOOR_FLOOR] = "outside"
    drawn = _drawings(run, fabric)
    used = {room_floor for outlines in drawn.values() for room_floor in outlines}
    floors = _floors(run, model, used)
    _create_floors(run, floors)
    upgrade_floorplans.find_placements(run, drawn)
    drawn |= upgrade_floorplans.traced_drawings(run, drawn)
    _create_rooms(run, model, drawn)


# -- the floors -----------------------------------------------------------------------------------------------------------


def _floors(run: Run, model: Mapping[str, Any], used: set[str]) -> list[OldFloor]:
    """The house's floors from the lowest one up: Home Assistant's, the stored ones, and each one that a room names."""
    stored = {
        str(floor["id"]): floor for floor in as_list(model, "floors") if isinstance(floor, dict) and floor.get("id")
    }
    registry = {str(floor["floor_id"]): floor for floor in run.facts.floors}
    other_keys = run.house.other_floor_keys
    named = {
        other_keys.get(str(room.get("floor_id")), str(room.get("floor_id") or MAIN_FLOOR))
        for room in as_dict(model, "room_meta").values()
        if isinstance(room, dict)
    }
    # The old version wrote its first floor for each room of which it knew no floor. With Home Assistant's floors, that
    # word alone is no floor.
    used = used | (named - {MAIN_FLOOR} if registry else named)
    # A home with Home Assistant's floors can still have the old version's first floor in its list, with nothing on it.
    keys = [*registry, *(key for key in stored if key not in registry and (key in used or not registry))]
    keys += sorted(used - set(keys))
    for key in stored:
        if key not in keys and stored[key] != DEFAULT_FLOOR:
            name = str(stored[key].get("name") or key)
            run.notes.add(MODEL, "floor", "floor_with_nothing_on_it", key, name=name)
    every_level_is_known = bool(registry) and all(floor.get("level") is not None for floor in registry.values())
    found = []
    for key in keys:
        old, new = stored.get(key, {}), registry.get(key, {})
        levels = (new.get("level"), old.get("level")) if every_level_is_known else (old.get("level"), new.get("level"))
        known = [level for level in map(as_number, levels) if level is not None]
        level = int(known[0]) if known else USUAL_LEVELS.get(key.strip().lower().replace(" ", "_"))
        name = str(new.get("name") or old.get("name") or ("Outside" if key == OUTDOOR_FLOOR else key))
        found.append(
            OldFloor(
                key,
                name,
                level,
                as_number(old.get("base_elevation_m")),
                as_size(old.get("floor_to_floor_m")),
                key in registry,
            )
        )
    return sorted(
        found, key=lambda floor: (floor.level is None, floor.level or 0, floor.name if floor.level is None else "")
    )


def _create_floors(run: Run, floors: list[OldFloor]) -> None:
    """One row for each floor. The z of a surface is the sum of all heights below it, as the old version computed it."""
    finishes = as_dict(run.stores.data("house3d"), "floors")
    for key in finishes:
        if all(key != floor.key for floor in floors):
            color = as_dict(finishes, key).get("outside")
            run.notes.add(HOUSE3D, "floor", "color_of_no_floor", key, old_value=color)
    next_surface = surface = 0.0
    highest = max((floor.level for floor in floors if floor.level is not None), default=-1)
    before: int | None = None
    # The highest surface of all lower levels, and of all floors so far.
    below = so_far = -math.inf
    for floor in floors:
        level = floor.level
        if level is None:
            level = highest = highest + 1
            run.notes.add(MODEL, "floor", "floor_level_guessed", floor.key, name=floor.name, new_value=level)
        if level != before:
            below = so_far
        is_measured = floor.surface_m is not None and floor.surface_m > below
        if floor.surface_m is not None and is_measured:
            surface = floor.surface_m
        elif level != before:
            surface = next_surface
        if floor.surface_m is not None and not is_measured:
            run.notes.add(
                MODEL,
                "floor",
                "surface_below_a_lower_floor",
                floor.key,
                name=floor.name,
                old_value=floor.surface_m,
                new_value=surface,
            )
        so_far = max(so_far, surface)
        height = USUAL_FLOOR_HEIGHT_M if floor.height_m is None else floor.height_m
        run.house.surfaces_m[floor.key] = surface
        run.house.floors[floor.key] = run.add(
            "floor",
            name=floor.name,
            home_assistant_floor_id=floor.key if floor.is_home_assistants else None,
            level=level,
            placed_z_m=min(max(surface, -50), 500),
            placed_z_is_provisional=int(not is_measured),
            height_m=height,
            height_is_provisional=int(floor.height_m is None),
            # The other floors are lined up with the first one. The part for the floorplans clears the mark of a floor with
            # a measured floorplan.
            line_up_is_provisional=int(bool(run.house.floors)),
            outside_wall_color=_color(
                run.notes, HOUSE3D, "floor", floor.key, as_dict(finishes, floor.key).get("outside"), floor.name
            ),
        )
        if level != before:
            next_surface = surface + height
        before = level


# -- the rooms ------------------------------------------------------------------------------------------------------------


def _drawings(run: Run, fabric: Mapping[str, Any]) -> dict[str, dict[str, dict[str, Any]]]:
    """Each room's drawing on each floor, by the room's name and the floor's key."""
    found: dict[str, dict[str, dict[str, Any]]] = {}
    for floor, content in as_dict(fabric, "floors").items():
        if isinstance(content, dict):
            for room, drawing in as_dict(content, "rooms").items():
                key = run.house.other_floor_keys.get(str(floor), str(floor))
                found.setdefault(str(room), {})[key] = drawing
    return found


def _create_rooms(run: Run, model: Mapping[str, Any], drawn: dict[str, dict[str, dict[str, Any]]]) -> None:
    areas = {str(area["name"]): area for area in run.facts.areas}
    values = {str(name): value for name, value in as_dict(model, "room_meta").items() if isinstance(value, dict)}
    # A home that uses no areas gave its rooms their names in PadSpan.
    uses_areas = model.get("fabric_sync_mode") != "manual"
    finishes = as_dict(run.stores.data("house3d"), "rooms")
    for name in sorted(set(finishes) - set(areas) - set(values) - set(drawn)):
        run.notes.add(HOUSE3D, "room", "finish_of_a_deleted_room", name, name=name)
    map_positions = {name: position for position, name in enumerate(drawn)}
    only_floor = next(iter(run.house.floors)) if len(run.house.floors) == 1 else None
    for name in [*areas, *sorted((set(values) | set(drawn)) - set(areas))]:
        if not name:
            run.notes.add(MODEL, "room", "room_without_name")
            continue
        area, value = areas.get(name), values.get(name, {})
        floor = _floor_of_the_room(run, name, area, value, drawn.get(name, {})) or only_floor
        outline = _outline(drawn.get(name, {}).get(floor or ""), run.notes, name)
        retired = area is None and uses_areas
        if retired:
            run.notes.add(MODEL if name in values else FABRIC, "room", "room_has_no_area", name, name=name)
        bottom, top = _bottom_and_top(value) if floor is not None else (None, None)
        created = drawn.get(name, {}).get(floor or "", {})
        finish = as_dict(finishes, name)
        is_indoor = _is_indoor(name, floor, value)
        wall_colors = _wall_colors(run.notes, name, finish, outline)
        room_id = run.add(
            "room",
            at_ms=time_ms(created.get("committed_at")) if outline else None,
            floor_id=run.house.floors.get(floor or ""),
            name=name,
            home_assistant_area_id=area["area_id"] if area else None,
            outline_creation_method=_creation_method(created, run.house.starter_boxes.get(name)) if outline else None,
            outline_shape=outline[0] if outline else None,
            bottom_z_m=bottom,
            top_z_m=top,
            enclosure_type=value.get("space") if value.get("space") in ("indoor", "open", "covered") else None,
            color=_color(run.notes, MODEL, "room", name, value.get("color")),
            floor_material=_floor_material(run.notes, name, value.get("surface"), finish.get("floor"), is_indoor),
            floor_color=_color(run.notes, HOUSE3D, "room", name, finish.get("floor_colour")),
            wall_color=_color(run.notes, HOUSE3D, "room", name, finish.get("wall")),
            retired_ms=run.now_ms if retired else None,
        )
        run.house.rooms[name] = room_id
        for position, (x, y) in enumerate(outline[1] if outline else ()):
            run.add(
                "room_corner",
                room_id=room_id,
                outline_shape=outline[0] if outline else None,
                outline_position=position,
                x_m=x,
                y_m=y,
                wall_color=wall_colors.get(position),
            )
        if outline and floor is not None:
            run.house.outlines[name] = Outline(
                room_id, floor, outline[0], outline[1], bottom, is_indoor, map_positions[name]
            )


def _floor_of_the_room(
    run: Run, name: str, area: Mapping[str, Any] | None, value: Mapping[str, Any], drawings: Mapping[str, Any]
) -> str | None:
    """The old key for the room's floor. A drawing says where the room is, and Home Assistant's floor decides between two
    drawings. Without a drawing, the area's floor counts, and then the stored one."""
    of_the_area = str(area["floor_id"]) if area and area.get("floor_id") else None
    if drawings:
        floor = (
            of_the_area if of_the_area in drawings else max(drawings, key=lambda key: (_revision(drawings[key]), key))
        )
        for other in sorted(set(drawings) - {floor}):
            run.notes.add(
                FABRIC, "room_outline", "outline_on_another_floor", name, name=name, old_value=other, new_value=floor
            )
        if of_the_area and of_the_area != floor:
            run.notes.add(
                FABRIC, "room_outline", "area_on_another_floor", name, name=name, old_value=floor, new_value=of_the_area
            )
        return floor
    if of_the_area:
        return of_the_area
    # In a home with Home Assistant's floors, the old version's first floor says only that it knew no floor.
    stored = str(value.get("floor_id") or "")
    stored = run.house.other_floor_keys.get(stored, stored)
    is_known = stored in run.house.floors and (stored != MAIN_FLOOR or not run.facts.floors)
    return stored if is_known else None


def _revision(drawing: Any) -> float:
    return as_number(drawing.get("revision")) or 0 if isinstance(drawing, dict) else 0


def _outline(drawing: Any, notes: Notes, name: str) -> tuple[str, list[tuple[float, float]]] | None:
    """A room's outline. A drawing that nothing can read goes to the list."""
    outline = read_outline(drawing)
    if outline is None and drawing is not None:
        notes.add(FABRIC, "room_outline", "outline_not_readable", name, name=name)
    return outline


def read_outline(drawing: Any) -> tuple[str, list[tuple[float, float]]] | None:
    """The shape and the corners of a drawing. A circle has its center and the point to the right of it."""
    if isinstance(drawing, dict) and drawing.get("type") == "circle":
        x, y, radius = (as_number(drawing.get(key)) for key in ("cx_m", "cy_m", "r_m"))
        if x is not None and y is not None and radius is not None and radius > 0:
            return "circle", [(x, y), (x + radius, y)]
    elif isinstance(drawing, dict):
        points = [
            point for point in as_list(drawing, "points_m") if isinstance(point, (list, tuple)) and len(point) == 2
        ]
        corners = [
            (x, y)
            for x, y in ((as_number(point[0]), as_number(point[1])) for point in points)
            if x is not None and y is not None
        ]
        if len(corners) >= 3 and len(corners) == len(as_list(drawing, "points_m")):
            return "polygon", corners
    return None


def _creation_method(drawing: Mapping[str, Any], starter_box: list[tuple[float, float]] | None) -> str:
    """How the outline was created. A box of the starter house is one until a person changes it."""
    corners = as_points(drawing, "points_m")
    if (
        starter_box
        and len(corners) == len(starter_box)
        and all(math.dist(corner, place) <= SAME_BOX_M for corner, place in zip(corners, starter_box, strict=True))
    ):
        return "starter_house"
    return "import" if drawing.get("committed_by") in ("external_import", "legacy_import") else "drawn"


def _bottom_and_top(value: Mapping[str, Any]) -> tuple[float | None, float | None]:
    """The z of a room's surface and of its ceiling. The old height counted from the room's own surface."""
    bottom, height = as_z(value.get("floor_raise_m")), as_size(value.get("height_m"))
    top = None if height is None else as_z((bottom or 0) + height)
    return bottom or None, top if top is None or top > (bottom or 0) else None


def _color(notes: Notes, store: str, record_type: str, key: str, color: Any, name: str | None = None) -> str | None:
    """The color that a person gave a room or a floor. The old version stored the color that it computed from a room's
    name too."""
    if color in (None, "", _computed_color(key)):
        return None
    found = as_color(color)
    if found is None:
        notes.add(store, record_type, "color_not_readable", key, name=name or key, old_value=color)
    return found


def _computed_color(name: str) -> str:
    """The color that the pre-engine version computed from a room's name."""
    digest = hashlib.sha256(name.encode("utf-8")).digest()
    return "#" + "".join(f"{64 + byte % 160:02x}" for byte in digest[:3])


# -- the finishes for the 3D house ------------------------------------------------------------------------------------------


def _is_indoor(name: str, floor: str | None, value: Mapping[str, Any]) -> bool:
    """Whether the old version drew the room as an indoor one."""
    if str(floor).strip().lower().replace(" ", "_") in OUTDOOR_FLOORS:
        return False
    if value.get("space"):
        return bool(value["space"] == "indoor")
    return OUTDOOR_ROOM.search(name) is None


def _floor_material(notes: Notes, name: str, surface: Any, finish: Any, is_indoor: bool) -> str | None:
    """The material that the old 3D house showed. It showed the pavers only outdoors, and there they came first."""
    surface, finish = (_material(notes, name, word) for word in (surface, finish))
    shown = finish if finish and (is_indoor or not surface) else surface
    if finish and surface:
        notes.add(
            MODEL, "room", "second_floor_material", name, name=name, old_value=surface if shown == finish else finish
        )
    return shown or None


def _material(notes: Notes, name: str, word: Any) -> str:
    if not word or FREE_WORD.fullmatch(as_word(word)):
        return as_word(word)
    notes.add(HOUSE3D, "room", "material_not_known", name, name=name, old_value=word)
    return ""


def _wall_colors(
    notes: Notes, name: str, finish: Mapping[str, Any], outline: tuple[str, list[tuple[float, float]]] | None
) -> dict[int, str]:
    """The color of each wall that has its own, by the position at which its first corner is."""
    colors: dict[int, str] = {}
    for wall, stored in as_dict(finish, "walls").items():
        color = _color(notes, HOUSE3D, "room", name, stored)
        if color is not None and wall.isdecimal():
            colors[int(wall)] = color
    if not colors:
        return {}
    if outline is not None and outline[0] == "circle":
        first = colors.get(0)
        if first is not None and all(colors.get(part) == first for part in range(ROUND_WALL_PARTS)):
            return {1: first}
        notes.add(HOUSE3D, "room", "colors_of_a_round_wall", name, name=name, old_value=sorted(set(colors.values())))
        return {}
    walls = _walls_of_the_old_view(outline[1]) if outline is not None else []
    for number in sorted(colors):
        if number >= len(walls):
            notes.add(HOUSE3D, "room", "color_of_no_wall", name, name=name, old_value=colors[number])
    return {walls[number]: color for number, color in colors.items() if number < len(walls)}


def _walls_of_the_old_view(corners: list[tuple[float, float]]) -> list[int]:
    """The corner at which each wall starts, in the order in which the old 3D house counted the walls. It left out a corner
    that was almost at the place of another one, and it turned an outline that went the other way around."""
    kept: list[int] = []
    for position, corner in enumerate(corners):
        if not kept or math.dist(corners[kept[-1]], corner) > 0.02:
            kept.append(position)
    while len(kept) > 3:
        before, last, first = (corners[kept[index]] for index in (-2, -1, 0))
        gap = math.dist(last, first)
        if gap >= 0.2 or (gap >= 0.03 and _is_square(before, last, first)):
            break
        kept.pop()
    used = [corners[position] for position in kept]
    area = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(used, [*used[1:], used[0]], strict=True))
    if area < 0:
        kept.reverse()
        return [*kept[1:], kept[0]]
    return kept


def _is_square(before: tuple[float, float], corner: tuple[float, float], after: tuple[float, float]) -> bool:
    """Whether an outline has a right angle at a corner, within 1 degree."""
    size = math.dist(before, corner) * math.dist(corner, after)
    along = (corner[0] - before[0]) * (after[0] - corner[0]) + (corner[1] - before[1]) * (after[1] - corner[1])
    return size > 0 and abs(along) / size < 0.0175
