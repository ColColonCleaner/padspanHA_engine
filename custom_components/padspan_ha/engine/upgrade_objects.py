# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the entities' markers, the scanners and the pinned beacons become objects (docs/07_UPGRADE.md, 7.7).

The pre-engine version kept a thing's place on the flat map, and its form in the 3D house and in the settings. Here one
object has both.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .upgrade_devices import is_scanner_beacon
from .upgrade_furniture import Piece, add_color, add_object
from .upgrade_house import FABRIC, HOUSE3D
from .upgrade_readers import as_dict, as_list, as_number, dict_of
from .upgrade_run import Outline, Run

SETTINGS = "padspan_ha.settings"
# What the flat map stored for a marker that nobody changed.
USUAL_SHAPES, USUAL_COLOR, USUAL_MARGIN_M = ("", "auto", "hex"), "#fbbf24", 0.15
# The type in the 3D house that is the same thing as a shape on the flat map.
SAME_TYPE = {
    "hex": "fixture",
    "circle": "pot",
    "bar": "strip",
    "line": "track",
    "square": "tube",
    "triangle": "spot",
    "diamond": "led",
    "perimeter": "cove",
}
# A marker smaller than this had no size in the 3D house.
SMALLEST_SIZE_M = 0.3
# The usual place of each type of light: this far below the ceiling, or this far above the floor.
BELOW_CEILING_M = {
    "pot": 0.012,
    "pot_ring": 0.012,
    "fixture": 0.0,
    "spot": 0.02,
    "tube": 0.03,
    "cove": 0.012,
    "track": 0.08,
    "strip": 0.12,
    "perimeter": 0.12,
    "fan": 0.36,
    "chandelier": 0.55,
    "pendant": 0.6,
}
ABOVE_FLOOR_M = {
    "string": 2.3,
    "valance": 2.1,
    "vanity": 2.0,
    "sconce": 1.7,
    "panel": 1.5,
    "undercab": 1.4,
    "led": 1.35,
    "tv": 1.2,
    "accent": 0.9,
    "lamp": 0.75,
    "kick": 0.1,
}
# The usual place above the floor for a sensor, by its device class.
SENSOR_M = {
    "motion": 2.2,
    "occupancy": 2.2,
    "moisture": 0.02,
    "aqi": 1.2,
}
LIGHT_BELOW_CEILING_M, OTHER_SENSOR_M, LOCK_M, SCANNER_M, BEACON_M = 0.25, 1.5, 1.0, 2.4, 1.0
# A marker this close to the furniture that shows its entity is the same thing.
SAME_THING_M = 1.0
MOST_POINTS = 64
SHINE_DIRECTIONS = ("up", "down", "room", "wall")

Point = tuple[float, float, float]


def create(run: Run) -> None:
    fabric, house3d = run.stores.data("fabric"), run.stores.data("house3d")
    markers, lights = as_dict(fabric, "light_positions_m"), as_dict(house3d, "lights")
    shapes, looks = as_dict(run.stores.data("settings"), "light_shapes"), as_dict(house3d, "devices")
    heights = [key for key, look in looks.items() if "recipe" not in dict_of(look)]
    for entity in dict.fromkeys((*markers, *lights, *shapes, *heights)):
        _add_entity(run, entity, as_dict(markers, entity), as_dict(lights, entity), shapes.get(entity))
    for key, scanner_id in run.scanners.items():
        record = as_dict(as_dict(fabric, "scanner_positions_m"), key)
        place = _place(run, FABRIC, "scanner", key, record, as_number(record.get("z_m")), SCANNER_M)
        _add_tracked(run, as_dict(looks, key), place, scanner_id=scanner_id)
    _add_beacons(run, looks)


# -- the places ------------------------------------------------------------------------------------------------------------


def _place(
    run: Run, store: str, record_type: str, key: str, record: Mapping[str, Any], height: float | None, usual: float
) -> dict[str, Any]:
    """The columns for a place on a floor. Empty: nobody placed the thing."""
    x, y = as_number(record.get("x_m")), as_number(record.get("y_m"))
    if x is None or y is None:
        return {}
    floor = run.house.floor_key(record.get("floor_id"))
    if floor is None:
        run.notes.add(store, record_type, "thing_on_no_floor", key, old_value=record.get("floor_id"))
        return {}
    return {
        "floor_id": run.house.floors[floor],
        "placed_x_m": x,
        "placed_y_m": y,
        "placed_z_m": usual if height is None else height,
        "placed_z_is_provisional": int(height is None),
    }


def _ceiling_m(run: Run, stored_floor: Any) -> float:
    floor = run.house.floor_key(stored_floor)
    found = run.db.execute("SELECT height_m FROM floor WHERE id = ?", (run.house.floors.get(floor or ""),)).fetchone()
    return float(found[0]) if found else 0.0


def _usual_height(run: Run, entity: str, form_type: str | None, ceiling: float) -> float:
    """The height at which the old 3D house showed an entity with no height of its own."""
    domain, device_class = entity.partition(".")[0], run.facts.entity_classes.get(entity, "")
    if form_type in ABOVE_FLOOR_M:
        return ABOVE_FLOOR_M[form_type]
    if form_type in BELOW_CEILING_M:
        return ceiling - BELOW_CEILING_M[form_type]
    if domain == "fan":
        return ceiling - BELOW_CEILING_M["fan"]
    if domain == "lock":
        return LOCK_M
    if domain in ("sensor", "binary_sensor"):
        return ceiling if device_class == "smoke" else SENSOR_M.get(device_class, OTHER_SENSOR_M)
    return ceiling - LIGHT_BELOW_CEILING_M


def _stored_height(run: Run, entity: str, *, is_placed: bool) -> float | None:
    """The height that a person gave. The map's own one counts first, and there None means that a person chose the usual height."""
    fabric, house3d = run.stores.data("fabric"), run.stores.data("house3d")
    heights = as_dict(fabric, "light_heights_m")
    if entity in heights:
        return as_number(heights[entity])
    if is_placed and entity in as_list(fabric, "light_heights_gone"):
        return None
    found = [as_number(as_dict(as_dict(house3d, part), entity).get("z_m")) for part in ("lights", "devices")]
    return next((height for height in found if height is not None), None)


# -- the entities ----------------------------------------------------------------------------------------------------------


def _add_entity(run: Run, entity: str, marker: Mapping[str, Any], stored: Mapping[str, Any], shape: Any) -> None:
    form_type = _form_type(run, entity, marker, stored, shape)
    ceiling = _ceiling_m(run, marker.get("floor_id"))
    height = _stored_height(run, entity, is_placed=bool(marker))
    place = _place(run, FABRIC, "marker", entity, marker, height, _usual_height(run, entity, form_type, ceiling))
    line = _line(run, entity, place, marker, as_dict(stored, "run"), form_type)
    # A line on a piece of furniture can be on another floor than the marker.
    if line is not None and place.get("floor_id") != line.floor_id:
        place = line.place
    furniture = _own_furniture(run, entity, place) if line is None else None
    entity_id = run.entity(entity)
    if entity_id is None or furniture is not None or not (place or form_type):
        reason = "marker_is_its_furniture" if furniture is not None else "height_with_no_place"
        reason = "entity_id_not_readable" if entity_id is None else reason
        if furniture is not None or entity_id is None or height is not None:
            store = FABRIC if marker else HOUSE3D if stored or height is not None else SETTINGS
            run.notes.add(store, "marker", reason, entity, old_value=height)
        return
    # A line has the size of its points, and no size or rotation of its own.
    size = _size(marker) if place and line is None else {}
    attached_to = line.attached_to if line is not None else None
    object_id = run.add(
        "house_object", entity_id=entity_id, form_type=form_type, attached_to=attached_to, **place, **size
    )
    if str(marker.get("color") or USUAL_COLOR).lower() != USUAL_COLOR:
        add_color(run, object_id, 0, marker["color"])
    if line is not None:
        line.add(run, object_id, place)


def _form_type(run: Run, entity: str, marker: Mapping[str, Any], stored: Mapping[str, Any], chosen: Any) -> str | None:
    """The type of an entity's object. The one from the 3D house counts first, then the shape in the settings, and then the
    marker's own shape."""
    shape = str(chosen or "") if str(chosen or "") != "auto" else ""
    if not shape and str(marker.get("shape") or "") not in USUAL_SHAPES:
        shape = str(marker["shape"])
    kind = str(stored.get("kind") or "")
    kind, shape = (word if re.fullmatch(r"[a-z][a-z0-9_]*", word) else "" for word in (kind, shape))
    if kind and shape and kind not in (shape, SAME_TYPE.get(shape)):
        run.notes.add(SETTINGS, "light_shapes", "marker_had_another_type", entity, old_value=shape, new_value=kind)
    return kind or {"hex": "hexagon"}.get(shape, shape) or None


def _size(marker: Mapping[str, Any]) -> dict[str, Any]:
    """The size and the rotation on the floor. The flat map drew the house at a slant and stored both as on that picture, so
    its two directions become two directions on the floor here."""
    angle = math.radians(as_number(marker.get("rotation")) or 0.0)
    width, height = ((as_number(marker.get(part)) or 0.0) / 100 for part in ("width_cm", "height_cm"))
    along, across = _on_floor(math.cos(angle), math.sin(angle)), _on_floor(-math.sin(angle), math.cos(angle))
    if max(width, height) < SMALLEST_SIZE_M:
        return {"placed_rotation_degrees": _direction(along) if angle else 0.0}
    sides = sorted(((math.hypot(*along) * width, along), (math.hypot(*across) * height, across)), reverse=True)
    return {
        "width_m": sides[0][0],
        "depth_m": sides[1][0] or None,
        "placed_rotation_degrees": _direction(sides[0][1]),
    }


def _on_floor(x: float, y: float) -> tuple[float, float]:
    """A direction on the floor for one on the picture, which showed the floor at 30 degrees."""
    half = x / (2 * math.cos(math.pi / 6))
    return half + y, y - half


def _direction(vector: tuple[float, float]) -> float:
    return math.degrees(math.atan2(vector[1], vector[0])) % 360


def _own_furniture(run: Run, entity: str, place: Mapping[str, Any]) -> Piece | None:
    """The furniture that shows the entity, when the marker is beside it or when the entity has no marker."""
    for piece in run.pieces.values():
        if piece.entity == entity:
            if not place:
                return piece
            distance = math.dist((piece.x_m, piece.y_m), (place["placed_x_m"], place["placed_y_m"]))
            if run.house.floors[piece.floor] == place["floor_id"] and distance <= SAME_THING_M:
                return piece
    return None


# -- the lines of lights ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Line:
    """A strip or a string of lights: its points on the floor, how it shines, and the furniture that it is on."""

    floor_id: int
    points: list[Point]
    values: dict[str, Any]
    wires: list[Any] = field(default_factory=list)
    attached_to: int | None = None

    @property
    def place(self) -> dict[str, Any]:
        x, y, z = self.points[0]
        return {"floor_id": self.floor_id, "placed_x_m": x, "placed_y_m": y, "placed_z_m": z}

    def add(self, run: Run, object_id: int, place: Mapping[str, Any]) -> None:
        """Creates the rows. Each point counts from the object's place."""
        run.add("house_object_strip", house_object_id=object_id, **self.values)
        for position, (x, y, z) in enumerate(self.points):
            run.add(
                "house_object_strip_point",
                house_object_id=object_id,
                line_position=position,
                object_x_m=x - place["placed_x_m"],
                object_y_m=y - place["placed_y_m"],
                object_z_m=z - place["placed_z_m"],
                wire_to_next_point=int(position in self.wires),
            )


def _line(
    run: Run,
    entity: str,
    place: Mapping[str, Any],
    marker: Mapping[str, Any],
    stored: Mapping[str, Any],
    form_type: str | None,
) -> Line | None:
    """The line of an entity: the one that a person laid in the 3D house, or the one round the marker's room."""
    if not stored:
        return _line_round_room(run, place, marker) if form_type == "perimeter" and place else None
    piece = run.pieces.get(str(stored.get("piece")))
    points = _points(as_list(stored, "pts"))
    floor_id = run.house.floors[piece.floor] if piece is not None else place.get("floor_id")
    is_readable = 2 <= len(points) <= MOST_POINTS and stored.get("face") in SHINE_DIRECTIONS
    if not is_readable or floor_id is None or (stored.get("piece") and piece is None):
        run.notes.add(HOUSE3D, "light", "strip_not_readable", entity)
        return None
    sag, spacing = as_number(stored.get("sag_m")), as_number(stored.get("spacing_m"))
    values = {
        "shine_direction": stored["face"],
        "closed_loop": int(stored.get("loop") is True),
        "sag_m": None if sag is None else min(max(sag, 0.0), 1.5),
        "spacing_m": None if spacing is None else min(max(spacing, 0.15), 2.0),
    }
    wires = as_list(stored, "gaps")
    if piece is None:
        return Line(floor_id, points, values, wires)
    return Line(floor_id, [piece.place(*point) for point in points], values, wires, piece.object_id)


def _points(stored: list[Any]) -> list[Point]:
    """The points of a line. One that nothing can read makes the whole list empty."""
    found = []
    for point in stored:
        numbers = [number for number in map(as_number, point) if number is not None] if isinstance(point, list) else []
        if len(numbers) != 3:
            return []
        found.append((numbers[0], numbers[1], numbers[2]))
    return found


def _line_round_room(run: Run, place: Mapping[str, Any], marker: Mapping[str, Any]) -> Line | None:
    """The line along the walls around the marker. None: the marker is in no room."""
    x, y = place["placed_x_m"], place["placed_y_m"]
    floors = run.house.floors
    rooms = [o for o in run.house.outlines.values() if floors[o.floor] == place["floor_id"] and o.contains(x, y)]
    if not rooms:
        return None
    margin = as_number(marker.get("margin_cm"))
    corners = _inset(_corners(rooms[0]), USUAL_MARGIN_M if margin is None else max(margin, 0.0) / 100)
    if not 3 <= len(corners) <= MOST_POINTS:
        return None
    points = [(corner_x, corner_y, place["placed_z_m"]) for corner_x, corner_y in corners]
    return Line(place["floor_id"], points, {"shine_direction": "up", "closed_loop": 1})


def _corners(outline: Outline) -> list[tuple[float, float]]:
    """The corners of a room. A round room has 32 places on its circle."""
    if outline.shape != "circle":
        return outline.corners
    (x, y), radius = outline.corners[0], math.dist(*outline.corners)
    turns = [2 * math.pi * number / 32 for number in range(32)]
    return [(x + radius * math.cos(turn), y + radius * math.sin(turn)) for turn in turns]


def _inset(corners: list[tuple[float, float]], margin: float) -> list[tuple[float, float]]:
    """An outline moved inwards, with each side parallel to the old one. A room too narrow for the margin gets less."""
    if len(corners) < 3:
        return []
    xs, ys = zip(*corners, strict=True)
    margin = min(margin, min(max(xs) - min(xs), max(ys) - min(ys)) / 2 * 0.85)
    ends = list(zip(corners, [*corners[1:], corners[0]], strict=True))
    side = 1 if sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in ends) > 0 else -1
    normals = []
    for (x0, y0), (x1, y1) in ends:
        length = math.dist((x0, y0), (x1, y1)) or 1.0
        normals.append((-(y1 - y0) / length * side, (x1 - x0) / length * side))
    found = []
    for number, (x, y) in enumerate(corners):
        before, after = normals[number - 1], normals[number]
        share = 1 + before[0] * after[0] + before[1] * after[1]
        # At a very sharp corner, the two sides meet far away, so only one of them counts.
        move = (before[0] + after[0], before[1] + after[1]) if share > 0.05 else after
        part = margin / share if share > 0.05 else margin
        found.append((x + move[0] * part, y + move[1] * part))
    return found


# -- the scanners and the beacons ------------------------------------------------------------------------------------------


def _add_tracked(run: Run, look: Mapping[str, Any], place: Mapping[str, Any], **represents: Any) -> None:
    """The object of a scanner or a beacon, with its place and the look that a person gave it."""
    recipe = as_dict(look, "recipe")
    if recipe:
        add_object(run, recipe, look, **represents, **place)
    elif place:
        run.add("house_object", **represents, **place)


def _add_beacons(run: Run, looks: Mapping[str, Any]) -> None:
    """The object of each pinned beacon, and of each beacon with a look. The beacon that a scanner sends has the scanner's
    place."""
    fabric = run.stores.data("fabric")
    pinned, heights = as_dict(fabric, "beacon_positions_m"), as_dict(fabric, "beacon_heights_m")
    places: dict[int, dict[str, Any]] = {}
    for key in pinned:
        device_id = run.device(key)
        if device_id is None or is_scanner_beacon(key):
            continue
        if device_id in places:
            run.notes.add(FABRIC, "beacon", "device_has_another_place", key, name=run.name_of(device_id))
            continue
        height = as_number(heights.get(key))
        places[device_id] = _place(run, FABRIC, "beacon", key, as_dict(pinned, key), height, BEACON_M)
    forms = {run.device(key): dict_of(look) for key, look in looks.items() if key not in run.scanners}
    for device_id in dict.fromkeys((*places, *forms)):
        if device_id is not None:
            _add_tracked(run, forms.get(device_id, {}), places.get(device_id, {}), device_id=device_id)
