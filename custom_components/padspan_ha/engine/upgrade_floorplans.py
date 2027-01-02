# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the floorplans, their images and their known lengths are upgraded (docs/07_UPGRADE.md, 7.5.2).

The pre-engine version kept each floorplan in the store `maps`, its placement in the store `model`, and its image as a file.
It also kept the outlines that a person drew on a floorplan, as places on the image. A room can have only such an outline,
so the part for the rooms asks this module first where each floorplan is.
"""

from __future__ import annotations

import math
import re
import zlib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .upgrade_readers import as_dict, as_list, as_number, as_points, as_size, as_word, time_ms
from .upgrade_run import Placement, Run

MAPS = "padspan_ha.maps"
# The images are in the first folder. In a home that never ran the version 0.38.143 or a later one, they are in the second.
IMAGE_FOLDERS = ("padspan_ha/maps", "www/padspan_ha/maps")
PNG = b"\x89PNG\r\n\x1a\n"
LARGEST_IMAGE_BYTES = 20 * 1024 * 1024
# The longer side of a blank floor's sheet has 1600 pixels at most, with 4 bytes for each.
BLANK_SHEET_BYTES = 1600 * (1600 * 4 + 1) + 1
DRAWING_FILES = ("easy_floorplan", "dxf", "floorplanner")
UNNAMED = "Untitled Map"
# The width of a floorplan that nobody measured, on a floor with no rooms.
USUAL_WIDTH_M = 12.0
# Two outlines of one room differ when a corner is farther away than this.
SAME_OUTLINE_M = 0.1
Box = tuple[float, float, float, float]
Point = tuple[float, float]
Drawings = dict[str, dict[str, dict[str, Any]]]


def find_placements(run: Run, drawn: Drawings) -> None:
    """Finds where each floorplan is, before the rooms have rows. One that nobody placed gets a guess over the rooms."""
    records = as_dict(run.stores.data("model"), "map_transforms")
    for plan in plans_of(run):
        key, floor = str(plan["id"]), run.house.floor_key(plan.get("floor_id"))
        if floor is None:
            run.notes.add(MAPS, "floorplan", "floorplan_on_no_floor", key, name=_name(plan), old_value=plan["floor_id"])
        placement = stored_placement(as_dict(records, key), floor)
        run.house.placements[key] = placement or _guessed_placement(plan, floor, drawn)
        for room in as_dict(as_dict(plan, "starter"), "rooms"):
            run.house.starter_boxes[room] = as_points(as_dict(as_dict(plan, "starter"), "rooms"), room)


def traced_drawings(run: Run, drawn: Drawings) -> Drawings:
    """The outlines that only a floorplan has, as the store `fabric` holds an outline. Where the house has an outline for a
    room already, the house's counts, and a note names the other one when it differs."""
    found: Drawings = {}
    plans = sorted(
        plans_of(run),
        key=lambda plan: (
            run.house.placements[str(plan["id"])].is_provisional,
            str(plan.get("created") or ""),
            str(plan["id"]),
        ),
    )
    for plan in plans:
        placement = run.house.placements[str(plan["id"])]
        for room, trace in as_dict(plan, "room_bounds").items():
            drawing = _in_meters(trace, placement) if isinstance(trace, dict) else None
            reason = None
            if drawing is None:
                reason = "outline_not_readable"
            elif placement.floor is None:
                reason = "outline_on_no_floor"
            elif room not in drawn and room not in found:
                found[room] = {placement.floor: drawing}
            elif not placement.is_provisional:
                others = (drawn.get(room) or found[room]).get(placement.floor)
                if others is None or _differ(drawing, others):
                    reason = "outline_on_the_floorplan_differs"
            if reason:
                run.notes.add(MAPS, "room_outline", reason, str(plan["id"]), name=room, old_value=_name(plan))
    return found


def create(run: Run) -> None:
    """Creates the floorplans with their images and their known lengths."""
    settings, records = run.stores.data("settings"), as_dict(run.stores.data("model"), "map_transforms")
    hidden = {str(key) for key in as_list(settings, "hidden_map_ids")}
    moved = as_dict(run.stores.data("model"), "plans_moved_from")
    for plan in plans_of(run):
        key = str(plan["id"])
        if key in moved:
            # The old version still offers to move the rooms and the things on this floorplan too.
            run.notes.add("padspan_ha.model", "floorplan", "floorplan_moved_without_its_things", key, name=_name(plan))
        # The image of a vacuum's map has its place from that map, and the part for the vacuums created its row.
        if key in run.house.floorplans:
            continue
        placement, content = run.house.placements[key], _image_content(run, plan)
        floorplan_type = _floorplan_type(plan, content)
        lengths = as_list(as_dict(records, key), "reference_measurements")
        is_blank = floorplan_type in ("blank", "starter_house")
        run.house.floorplans[key] = floorplan_id = run.add(
            "floorplan",
            at_ms=time_ms(plan.get("created")),
            floor_id=run.house.floors.get(placement.floor or ""),
            name=_name(plan),
            floorplan_type=floorplan_type,
            hidden=int(key in hidden),
            placed_origin_x_m=placement.origin_x_m,
            placed_origin_y_m=placement.origin_y_m,
            placed_width_m=placement.width_m,
            placed_depth_m=placement.depth_m,
            placed_rotation_degrees=placement.rotation_degrees,
            placed_shear_degrees=placement.shear_degrees,
            placement_is_provisional=int(placement.is_provisional),
            scale_confirmed=int(plan.get("size_note_hidden") is True and not placement.is_provisional),
            floorplan_image_id=None if is_blank else _add_image(run, plan, placement, content),
        )
        if not is_blank and not placement.is_provisional:
            _add_known_lengths(run, plan, floorplan_id, lengths)
            if lengths and placement.floor is not None:
                floor_id = run.house.floors[placement.floor]
                run.db.execute("UPDATE floor SET line_up_is_provisional = 0 WHERE id = ?", (floor_id,))


def add_vacuum_map(run: Run, plan: Mapping[str, Any], placement: Placement) -> int:
    """The row of a floorplan that shows a vacuum's map, with its image and no place of its own."""
    hidden = {str(key) for key in as_list(run.stores.data("settings"), "hidden_map_ids")}
    return run.add(
        "floorplan",
        at_ms=time_ms(plan.get("created")),
        name=_name(plan),
        floorplan_type="vacuum_map",
        hidden=int(str(plan["id"]) in hidden),
        placement_is_provisional=0,
        floorplan_image_id=_add_image(run, plan, placement, _image_content(run, plan)),
    )


def plans_of(run: Run) -> list[dict[str, Any]]:
    return [plan for plan in as_list(run.stores.data("maps"), "maps") if isinstance(plan, dict) and plan.get("id")]


def _name(plan: Mapping[str, Any]) -> str | None:
    """The name that a person gave. The old version filled in one where a person gave none."""
    name = as_word(plan.get("name")).strip()
    return name if name and name != UNNAMED else None


def _floorplan_type(plan: Mapping[str, Any], content: bytes | None) -> str:
    kind = plan.get("kind")
    # A blank floor kept its mark when a person put an image into it.
    if kind == "blank" and (content is None or _is_blank_sheet(content)):
        return "starter_house" if as_dict(plan, "starter") else "blank"
    if kind == "scan":
        return "drawing_file" if as_dict(plan, "scan").get("source") in DRAWING_FILES else "scan"
    return "sketch" if kind == "sketch" else "scale_drawing"


# -- the placement --------------------------------------------------------------------------------------------------------


def stored_placement(record: Mapping[str, Any], floor: str | None) -> Placement | None:
    """The placement in the store, or None where it gives the image no area."""
    origin_x, origin_y = as_number(record.get("origin_x_m")), as_number(record.get("origin_y_m"))
    width, depth = as_number(record.get("scale_x_m")), as_number(record.get("scale_y_m"))
    rotation = math.degrees(as_number(record.get("rotation_rad")) or 0)
    shear = math.degrees(as_number(record.get("shear_rad")) or 0)
    if origin_x is None or origin_y is None or not width or not depth or abs(math.cos(math.radians(shear))) < 0.001:
        return None
    # A negative length is the same length in the other direction. The shear keeps the other axis where it was.
    if width < 0:
        rotation, shear = rotation + 180, shear - 180
    if depth < 0:
        shear += 180
    return Placement(floor, origin_x, origin_y, abs(width), abs(depth), rotation % 360, (shear + 90) % 360 - 90, False)


def _guessed_placement(plan: Mapping[str, Any], floor: str | None, drawn: Drawings) -> Placement:
    """A placement for a floorplan that nobody placed: its rooms over the same rooms in the house, or the whole image over
    all rooms on its floor."""
    image = as_dict(plan, "image")
    width, height = as_size(image.get("width")) or 1000, as_size(image.get("height")) or 1000
    pixels = Placement(floor, 0, 0, width, height, 0, 0, True)
    traces = as_dict(plan, "room_bounds")
    traced = _boxes({room: _in_meters(trace, pixels) for room, trace in traces.items() if isinstance(trace, dict)})
    rooms = _boxes({room: drawings.get(floor or "") for room, drawings in drawn.items()})
    both = [room for room in traced if room in rooms]
    scale, here, there = USUAL_WIDTH_M / width, (0.0, 0.0), (0.0, 0.0)
    if both:
        on_image, in_house = _around([traced[room] for room in both]), _around([rooms[room] for room in both])
        scale = math.sqrt(_area(in_house) / _area(on_image))
        here, there = _middle(on_image), _middle(in_house)
    elif rooms:
        in_house = _around(list(rooms.values()))
        scale = max((in_house[2] - in_house[0]) / width, (in_house[3] - in_house[1]) / height)
        here, there = (width / 2, height / 2), _middle(in_house)
    origin_x, origin_y = there[0] - here[0] * scale, there[1] - here[1] * scale
    return Placement(floor, origin_x, origin_y, width * scale, height * scale, 0, 0, True)


def _boxes(drawings: Mapping[str, Any]) -> dict[str, Box]:
    """The smallest box around each outline that has an area."""
    found = {}
    for room, drawing in drawings.items():
        if not isinstance(drawing, dict):
            continue
        corners = as_points(drawing, "points_m")
        x, y, radius = (as_number(drawing.get(key)) for key in ("cx_m", "cy_m", "r_m"))
        if x is not None and y is not None and radius is not None:
            corners = [(x - radius, y - radius), (x + radius, y + radius)]
        if corners:
            across, down = [corner[0] for corner in corners], [corner[1] for corner in corners]
            box = (min(across), min(down), max(across), max(down))
            if _area(box) > 0:
                found[room] = box
    return found


def _around(boxes: list[Box]) -> Box:
    return (
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    )


def _area(box: Box) -> float:
    return (box[2] - box[0]) * (box[3] - box[1])


def _middle(box: Box) -> Point:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


# -- the outlines on a floorplan ------------------------------------------------------------------------------------------


def _in_meters(trace: Mapping[str, Any], placement: Placement) -> dict[str, Any] | None:
    """An outline on the image, as an outline in the house. The old version measured the radius of a round one by the middle
    of the image's width and its height."""
    if trace.get("type") == "circle":
        x, y, radius = (as_number(trace.get(key)) for key in ("cx", "cy", "r"))
        if x is None or y is None or radius is None:
            return None
        center_x, center_y = placement.place(x, y)
        return {
            "type": "circle",
            "cx_m": center_x,
            "cy_m": center_y,
            "r_m": radius * (placement.width_m + placement.depth_m) / 2,
        }
    corners = [list(placement.place(x, y)) for x, y in as_points(trace, "points")]
    return {"type": "poly", "points_m": corners} if len(corners) >= 3 else None


def _differ(one: Mapping[str, Any], other: Any) -> bool:
    """Whether two outlines of one room have another form. Each corner needs a corner from the other outline beside it."""
    if not isinstance(other, dict):
        return True
    if one["type"] == "circle":
        return any(abs(one[key] - (as_number(other.get(key)) or 0)) > SAME_OUTLINE_M for key in ("cx_m", "cy_m", "r_m"))
    corners, others = as_points(one, "points_m"), as_points(other, "points_m")
    return any(
        min((math.dist(corner, place) for place in places), default=math.inf) > SAME_OUTLINE_M
        for some, places in ((corners, others), (others, corners))
        for corner in some
    )


# -- the image and the known lengths --------------------------------------------------------------------------------------


def _is_blank_sheet(content: bytes) -> bool:
    """Whether an image is the sheet that the old version painted for a blank floor: white, with a gray line for each meter
    and a dark edge. Each row then starts with the one byte of 0 that a PNG file has there, and no pixel is black."""
    if content[37:41] != b"IDAT":
        return False
    size, height = int.from_bytes(content[33:37], "big"), int.from_bytes(content[20:24], "big")
    try:
        pixels = zlib.decompressobj().decompress(content[41 : 41 + size], BLANK_SHEET_BYTES)
    except zlib.error:
        return False
    return pixels.count(0) == height and not pixels.translate(None, b"\x00\x30\xd8\xff")


def _add_image(run: Run, plan: Mapping[str, Any], placement: Placement, content: bytes | None) -> int:
    """The row of an image. Without its file, the row has only the size, which gives the proportions."""
    image, key = as_dict(plan, "image"), str(plan["id"])
    width, height = as_size(image.get("width")), as_size(image.get("height"))
    reason = "image_file_missing" if content is None else None
    if content is not None and not content.startswith(PNG):
        content, reason = None, "image_is_no_png"
    elif content is not None and len(content) > LARGEST_IMAGE_BYTES:
        content, reason = None, "image_too_large"
    if content is not None:
        width, height = (int.from_bytes(content[start : start + 4], "big") for start in (16, 20))
    if not width or not height:
        width, height = 1000, max(1, round(1000 * placement.depth_m / placement.width_m))
    if reason:
        run.notes.add(MAPS, "floorplan", reason, key, name=_name(plan), old_value=image.get("filename"))
    return run.add("floorplan_image", width_pixels=max(int(width), 1), height_pixels=max(int(height), 1), image=content)


def _image_content(run: Run, plan: Mapping[str, Any]) -> bytes | None:
    """The bytes of a floorplan's image file. A name with a folder in it is no name of an image."""
    name = str(as_dict(plan, "image").get("filename") or "")
    if not name or Path(name).name != name:
        return None
    for folder in IMAGE_FOLDERS:
        path = run.config_dir / folder / name
        if path.is_file():
            return path.read_bytes()
    return None


def _add_known_lengths(run: Run, plan: Mapping[str, Any], floorplan_id: int, lengths: list[Any]) -> None:
    number = 0
    for length in lengths:
        ends = as_points({"ends": [length.get("p1"), length.get("p2")]}, "ends") if isinstance(length, dict) else []
        meters = as_number(length.get("distance_m")) if ends else None
        if len(ends) != 2 or ends[0] == ends[1] or meters is None or meters <= 0:
            run.notes.add(MAPS, "known_length", "known_length_not_readable", str(plan["id"]), name=_name(plan))
            continue
        number += 1
        method = str(length.get("source") or "user")
        run.add(
            "floorplan_known_length",
            at_ms=time_ms(f"{length.get('date')}T00:00:00+00:00"),
            floorplan_id=floorplan_id,
            known_length_number=number,
            first_point_x_fraction=ends[0][0],
            first_point_y_fraction=ends[0][1],
            second_point_x_fraction=ends[1][0],
            second_point_y_fraction=ends[1][1],
            length_m=meters,
            measurement_method=method if re.fullmatch(r"[a-z][a-z0-9_]*", method) else "user",
        )
