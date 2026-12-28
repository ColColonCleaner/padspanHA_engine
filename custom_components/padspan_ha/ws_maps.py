# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Websocket handlers for the floor-plan photographs (upload, update, replace, delete).

Split out of websocket.py; registration stays there.
"""

from __future__ import annotations

import logging
from typing import Any
import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant
from .ws_common import admin_if_enhanced_security, finite_float, id_text, note_text, shallow, PINS_MAX, ROOMS_MAX
from .const import (
    DOMAIN,
    DATA_MAPS,
    DATA_FABRIC,
)
import time as _time
from .map_image_view import signed_image_urls
from .engine_forward import forward
# The engine's part of this module (the engine package's ws_maps.py). Each name stays importable from here,
# for this file's own code and for the bridge's other files.
from .engine.padspan_engine.ws_maps import (  # noqa: F401
    BLANK_WORDS,
    SCAN_CORNER_M,
    SCAN_MAX_B64,
    SCAN_MAX_M,
    SCAN_MAX_OBJECTS,
    SCAN_MAX_WALLS,
    SCAN_NAMES,
    SCAN_WORDS,
    _TooBig,
    _forget_placement,
    _note_map_deleted,
    async_add_blank_floor,
)

_LOGGER = logging.getLogger(__name__)


# Delay first prune until 15 min after module load (HA boot).  ESPHome scanners
# need time to reconnect after a reboot; premature pruning caused receivers
# to silently disappear (fixed v0.6.72).
_last_receiver_prune: float = _time.monotonic() + 900


@websocket_api.websocket_command({"type": "padspan_ha/maps_list"})
@websocket_api.async_response
async def ws_maps_list(hass: HomeAssistant, connection, msg) -> None:
    """Return all maps.  Auto-prune is deliberately disabled (see v0.6.72 fix)."""
    global _last_receiver_prune
    ms = hass.data.get(DOMAIN, {}).get(DATA_MAPS)

    maps = ms.list_maps() if ms else []
    # Diagnostic: log room_bounds counts per map for persistence debugging
    for _dm in maps:
        _rb = _dm.get("room_bounds") or {}
        if _rb:
            _LOGGER.debug("maps_list: map %s has %d room_bounds: %s", _dm.get("id","?")[:8], len(_rb), list(_rb.keys()))
    # Signed links beside the maps, never inside them (map_image_view.py).
    connection.send_result(msg["id"], {
        "maps": maps,
        "image_urls": _image_urls(hass, maps, connection),
    })


def _image_urls(hass: HomeAssistant, maps: list, connection) -> dict:
    """Signed image links; on a failure, none — the maps still load without them."""
    try:
        return signed_image_urls(hass, maps, connection.refresh_token_id)
    except Exception:  # noqa: BLE001 — pins and rooms must not go blank with the pictures
        _LOGGER.exception("Could not sign the floor plan image links")
        return {}


@websocket_api.websocket_command({"type": "padspan_ha/maps_image_urls"})
@websocket_api.async_response
async def ws_maps_image_urls(hass: HomeAssistant, connection, msg) -> None:
    """Fresh signed image links only — the panel's keep-alive for them.

    Separate from maps_list so the refresh never replaces the map objects a
    view may be in the middle of editing.
    """
    ms = hass.data.get(DOMAIN, {}).get(DATA_MAPS)
    maps = ms.list_maps() if ms else []
    connection.send_result(msg["id"], {"image_urls": _image_urls(hass, maps, connection)})


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/maps_upload",
        "name": str,
        "filename": str,
        "mime": str,
        "width": int,
        "height": int,
        "png_base64": str,
        vol.Optional("floor_id"): str,
        # Backup restore only: a map whose backup has no picture is created
        # without one rather than lost with its data (async_add_map).
        vol.Optional("allow_no_image", default=False): bool,
        # Mapping → Upload: "Set this plan's scale now" waits on the new plan (views/scale_nudge.js).
        vol.Optional("scale_nudge", default=False): bool,
        # Only when the person said so: their own sketch, not to scale (maps_store.PLAN_KINDS; "blank" is maps_blank_create's).
        vol.Optional("kind"): vol.In(["sketch"]),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_maps_upload(hass: HomeAssistant, connection, msg) -> None:
    """Upload a new floor plan image and create a map entry.

    The PNG is sent as base64 in the WS message.  Only one Outside map is
    allowed (the Outside floor has special handling in the 3D stack view).
    """
    await forward(hass, connection, msg)


# "Set this plan's scale now" (views/scale_nudge.js), right after Mapping → Upload: a hand
# measurement, one length or two, saved exactly as Mapping → Edit → Measure saves one,
# through its writer (ws_fabric.async_write_measured_transform), on the plan's own floor.
# Never the rooms helper's: no backup, no ledger, no undo of its own; its lengths carry no
# helper source, so the helper never takes it for its own. The lengths are read and the
# scale worked out here (plan_ai_write.measures_preview / scale_from_measures, the same
# reading the helper's measuring screen shows); any scale the panel sends is not read.
_HAND_MEASURE = vol.Schema({vol.Optional("p1"): [vol.Coerce(float)], vol.Optional("p2"): [vol.Coerce(float)],
                            vol.Optional("text", default=""): vol.All(str, vol.Length(max=40))}, extra=vol.REMOVE_EXTRA)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/maps_scale_measure",
        vol.Required("map_id"): str,
        vol.Optional("measures", default=list): vol.All([_HAND_MEASURE], vol.Length(max=2)),
        vol.Optional("save", default=False): bool,
        # "This picture isn't to scale" pressed on the screen (two lengths that disagree): each direction its own scale,
        # and with `save` the plan is a sketch from then on. A plan uploaded as a sketch needs no flag.
        vol.Optional("not_to_scale", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_maps_scale_measure(hass: HomeAssistant, connection, msg) -> None:
    """What the lengths make of the plan (writes nothing), or with `save` the
    plan's scale from them. A save that can't go is an ok: false answer with
    its plain words; nothing was written."""
    await forward(hass, connection, msg)




@websocket_api.websocket_command(
    {
        "type": "padspan_ha/maps_blank_create",
        "floor_id": str,
        vol.Required("across"): vol.All(str, vol.Length(max=40)),
        vol.Required("down"): vol.All(str, vol.Length(max=40)),
        vol.Optional("name", default=""): vol.All(str, vol.Length(max=120)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_maps_blank_create(hass: HomeAssistant, connection, msg) -> None:
    """{ok, map} or {ok: false, message}: nothing is written unless both lengths read."""
    await forward(hass, connection, msg)




# "Start with a rough house from your Home Assistant rooms" (the owner's gap pick 1, 2026-11-23; starter_house.py):
# one box room per Home Assistant area, on a blank floor per floor that has no plan and no rooms yet. On a press only,
# for an administrator, free (no tier). `dry_run`: what it would make, nothing written. A second press makes nothing.
@websocket_api.websocket_command(
    {
        "type": "padspan_ha/maps_starter_house",
        vol.Optional("dry_run", default=False): bool,
        vol.Optional("floor_id"): id_text,          # only this floor
        vol.Optional("no_floor_to"): id_text,       # where the areas with no floor in Home Assistant go
        vol.Optional("label", default="rough start"): vol.All(str, vol.Length(max=40)),   # in each plan's name
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_maps_starter_house(hass: HomeAssistant, connection, msg) -> None:
    """{ok, floors, skipped, no_floor, choices} (and, made: maps, rooms); {ok: false, code: "nothing"} when there is
    nothing to make. The rooms' words are the panel's (codes only here)."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/maps_scale_nudge_end", vol.Required("map_id"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_maps_scale_nudge_end(hass: HomeAssistant, connection, msg) -> None:
    """"Later" on "Set this plan's scale now": it ends for this plan, for good."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/maps_update",
        "map_id": id_text,
        # Pins, each an object: a list holding anything else saved as no pins at all.
        vol.Optional("receivers"): vol.All([dict], shallow, vol.Length(max=PINS_MAX)),
        vol.Optional("calibration"): vol.All(dict, shallow),
        vol.Optional("notes"): note_text,
        vol.Optional("floor_id"): id_text,
        vol.Optional("room_bounds"): vol.All(dict, shallow, vol.Length(max=ROOMS_MAX)),
        vol.Optional("stack"): vol.All(dict, shallow),
        vol.Optional("beacons"): vol.All([dict], shallow, vol.Length(max=PINS_MAX)),
        vol.Optional("lights"): vol.All(list, shallow, vol.Length(max=PINS_MAX)),
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_maps_update(hass: HomeAssistant, connection, msg) -> None:
    """Update map metadata: receivers, beacons, room_bounds, calibration, stack, notes.

    When beacons are saved, also triggers immediate calibration injection so
    the k-NN model incorporates them without waiting for the next walk-around.
    When beacons are removed, clears stale coordinator state to prevent
    ghost objects from lingering on the overview 3D map.

    ``lights`` (map pin placement for the Lights sidebar) is a PadSpan Pro
    feature — if no licence is active, the incoming value is dropped so the
    rest of the update still saves.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/maps_replace_image",
        "map_id": str,
        "width": vol.All(int, vol.Range(min=1)),
        "height": vol.All(int, vol.Range(min=1)),
        "png_base64": str,
        # {fx0, fy0, fx1, fy1} in 0-1 image fractions
        vol.Optional("crop"): {vol.Optional(k): finite_float for k in ("fx0", "fy0", "fx1", "fy1")},
        # {deg, sx, sy} baked rotate/scale (canvas op)
        vol.Optional("pixel_op"): {vol.Optional(k): finite_float for k in ("deg", "sx", "sy")},
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_maps_replace_image(hass: HomeAssistant, connection, msg) -> None:
    """Replace the stored PNG for an existing map and renormalize coordinates."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/maps_delete", "map_id": str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_maps_delete(hass: HomeAssistant, connection, msg) -> None:
    """Delete a map and scrub every OTHER store's reference to it.

    Nothing cascades automatically when a map disappears — calibration
    points, traceback frames, and the settings' hidden_map_ids list all
    hold their own copy of map_id, so each is walked and cleaned up here
    explicitly before the map record itself is removed. The model store's
    placement of the map goes right after it (_forget_placement). Each cleanup is
    best-effort (a failure there must never block the delete the user
    actually asked for) except the delete itself, which is the one step
    allowed to fail loudly.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/maps_delete_migrate",
        "map_id": str,
        "target_map_id": str,
        vol.Optional("extend_canvas", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_maps_delete_migrate(hass: HomeAssistant, connection, msg) -> None:
    """Delete a map after migrating its data (receivers, beacons, room_bounds,
    calibration) to a target map on the same z-level.

    Coordinates are transformed from source map space → world → target map
    space using stack alignment.  If migrated data falls outside the target's
    [0,1] bounds the target canvas is extended automatically.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/maps_revert_extend", "map_id": str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_maps_revert_extend(hass: HomeAssistant, connection, msg) -> None:
    """Revert a canvas extension on a map (undo the image padding + coord shift)."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/maps_fit_suggest", vol.Required("map_id"): str, vol.Required("ref_map_id"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_maps_fit_suggest(hass: HomeAssistant, connection, msg) -> None:
    """Where this plan would sit over the Reference plan's floor, from the rooms traced on it (roomplan_import.
    fit_to_floor). Reads only: the Align editor shows it and the person saves it or not. {fit: {origin_x_m,
    origin_y_m, rotation_rad, score} | None}."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/maps_scan_create",
        "floor_id": str,
        vol.Required("file_base64"): str,
        vol.Optional("name", default=""): vol.All(str, vol.Length(max=120)),
        # A plan file from another app (plan_file_import.py): the drawing's width, typed, for one with no unit, and
        # which of the file's floors to draw (an id from the `levels` a "pick_level" answer gave).
        vol.Optional("across", default=""): vol.All(str, vol.Length(max=40)),
        vol.Optional("level"): vol.All(str, vol.Length(max=120)),
        # "Which room is this?" (2026-12-20): the room the person says the scan is of, by its key in the model's
        # room_geometry_m, drawn on this floor; empty or left out: PadSpan works it out. Only for a scan of one room
        # (roomplan_import.one_room): a scan of several is refused with it (code several_rooms), nothing written.
        vol.Optional("room", default=""): vol.All(str, vol.Length(max=120)),
        # The panel's scan step asks first (2026-12-20): with no room picked, a scan of one room whose own label names
        # a kind of room the floor has, or that fits two rooms about as well, is answered {ok: false, code:
        # "which_room", suggest, suggested[, near_tie: the two rooms]} and nothing is written; sent again with a room,
        # or without ask_room, it is drawn. A scan of several rooms is never asked.
        vol.Optional("ask_room", default=False): bool,
        # A unit slip (plan_file_import.unit_slip, a DXF only): with ask_unit, a file that looks drawn in feet or inches
        # read as metres (or the other way) is answered {ok: false, code: "unit_slip", unit_slip} and nothing is
        # written; unit_fix (that key) reads it so, on the person's press. Without ask_unit the result says unit_slip.
        vol.Optional("ask_unit", default=False): bool,
        vol.Optional("unit_fix"): vol.In(("ft", "in", "m_ft", "m_in")),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_maps_scan_create(hass: HomeAssistant, connection, msg) -> None:
    """{ok, map, rooms, heights_m, warnings, file, skipped, scale} or {ok: false, code, message[, levels]}: nothing is
    written unless the file reads. A room scan, or a plan file from another app (plan_file_import.parse_plan_file:
    Easy Floorplan, DXF, Floorplanner), down the same path."""
    await forward(hass, connection, msg)
