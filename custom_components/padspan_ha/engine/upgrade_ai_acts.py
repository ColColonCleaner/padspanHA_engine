# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The stores before the newest session of each type that a person saved something from (docs/07_UPGRADE.md, 7.5.2).

The pre-engine version could undo one such session of each type. It kept each save in a batch of its own, with a copy of
each record before and after it. This module puts the copies back, and `upgrade_acts.py` creates the act from the result.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping
from typing import Any

from .upgrade_acts import Created, PastAct, copy_of, with_data
from .upgrade_ai_suggestions import PLAN_AI
from .upgrade_readers import as_dict, as_list, as_number, as_points, dict_of, seconds_ms
from .upgrade_run import Run

# The store's parts with batches, each with the part that has their sessions.
BATCHES = {"scale_batches": "scales", "lineup_batches": "lineups", "room_batches": "rooms", "batches": "sessions"}
STORES = ("maps", "model", "fabric", "house3d")
NUMBERS = ("origin_x_m", "origin_y_m", "scale_x_m", "scale_y_m", "rotation_rad", "shear_rad")


def past_acts(run: Run) -> Iterator[PastAct]:
    """One act for each type of session: all saves from the newest one that a person can still undo."""
    for part, sessions in BATCHES.items():
        batches = _standing_batches(run, part)
        if not batches:
            continue
        newest = batches[-1]
        session = newest.get("session")
        data, created = copy_of(run.stores, STORES), Created()
        for batch in reversed(batches):
            if batch is newest or (session and batch.get("session") == session):
                _take_back(run, data, created, part, batch)
        yield PastAct(
            "floorplan_ai_accept",
            seconds_ms(newest.get("committed_at")) or run.now_ms,
            (PLAN_AI, "ai_session", "ai_session_cannot_be_undone", str(session or part)),
            with_data(run.stores, data),
            created,
            run.ai_sessions.get((sessions, str(session))),
        )


def _standing_batches(run: Run, part: str) -> list[dict[str, Any]]:
    """Each save that a person can still undo, the oldest one first."""
    found = [dict_of(stored) for stored in as_dict(run.stores.data("plan_ai"), part).values()]
    found = [batch for batch in found if not any(batch.get(key) for key in ("undone_at", "undo_of", "pending"))]
    return sorted(found, key=lambda batch: as_number(batch.get("committed_at")) or 0)


def _take_back(run: Run, data: dict[str, Any], created: Created, part: str, batch: Mapping[str, Any]) -> None:
    if part == "scale_batches":
        _take_scale_back(data, batch)
        return
    for item in map(dict_of, as_list(batch, "items")):
        if part == "lineup_batches":
            _take_placement_back(data, item)
        elif item.get("room"):
            _take_room_back(run, data, created, item)
        else:
            _take_thing_back(run, data, created, item)


def _take_thing_back(run: Run, data: dict[str, Any], created: Created, item: Mapping[str, Any]) -> None:
    """A piece, a light or an opening in the 3D house. One that changed since then stays as it is."""
    section, _, key = str(item.get("target")).partition("/")
    records = as_dict(data["house3d"], section)
    if key not in records or records[key] != item.get("after"):
        return
    component = run.openings.get(key)
    if isinstance(item.get("before"), dict):
        records[key] = item["before"]
    elif section == "pieces" and key in run.pieces:
        created.setdefault("house_object", set()).add(run.pieces[key].object_id)
    elif section == "openings" and component and list(run.openings.values()).count(component) == 1:
        created.setdefault("floor_component", set()).add(component)
    else:
        # A light and a door from the map are there without this record.
        del records[key]


def _take_room_back(run: Run, data: dict[str, Any], created: Created, item: Mapping[str, Any]) -> None:
    """The outline of a room. A new room goes with its outline, unless the house had its name before."""
    name = str(item["room"])
    rooms = as_dict(as_dict(as_dict(data["fabric"], "floors"), str(item.get("floor_id"))), "rooms")
    if name not in rooms or _corners(rooms[name]) != _corners(item.get("after")):
        return
    had_settings = isinstance(as_dict(item, "meta_before").get("room_meta"), dict)
    if isinstance(item.get("before"), dict):
        rooms[name] = item["before"]
    elif had_settings or any(area.get("name") == name for area in run.facts.areas):
        del rooms[name]
    else:
        created.setdefault("room", set()).add(run.house.rooms[name])


def _corners(outline: Any) -> list[tuple[float, float]]:
    return [(round(x, 3), round(y, 3)) for x, y in as_points(dict_of(outline), "points_m")]


def _take_placement_back(data: dict[str, Any], item: Mapping[str, Any]) -> None:
    """A floorplan's placement and its floor. When somebody moved it since then, both stay."""
    key, before, after = str(item.get("map_id")), as_dict(item, "before"), as_dict(item, "after")
    record, plan = as_dict(as_dict(data["model"], "map_transforms"), key), _floorplan(data, key)
    numbers, old_numbers = as_dict(after, "t"), as_dict(before, "t")
    is_there = all(
        math.isclose(as_number(record.get(name)) or 0, as_number(numbers.get(name)) or 0, abs_tol=1e-6)
        for name in NUMBERS
    )
    if not record or not is_there or str(plan.get("floor_id") or "") != after.get("floor_id"):
        return
    for name in NUMBERS:
        record.pop(name, None)
    record.update(old_numbers)
    _set_floor(plan, before)
    if before.get("t_floor"):
        record["floor_id"] = before["t_floor"]


def _take_scale_back(data: dict[str, Any], batch: Mapping[str, Any]) -> None:
    """The scale of a floorplan that had none. Without its placement, the floorplan has a provisional one again."""
    key, records = str(batch.get("map_id")), as_dict(data["model"], "map_transforms")
    if key in records and records[key] == as_dict(batch, "after").get("t"):
        del records[key]
        _set_floor(_floorplan(data, key), as_dict(as_dict(batch, "before"), "floor"))


def _floorplan(data: Mapping[str, Any], key: str) -> dict[str, Any]:
    plans = map(dict_of, as_list(data["maps"], "maps"))
    return next((plan for plan in plans if str(plan.get("id")) == key), {})


def _set_floor(plan: dict[str, Any], before: Mapping[str, Any]) -> None:
    if before.get("floor_id"):
        plan["floor_id"] = before["floor_id"]
