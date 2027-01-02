# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the facts from a room scan or a drawing file are upgraded (docs/07_UPGRADE.md, 7.5.2).

The pre-engine version kept them with the floorplan that it drew from the file: each wall end, how many parts it omitted, and
the rooms and the furniture as places on the image. The rooms and the furniture become suggestions.
"""

from __future__ import annotations

import re
from typing import Any, Mapping

from .upgrade_floorplans import MAPS, Point, plans_of
from .upgrade_readers import as_dict, as_list, as_number, as_points
from .upgrade_run import Run

PART_TYPES = {
    "devices": "device",
    "furniture": "furniture",
    "annotations": "annotation",
    "small_shapes": "small_shape",
    "thin_shapes": "thin_shape",
    "curves": "curve",
    "other_designs": "other_design",
    "rooms_over": "extra_room",
    "bad": "unreadable",
}


def create(run: Run) -> None:
    """Creates the facts for each floorplan that came from a file."""
    types = dict(run.db.execute("SELECT id, floorplan_type FROM floorplan"))
    for plan in plans_of(run):
        floorplan_id = run.house.floorplans.get(str(plan["id"]), 0)
        scan, floorplan_type = as_dict(plan, "scan"), types.get(floorplan_id)
        if floorplan_type not in ("scan", "drawing_file"):
            continue
        is_unsure = floorplan_type == "scan" and as_dict(scan, "placed").get("turn_unsure") is True
        run.add(
            "floorplan_file",
            floorplan_id=floorplan_id,
            floorplan_type=floorplan_type,
            quarter_turn_uncertain=int(is_unsure),
        )
        _add_omitted_parts(run, floorplan_id, scan)
        for number, (x, y) in enumerate(as_points(scan, "corners"), 1):
            run.add(
                "floorplan_file_wall_end", floorplan_id=floorplan_id, wall_end_number=number, x_fraction=x, y_fraction=y
            )
        rooms = [room for room in as_list(scan, "rooms") if isinstance(room, dict)]
        _add_rooms(run, plan, floorplan_id, scan, rooms)
        _add_furniture(run, plan, floorplan_id, scan, len(rooms))


def _add_omitted_parts(run: Run, floorplan_id: int, scan: Mapping[str, Any]) -> None:
    counts: dict[str, int] = {}
    for part in as_list(scan, "skipped"):
        count = as_number(part.get("n")) if isinstance(part, dict) else None
        if count is not None and count >= 1:
            part_type = PART_TYPES.get(str(part.get("what")), "other")
            counts[part_type] = counts.get(part_type, 0) + int(count)
    for part_type, count in counts.items():
        run.add("floorplan_file_omitted_part", floorplan_id=floorplan_id, part_type=part_type, part_count=count)


def _add_rooms(
    run: Run, plan: Mapping[str, Any], floorplan_id: int, scan: Mapping[str, Any], rooms: list[dict[str, Any]]
) -> None:
    """A suggestion for each room in the file, with its corners. Its marker is in the middle between them."""
    heights = [height for height in map(as_number, as_list(scan, "heights_m")) if height is not None and height > 0]
    assigned = _assigned_rooms(run, str(plan["id"]), scan, len(rooms))
    for number, room in enumerate(rooms, 1):
        corners = as_points(room, "points")
        name = str(room.get("name") or "").strip() or None
        if len(corners) < 3:
            run.notes.add(MAPS, "suggestion", "room_of_a_file_not_readable", str(plan["id"]), name=name)
            continue
        suggestion_id = run.add(
            "floorplan_suggestion",
            floorplan_id=floorplan_id,
            source_type="file",
            suggestion_number=number,
            suggestion_type="room",
            x_fraction=sum(x for x, _ in corners) / len(corners),
            y_fraction=sum(y for _, y in corners) / len(corners),
            source_name=name,
            height_m=max(heights, default=None),
            room_id=run.house.rooms.get(assigned.get(number - 1, "")),
        )
        for position, (x, y) in enumerate(corners):
            run.add(
                "floorplan_suggestion_point",
                floorplan_suggestion_id=suggestion_id,
                suggestion_type="room",
                line_position=position,
                x_fraction=x,
                y_fraction=y,
            )


def _assigned_rooms(run: Run, key: str, scan: Mapping[str, Any], count: int) -> dict[int, str]:
    """The house's room for each room in the file, where a person said it: at the upload of a file with one room, or in a
    correction."""
    found: dict[int, str] = {}
    if count == 1 and scan.get("room_pick"):
        found[0] = str(scan["room_pick"])
    for correction in as_dict(run.stores.data("model"), "scan_corrections").values():
        if not isinstance(correction, dict):
            continue
        for room in as_list(correction, "rooms") or [correction]:
            if isinstance(room, dict) and room.get("scan_id") == key and room.get("room"):
                position = room.get("j")
                if isinstance(position, int):
                    found[position] = str(room["room"])
                elif count == 1:
                    found[0] = str(room["room"])
    return found


def _add_furniture(
    run: Run, plan: Mapping[str, Any], floorplan_id: int, scan: Mapping[str, Any], room_count: int
) -> None:
    """A suggestion for each piece of furniture in the file. It is numbered after the rooms."""
    for number, piece in enumerate(as_list(scan, "furniture"), room_count + 1):
        piece = piece if isinstance(piece, dict) else {}
        recipe = as_dict(piece, "recipe")
        place: list[Point] = as_points({"at": [piece.get("at")]}, "at")
        width, depth = as_number(recipe.get("width_m")), as_number(recipe.get("depth_m"))
        height, form_type = as_number(recipe.get("height_m")), str(recipe.get("kind") or "")
        name = str(piece.get("label") or "").strip() or None
        if not place or not width or not depth or not re.fullmatch(r"[a-z][a-z0-9_]*", form_type):
            run.notes.add(MAPS, "suggestion", "furniture_of_a_file_not_readable", str(plan["id"]), name=name)
            continue
        run.add(
            "floorplan_suggestion",
            floorplan_id=floorplan_id,
            source_type="file",
            suggestion_number=number,
            suggestion_type="furniture",
            x_fraction=place[0][0],
            y_fraction=place[0][1],
            rotation_degrees=as_number(piece.get("rotation")) or 0,
            source_name=name,
            width_m=width,
            depth_m=depth,
            # A drawing file gives no height, and the old version guessed one.
            height_m=None if piece.get("height_guessed") else height or None,
            form_type=form_type,
        )
