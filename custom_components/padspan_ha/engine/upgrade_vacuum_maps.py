# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How each vacuum's maps and their line-ups are upgraded (docs/07_UPGRADE.md, 7.8.1).

The old link leads from the vacuum's own units to meters in the house, by six numbers. Here a map has the vacuum's own axes
in meters, and its placement is only a place and a rotation. A link also holds the link that it replaced, and the records
from that time name the earlier one. So each earlier link becomes a line-up too.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from . import upgrade_floorplans
from .upgrade_readers import as_dict, as_list, as_number, time_ms
from .upgrade_run import Run

# A line-up is not only a rotation when a number differs from one by more than this part.
SMALL_DIFFERENCE = 0.01
# A map's image has no shear. Above this, somebody gave the image another shape in the house.
SMALL_SHEAR_DEGREES = 0.01


@dataclass(frozen=True, slots=True)
class LineUp:
    """One line-up of a vacuum's map: the map, and how its places become places in the house."""

    floor: str
    origin_x_m: float
    origin_y_m: float
    rotation_degrees: float
    # -1 where the vacuum's own y axis goes up. The y axis of each map here goes down.
    y_side: int
    # Valetudo counts a heading from north, and every other source from the vacuum's own x axis.
    is_valetudos: bool
    # When the line-up started, and the old key of its floorplan. Without a key, nothing says for how long it counted.
    placed_ms: int
    floorplan: str
    map_id: int = 0
    is_present: bool = False

    def place_on_map(self, x: float, y: float) -> tuple[float, float]:
        """The place on the map for a place in the house."""
        angle = math.radians(self.rotation_degrees)
        x, y = x - self.origin_x_m, y - self.origin_y_m
        return x * math.cos(angle) + y * math.sin(angle), y * math.cos(angle) - x * math.sin(angle)

    def heading_on_map(self, heading: float) -> float:
        """The heading on the map, from its x axis to its y axis, for a heading in the vacuum's own axes."""
        return self.y_side * (heading - 90 if self.is_valetudos else heading) % 360


def line_up_hash(numbers: Any) -> str:
    """The text with which an old record names the line-up that gave its places."""
    return hashlib.sha1(json.dumps(numbers, sort_keys=True).encode(), usedforsecurity=False).hexdigest()[:8]


def present_map(line_ups: Mapping[str, LineUp]) -> int | None:
    return next((line_up.map_id for line_up in line_ups.values() if line_up.is_present), None)


def line_up_at(line_ups: Mapping[str, LineUp], at_ms: int, floorplan: str | None = None) -> LineUp | None:
    """The line-up that counted at a time, for a record that names none. A record can also name the floorplan."""
    for line_up in line_ups.values():
        if at_ms >= line_up.placed_ms:
            return line_up if line_up.floorplan and floorplan in (None, line_up.floorplan) else None
    return None


def create(run: Run, store: str, vacuum_id: int, link: Mapping[str, Any]) -> dict[str, LineUp]:
    """Creates the maps of one vacuum with their placements and their floorplans. Gives each line-up by its hash."""
    found: dict[str, LineUp] = {}
    maps: dict[str, int] = {}
    is_present = True
    while link:
        name, has_old_image = str(link.get("robot_map_id") or ""), bool(as_dict(link, "before_anchor"))
        line_up = _line_up(run, store, link)
        if line_up is not None:
            # Two line-ups of one map are two placements of it, and only the newer one counts.
            map_id = maps.get(name) or _add_map(run, vacuum_id, link, line_up, is_present=is_present)
            if name:
                maps[name] = map_id
            line_up = replace(line_up, map_id=map_id, is_present=is_present)
            found.setdefault(line_up_hash(link["to_m"]), line_up)
            # After the vacuum drew a new map, the image still shows the old one.
            if not has_old_image:
                _add_floorplan(run, line_up, str(link.get("map_id")))
        if has_old_image:
            # The old map had other axes, whatever its id is.
            maps = {}
        link, is_present = _earlier(link), False
    return found


def _earlier(link: Mapping[str, Any]) -> dict[str, Any]:
    """The link that this one replaced. When the dock gave a new map its place, the store kept only what changed."""
    if before := as_dict(link, "before_anchor"):
        return dict(link) | {"anchored": None, "before_anchor": None, "was_replaced": True} | before
    return as_dict(as_dict(link, "auto_linked"), "before")


def _line_up(run: Run, store: str, link: Mapping[str, Any]) -> LineUp | None:
    key = str(link.get("map_id") or "")
    numbers = [number for number in map(as_number, as_list(link, "to_m")) if number is not None]
    floor = run.house.floor_key(link.get("floor_id"))
    determinant = numbers[0] * numbers[4] - numbers[1] * numbers[3] if len(numbers) == 6 else 0.0
    if abs(determinant) < 1e-12 or floor is None:
        run.notes.add(store, "vacuum_map", "line_up_not_readable", key)
        return None
    a, b, origin_x, d, e, origin_y = numbers
    side = 1 if determinant > 0 else -1
    if max(abs(b * side + d), abs(e * side - a)) > SMALL_DIFFERENCE * math.hypot(a, d):
        run.notes.add(store, "vacuum_map", "line_up_changed_the_shape", key)
    at = (as_dict(link, "anchored") or as_dict(link, "auto_linked")).get("at")
    placed_ms = time_ms(at) or time_ms(_plan(run, key).get("created")) or run.now_ms
    # The vacuum can have drawn several new maps with one floorplan, and the store has only the one before the last.
    floorplan = "" if link.get("was_replaced") else key
    is_valetudos = link.get("format") == "valetudo"
    rotation = math.degrees(math.atan2(d, a))
    return LineUp(floor, origin_x, origin_y, rotation, side, is_valetudos, placed_ms, floorplan)


def _add_map(run: Run, vacuum_id: int, link: Mapping[str, Any], line_up: LineUp, *, is_present: bool) -> int:
    """The row of a map, and its placement."""
    by_dock, by_fit = as_dict(link, "anchored"), as_dict(link, "auto_linked")
    backup_id, backed_up_ms = _backup(run, link)
    map_id = run.add(
        "vacuum_map",
        at_ms=line_up.placed_ms,
        vacuum_id=vacuum_id,
        manufacturer_map_id=str(link.get("robot_map_id") or "") or None,
        manufacturer_backup_id=backup_id,
        backed_up_ms=backed_up_ms,
        retired_ms=None if is_present else run.now_ms,
    )
    score, inside = as_number(by_fit.get("score")), as_number(by_fit.get("inside"))
    has_fit = score is not None and inside is not None
    run.add(
        "vacuum_map_placement",
        at_ms=line_up.placed_ms,
        vacuum_map_id=map_id,
        floor_id=run.house.floors[line_up.floor],
        placed_origin_x_m=line_up.origin_x_m,
        placed_origin_y_m=line_up.origin_y_m,
        placed_origin_z_m=_surface_m(run, line_up.floor, as_dict(link, "dock")),
        placed_rotation_degrees=line_up.rotation_degrees,
        line_up_method="dock" if by_dock else "fit" if by_fit else "user",
        fit_fraction=min(max(score or 0.0, 0.0), 1.0) if has_fit else None,
        floor_in_rooms_fraction=min(max(inside or 0.0, 0.0), 1.0) if has_fit else None,
        placed_ms=line_up.placed_ms,
    )
    return map_id


def _backup(run: Run, link: Mapping[str, Any]) -> tuple[str | None, int | None]:
    """The backup that the vacuum keeps, with its time in the home's time zone. Without a number, nothing can order it."""
    backup = as_dict(link, "backup")
    index = "" if backup.get("index") is None else str(backup["index"])
    if not index or str(backup.get("map_id")) != str(link.get("robot_map_id")):
        return None, None
    try:
        time = datetime.strptime(str(backup.get("at")), "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(run.facts.time_zone))
    except ValueError:
        return None, None
    return index, round(time.timestamp() * 1000)


def _surface_m(run: Run, floor: str, dock: Mapping[str, Any]) -> float:
    """The z on which the vacuum drives: where the room with its dock has its bottom."""
    x, y = as_number(dock.get("x_m")), as_number(dock.get("y_m"))
    if x is None or y is None:
        return 0.0
    rooms = (room for room in run.house.outlines.values() if room.floor == floor and room.contains(x, y))
    return next((room.bottom_z_m for room in rooms if room.bottom_z_m is not None), 0.0)


def _plan(run: Run, key: str) -> dict[str, Any]:
    return next((plan for plan in upgrade_floorplans.plans_of(run) if str(plan["id"]) == key), {})


def _add_floorplan(run: Run, line_up: LineUp, key: str) -> None:
    """The floorplan with the map's image, which has its place from the map. A floorplan that a person moved to another
    floor or gave another shape stays one of its own. So does a second image of one map."""
    plan, placement = _plan(run, key), run.house.placements.get(key)
    if not plan or placement is None or key in run.house.floorplans:
        return
    if (
        placement.is_provisional
        or placement.floor != line_up.floor
        or abs(placement.shear_degrees) > SMALL_SHEAR_DEGREES
    ):
        return
    if run.db.execute("SELECT 1 FROM floorplan_vacuum_map WHERE vacuum_map_id = ?", (line_up.map_id,)).fetchone():
        return
    floorplan_id = run.house.floorplans[key] = upgrade_floorplans.add_vacuum_map(run, plan, placement)
    x, y = line_up.place_on_map(placement.origin_x_m, placement.origin_y_m)
    run.add(
        "floorplan_vacuum_map",
        at_ms=time_ms(plan.get("created")),
        floorplan_id=floorplan_id,
        vacuum_map_id=line_up.map_id,
        map_origin_x_m=x,
        map_origin_y_m=y,
        map_width_m=placement.width_m,
        map_depth_m=placement.depth_m,
        map_rotation_degrees=(placement.rotation_degrees - line_up.rotation_degrees + 180) % 360 - 180,
    )
