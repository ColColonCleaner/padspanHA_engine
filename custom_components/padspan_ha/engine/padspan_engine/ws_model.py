# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The house model's read and its two commands, from the legacy module `websocket.py`.

The legacy `websocket.py` registers each command with Home Assistant, which is the bridge's work, and it also holds
the handlers of the house model. The module table gives that file to the bridge, so the engine has no file of its
name. This file holds the bodies of the house model's handlers.

- model_get: the house model, as the legacy read `padspan_ha/model_get` gave it. The topic `model` gives its result
  (topics.py).
- model_update / room_height_set: each handler is the body of the legacy websocket handler of the same command
  (commands.py). The legacy file keeps each command's schema and access rule.
"""

from __future__ import annotations

import math
from typing import Any

from .command_registry import CommandError, command, field_of
from .const import DATA_FABRIC, DATA_MODEL, DOMAIN, NOT_LOADED_MESSAGE, refusal
from .context import Engine
from .ha_views import area_registry
from .presence_rules import outdoor_kind
from .quiet_errors import note as _quiet_error


def model_get(engine: Engine) -> dict[str, Any]:
    """Return floors from HA floor registry, areas from HA area registry, and per-room metadata."""
    # --- Floors: prefer HA floor registry (HA 2024.4+), fall back to ModelStore (the starter house reads the same) ---
    from .starter_house import house_floors  # noqa: PLC0415
    floors: list[dict[str, Any]] = house_floors(engine)

    # Overlay stored elevation data (ModelStore) onto the registry floors —
    # the registry knows names and levels, the ModelStore knows heights.
    _mdl_el = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if _mdl_el:
        _stored = {str(f.get("id")): f for f in _mdl_el.floors() if isinstance(f, dict)}
        for _fl in floors:
            _sf = _stored.get(str(_fl.get("id")))
            if _sf:
                # "level" too: it is the key _ordered_floors stacks by, so a
                # frontend that sorts without it shows the floors in a
                # different order than the elevations were derived in.
                for _k in ("level", "floor_to_floor_m", "base_elevation_m"):
                    if _k in _sf:
                        _fl[_k] = _sf[_k]

    # --- Areas: from HA area registry ---
    areas: list[dict[str, Any]] = []
    try:
        ar_r = area_registry.async_get(engine)
        # An area with no floor in Home Assistant says so (None): it is offered on every floor (Mapping → Edit's room
        # list); renaming its floor "main" here hid it from every other floor's plan (review 2026-11-11).
        areas = [
            {"id": a.id, "name": a.name, "floor_id": getattr(a, "floor_id", None) or None}
            for a in sorted(ar_r.async_list_areas(), key=lambda x: x.name)
        ]
    except Exception:
        _quiet_error("websocket:model_get_areas")
        pass

    # --- Room meta: from ModelStore ---
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    room_meta = mdl.room_meta() if mdl else {}

    # ── Fabric data (Phase 1 + Phase 2 decoupling) ─────────────────────────
    scanners = mdl.data.get("scanners", {}) if mdl else {}
    room_adjacency = mdl.data.get("room_adjacency", {}) if mdl else {}
    fabric_sync_mode = mdl.data.get("fabric_sync_mode", "auto") if mdl else "auto"
    scanner_positions_m = mdl.scanner_positions_m() if mdl else {}
    room_geometry_m = mdl.room_geometry_m() if mdl else {}
    rf_barriers_m = mdl.rf_barriers_m() if mdl else []
    map_transforms = mdl.data.get("map_transforms", {}) if mdl else {}
    # A receiver's own beacon is a stored pin that follows its receiver (receiver_beacons.is_receiver_pin): nothing to
    # edit, so no view gets it, as the live snapshot sets the receiver beacons aside (snapshot_builder).
    from .receiver_beacons import is_receiver_pin  # noqa: PLC0415
    beacon_positions_m = {k: v for k, v in (mdl.beacon_positions_m() if mdl else {}).items() if not is_receiver_pin(v)}
    _fab = engine.data.get(DOMAIN, {}).get(DATA_FABRIC)
    fabric_floors = _fab.floors_status() if _fab else {}

    return {
        "floors": floors, "areas": areas, "room_meta": room_meta,
        "scanners": scanners, "room_adjacency": room_adjacency,
        "fabric_sync_mode": fabric_sync_mode,
        "scanner_positions_m": scanner_positions_m,
        "light_positions_m": mdl.light_positions_m() if mdl else {},
        # The devices whose height in Live Aboard's file no view reads any
        # more (a record's decided height removed since: fabric_store).
        "light_heights_gone": mdl.light_heights_gone() if mdl else [],
        "room_geometry_m": room_geometry_m,
        "rf_barriers_m": rf_barriers_m,
        "map_transforms": map_transforms,
        "beacon_positions_m": beacon_positions_m,
        "fabric_floors": fabric_floors,
        "floor_elevations": _mdl_el.floor_base_elevations_m() if _mdl_el else {},
        # When PadSpan came up in Home Assistant, which the bridge sends in the input `home` — the Lights
        # map's "a last_changed at or before boot is not a motion event" gate.
        "ha_started_at": engine.home.get("started_at"),
        # The house's metre scale, stored. The panel used to work it out for
        # itself, in `stack_transform.js`'s metreAnchor, from the maps and
        # their transforms — a second implementation of the same measurement,
        # which is how the reader and the writer came to be able to pick
        # different maps. There is one number and this is where it comes from.
        "world_gauge": mdl.world_gauge() if mdl else {"m_per_unit": None, "source_map_id": None},
    }


@command("padspan_ha/model_update")
async def model_update(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Update room_meta (color, floor assignment). Floors are read-only from HA floor registry."""
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if not mdl:
        raise CommandError("no_model_store", NOT_LOADED_MESSAGE)
    return await mdl.async_update(room_meta=data.get("room_meta"))


@command("padspan_ha/room_height_set")
async def room_height_set(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Set one room's own height (room_meta[room].height_m) for Live Aboard:
    a double-height living room, a hall under a mezzanine, on a floor that
    keeps its normal height. Kept 1.5 m to 30 m (ROOM_HEIGHT_MAX_M); null clears it.
    Drawing only: positioning reads the floors' heights, never this."""
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if not mdl:
        raise CommandError("no_model_store", NOT_LOADED_MESSAGE)
    room = field_of(data, "room")
    if not any(k in data for k in ("height_m", "floor_raise_m", "surface", "space")):
        raise CommandError("invalid", "Nothing to change: give a height, a floor raise, a surface or a space.")
    if data.get("space") is not None:
        # A room on an Outside floor is outside ground: no kind to choose.
        geo = (mdl.room_geometry_m() or {}).get(room) or {}
        floor = geo.get("floor_id") or (mdl.room_meta().get(room) or {}).get("floor_id")
        if outdoor_kind(room, floor) == "ground":
            raise CommandError("invalid", **refusal("{room} is on an outdoor floor: it is outside ground.", room=room))
    out: dict[str, Any] = {"ok": True, "room": room}
    for key in ("height_m", "floor_raise_m"):
        v = data.get(key)
        if v is not None and not math.isfinite(v):
            raise CommandError("invalid", ("The height must be a number of metres, or empty." if key == "height_m"
                               else "The floor raise must be a number of metres, or empty."))
    if "height_m" in data:
        ok, out["height_m"] = await mdl.async_set_room_height(room, data["height_m"])
        if not ok:
            raise CommandError("not_found", **refusal("{room} is not a room on the map.", room=room))
    if "floor_raise_m" in data:
        ok, out["floor_raise_m"] = await mdl.async_set_room_raise(room, data["floor_raise_m"])
        if not ok:
            raise CommandError("not_found", **refusal("{room} is not a room on the map.", room=room))
    if "surface" in data:
        ok, out["surface"] = await mdl.async_set_room_surface(room, data["surface"])
        if not ok:
            raise CommandError("not_found", **refusal("{room} is not a room on the map.", room=room))
    if "space" in data:
        ok, out["space"] = await mdl.async_set_room_space(room, data["space"])
        if not ok:
            raise CommandError("not_found", **refusal("{room} is not a room on the map.", room=room))
    return out
