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
    NOT_LOADED_MESSAGE,
    DOMAIN,
    DATA_MAPS,
    DATA_FABRIC,
    DATA_MODEL,
    DEFAULT_FLOOR_ID,
    DATA_CALIBRATION,
    DATA_HOUSE3D,
)
import base64
import math
import time as _time
from .map_image_view import signed_image_urls
from .plan_file_import import MAX_WALLS, TOO_BIG
from .presence_rules import is_outdoor_floor
from .quiet_errors import note as _quiet_error
from .engine_forward import forward
# The engine's part of this module (the engine package's ws_maps.py). Each name stays importable from here,
# for this file's own code and for the bridge's other files.
from .engine.padspan_engine.ws_maps import (  # noqa: F401
    _forget_placement,
    _note_map_deleted,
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
    from . import plan_ai_write as C  # noqa: PLC0415
    from .ws_fabric import async_write_measured_transform  # noqa: PLC0415
    ms = hass.data.get(DOMAIN, {}).get(DATA_MAPS)
    m = ms.get_map(msg["map_id"]) if ms else None
    if not m:
        connection.send_error(msg["id"], "not_found", "Map not found")
        return
    size = C._picture_size(m)  # noqa: SLF001
    measures = msg.get("measures") or []
    per_axis = m.get("kind") == "sketch" or bool(msg.get("not_to_scale"))
    if not msg.get("save"):
        connection.send_result(msg["id"], {"size": list(size) if size else None, **C.measures_preview(size, measures, C.feet_on(hass), per_axis)})
        return
    if size is None:
        connection.send_result(msg["id"], {"ok": False, "code": "no_picture_size", "message": C.SCALE_WORDS["no_picture_size"]})
        return
    try:
        # A FIRST scale only (a stale second tab must not re-scale a measured plan; Edit → Measure re-measures), as the
        # rooms helper's save stops it (plan_ai_write.scale_stops), and never the outdoors'.
        if is_outdoor_floor(m.get("floor_id")):
            raise C.Refused("outdoor", C.SCALE_WORDS["outdoor"])
        C.scale_stops(hass, msg["map_id"])
        got = C.scale_from_measures(size, measures, None, _time.strftime("%Y-%m-%d", _time.gmtime()), C.feet_on(hass), per_axis)
    except C.Refused as err:
        connection.send_result(msg["id"], {"ok": False, "code": err.code, "message": err.message})
        return
    if msg.get("not_to_scale") and got["per_axis"]:
        await ms.async_set_kind(msg["map_id"], "sketch")
    # Measure's own rule: the plan's floor as it is (a first measurement of a plan with none: the main floor).
    stored = await async_write_measured_transform(hass, msg["map_id"], {**got["transform"], "floor_id": m.get("floor_id") or DEFAULT_FLOOR_ID})
    connection.send_result(msg["id"], {"ok": True, "map_id": msg["map_id"], "scale_x_m": stored.get("scale_x_m"),
                                       "scale_y_m": stored.get("scale_y_m"), "lengths": len(measures), **({"per_axis": True} if got["per_axis"] else {})})


# No plan picture at all (views/rough_plan.js, 2026-11-16): a blank floor of the size the person types, to scale by
# construction, saved as any plan is and measured as Measure measures one (its whole width, the length typed).
BLANK_WORDS: dict[str, str] = {
    "size": "Type the floor's width and depth, each between 2 and 200 metres (or in feet): for example 12 m and 9 m.",
    "outdoor": "A blank floor is for a floor of the house, not the outdoors.",
}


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
    from . import plan_ai_write as C  # noqa: PLC0415
    from . import plan_geom as G  # noqa: PLC0415
    from .maps_store import BLANK_MAX_M, BLANK_MIN_M  # noqa: PLC0415
    ms = hass.data.get(DOMAIN, {}).get(DATA_MAPS)
    if not ms:
        connection.send_error(msg["id"], "no_maps_store", NOT_LOADED_MESSAGE)
        return
    floor_id = msg.get("floor_id") or DEFAULT_FLOOR_ID
    feet = C.feet_on(hass)
    across, down = G.parse_length(msg["across"], feet=feet), G.parse_length(msg["down"], feet=feet)
    if is_outdoor_floor(floor_id):
        connection.send_result(msg["id"], {"ok": False, "code": "outdoor", "message": BLANK_WORDS["outdoor"]})
        return
    if across is None or down is None or not (BLANK_MIN_M <= across <= BLANK_MAX_M and BLANK_MIN_M <= down <= BLANK_MAX_M):
        connection.send_result(msg["id"], {"ok": False, "code": "size", "message": BLANK_WORDS["size"]})
        return
    info = await async_add_blank_floor(hass, ms, msg["name"].strip() or "Blank floor", floor_id, across, down)
    connection.send_result(msg["id"], {"ok": True, "map": info})


async def async_add_blank_floor(hass: HomeAssistant, ms: Any, name: str, floor_id: str, across: float, down: float,
                                *, starter: dict | None = None) -> dict:
    """THE blank floor's write, shared: "Start from a blank floor" (above) and the starter house (starter_house.py).
    The picture (maps_store.blank_plan_png), the plan (kind "blank"; `starter`: the starter house's, a rough start),
    and its scale, measured as Measure measures one: its whole width, the length given. Returns the plan."""
    from .maps_store import blank_plan_png  # noqa: PLC0415
    from .ws_fabric import async_write_measured_transform  # noqa: PLC0415
    png, w, h = await hass.async_add_executor_job(blank_plan_png, across, down)
    info = await ms.async_add_map(name, "blank-floor.png", "image/png", w, h,
                                  base64.b64encode(png).decode("ascii"), floor_id, kind="blank", starter=starter)
    ref = {"p1": [0.0, 0.5], "p2": [1.0, 0.5], "distance_m": round(across, 4), "px_per_meter": round(w / across * 100) / 100,
           "angle_deg": 0, "date": _time.strftime("%Y-%m-%d", _time.gmtime()), "source": "blank"}
    await async_write_measured_transform(hass, info["id"], {"scale_x_m": round(across, 4), "scale_y_m": round(down, 4),
                                                           "reference_measurements": [ref], "floor_id": floor_id})
    return info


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
    from . import starter_house as S  # noqa: PLC0415
    from .maps_store import BLANK_MAX_M  # noqa: PLC0415
    dom = hass.data.get(DOMAIN, {})
    if not dom.get(DATA_MAPS) or not dom.get(DATA_MODEL) or not dom.get(DATA_FABRIC):
        connection.send_error(msg["id"], "not_ready", NOT_LOADED_MESSAGE)
        return
    f = S.facts(hass)
    got = S.plan(f["floors"], f["areas"], f["devices"], f["taken"], f["drawn"], only=msg.get("floor_id"),
                 no_floor_to=msg.get("no_floor_to"), max_m=BLANK_MAX_M)
    if not got["floors"]:
        connection.send_result(msg["id"], {"ok": False, "code": "nothing", **got})
        return
    if msg.get("dry_run"):
        connection.send_result(msg["id"], {"ok": True, "dry_run": True, **got})
        return
    made = await S.async_make(hass, got, (msg.get("label") or "").strip() or "rough start")
    from .telemetry import bump, rooms_band  # noqa: PLC0415
    if made["rooms"]:
        bump(hass, "starter_house:made")
        bump(hass, f"starter_house:rooms_{rooms_band(len(made['rooms']))}")
        if any(r in made["rooms"] for r in got["no_floor"]["rooms"]):
            bump(hass, "starter_house:no_floor")
    connection.send_result(msg["id"], {**got, **made, "ok": bool(made["rooms"]), **({} if made["rooms"] else {"code": "nothing"})})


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


# A room scan from a phone's LiDAR (Apple's RoomPlan: the USDZ every such app can share, or its JSON), 2026-11-16: read
# (roomplan_import), turned so its walls run along the axes, drawn as a plan picture to scale, and saved as any plan
# is, its scale exact: nothing to measure. Its rooms' outlines and names are kept on the plan's record (`scan`).
class _TooBig(Exception):
    """A scan larger than a floor of a house."""


# Home Assistant drops a websocket message over about 4 MiB (seen 2026-11-16: a 5 MB file never arrived), so a scan is
# at most 2.8 MB, about 3.75 MB as base64. Real scans seen: 0.13 to 1.45 MB.
SCAN_MAX_B64 = 3_800_000
SCAN_WORDS: dict[str, str] = {
    "too_large": "This file is too large to be a room scan (2.8 MB at most).",
    "outdoor": "A room scan is of a floor of the house, not the outdoors.",
    "empty": "No walls were found in this scan, so there is nothing to draw.",
    "too_big": TOO_BIG,              # plan_file_import's own, said where a layered DXF is refused before it is drawn
    "width": "Type the drawing's width as a length, for example 12.5 m.",
    "room": "That room isn't drawn on this floor. Pick another, or let PadSpan work it out.",
    "several_rooms": "This scan has several rooms, so it can't go into one. Pick the file again and PadSpan works out where it goes.",
    "which_room": "Which room is this? Pick it, or let PadSpan work it out.",
    "unit_ft": "This file looks like it is in feet, not metres.",
    "unit_in": "This file looks like it is in inches, not metres.",
    "unit_m_ft": "This file looks like it is in metres, not feet.",
    "unit_m_in": "This file looks like it is in metres, not inches.",
}
# A plan's name when none is given, by the kind of file it was drawn from (plan_file_import's "file").
SCAN_NAMES: dict[str, str] = {"easy_floorplan": "Easy Floorplan plan", "dxf": "DXF plan", "floorplanner": "Floorplanner plan"}
SCAN_MAX_M, SCAN_MAX_WALLS, SCAN_MAX_OBJECTS = 200.0, MAX_WALLS, 2000
SCAN_CORNER_M = 0.35          # a room outline's corner this near a wall end is that wall end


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
    from . import plan_ai_write as C  # noqa: PLC0415
    from . import plan_file_import as PF  # noqa: PLC0415
    from . import plan_geom as G  # noqa: PLC0415
    from . import roomplan_import as RP  # noqa: PLC0415
    from .maps_store import scan_plan_png  # noqa: PLC0415
    from .ws_fabric import async_write_measured_transform  # noqa: PLC0415
    from .ws_house3d_import import scan_furniture, scan_guess_counts  # noqa: PLC0415
    ms = hass.data.get(DOMAIN, {}).get(DATA_MAPS)
    if not ms:
        connection.send_error(msg["id"], "no_maps_store", NOT_LOADED_MESSAGE)
        return
    floor_id = msg.get("floor_id") or DEFAULT_FLOOR_ID

    def no(code: str, message: str) -> None:
        connection.send_result(msg["id"], {"ok": False, "code": code, "message": message})

    if is_outdoor_floor(floor_id):
        return no("outdoor", SCAN_WORDS["outdoor"])
    if len(msg["file_base64"]) > SCAN_MAX_B64:
        return no("too_large", SCAN_WORDS["too_large"])
    across = None
    if str(msg.get("across") or "").strip():
        across = G.parse_length(msg["across"], feet=C.feet_on(hass))
        if across is None or not 0 < across <= SCAN_MAX_M:
            return no("need_size", SCAN_WORDS["width"])
    pick = str(msg.get("room") or "").strip() or None
    mdl = hass.data.get(DOMAIN, {}).get(DATA_MODEL)
    house: dict[str, list] = {}
    on_floor = False                                         # any room on the floor, outlined or not (a circle, an empty one)
    try:
        here = RP.floor_rooms_m(mdl.room_geometry_m() if mdl is not None else {}, floor_id)
        on_floor, house = bool(here), {n: pts for n, pts in here.items() if len(pts) >= 3}
    except Exception:  # noqa: BLE001 — no rooms read: the scan is drawn and not placed
        _quiet_error("ws_maps:scan_create_rooms")
    if pick is not None and pick not in house:
        return no("unknown_room", SCAN_WORDS["room"])
    h3 = getattr(hass.data.get(DOMAIN, {}).get(DATA_HOUSE3D), "data", None) or {}
    doors = [[o["a_m"], o["b_m"]] for o in (h3.get("openings") or {}).values()
             if isinstance(o, dict) and str(o.get("floor_id") or DEFAULT_FLOOR_ID) == floor_id and o.get("a_m") and o.get("b_m")] if house else []
    names: dict[str, str] = {}
    try:  # an Easy Floorplan room linked to a Home Assistant area is named as that area
        from homeassistant.helpers import area_registry as ar  # noqa: PLC0415
        names = {a.id: a.name for a in ar.async_get(hass).async_list_areas()}
    except Exception:  # noqa: BLE001 — no names: the file's own are used
        _quiet_error("ws_maps:import_area_names")
        names = {}

    said: dict = {}

    def read() -> tuple[dict, dict | None, dict | None, list]:
        raw = base64.b64decode(msg["file_base64"])
        parsed = PF.parse_plan_file(raw, across_m=across, level=msg.get("level"), floor_id=floor_id, area_names=names)
        if msg.get("unit_fix") in PF.UNIT_FIXES:
            parsed = PF.rescale(parsed, PF.UNIT_FIXES[msg["unit_fix"]])
        else:
            said["unit_slip"] = PF.unit_slip(parsed, house)
        frame = RP.plan_frame(parsed) if parsed.get("walls") else None
        if frame and (not (0 < frame["across_m"] <= SCAN_MAX_M and 0 < frame["down_m"] <= SCAN_MAX_M) or len(frame["walls"]) > SCAN_MAX_WALLS):
            raise _TooBig()
        if not frame:
            return parsed, None, None, []
        frame["objects"] = frame["objects"][:SCAN_MAX_OBJECTS]
        said["one_room"] = RP.one_room(frame)
        fit = None
        if house and (pick is None or said["one_room"]):
            try:
                fit = RP.autoplace(frame, house, doors or None, room=pick, said=said)
            except Exception:  # noqa: BLE001 — not placed, never not drawn
                _quiet_error("ws_maps:scan_create_place")
        return parsed, frame, fit, scan_furniture(frame)    # its furniture here too: a DXF's is guessed, piece by piece

    try:
        parsed, frame, fit, furniture = await hass.async_add_executor_job(read)
    except PF.PlanFileError as err:
        connection.send_result(msg["id"], {"ok": False, "code": err.code, "message": str(err),
                                           **({"why": err.why} if err.why else {}),
                                           **({"levels": [{"id": lv["id"], "name": lv["name"]} for lv in err.levels][:40]} if err.levels else {})})
        return
    except RP.RoomPlanParseError as err:
        return no(err.code, str(err))
    except _TooBig:
        slip = said.get("unit_slip")
        connection.send_result(msg["id"], {"ok": False, "code": "too_large", "message": SCAN_WORDS["too_big"], **({"unit_slip": slip} if slip else {})})
        return
    except Exception:  # noqa: BLE001 — a file from anywhere: whatever it does, the answer is that it couldn't be read
        _quiet_error("ws_maps:scan_create_read")
        _LOGGER.debug("PadSpan: a scan file could not be read", exc_info=True)
        return no("unreadable", "This file could not be read.")
    if not frame:
        return no("empty", SCAN_WORDS["empty"])
    # "Which room is this?" asked rather than guessed, for a scan of one room: the floor's rooms the scan's own label
    # points to (roomplan_import.suggest_rooms) where the placement doesn't already agree with them, or two rooms that
    # fit about as well (near_tie). Nothing is written until the person answers. A scan of several rooms is never
    # asked, and a room picked for it is refused.
    slip = said.get("unit_slip")
    if msg.get("ask_unit") and slip:                        # the unit first: a room's size means nothing in the wrong one
        connection.send_result(msg["id"], {"ok": False, "code": "unit_slip", "message": SCAN_WORDS["unit_" + slip], "unit_slip": slip})
        return
    one = said["one_room"]
    if pick is not None and not one:
        return no("several_rooms", SCAN_WORDS["several_rooms"])
    suggest, suggested = RP.suggest_rooms([r.get("name") for r in frame["rooms"]], list(house)) if one else ([], None)
    tie = said.get("near_tie") or None                      # the rooms that tie; a tie with none named is not asked
    if msg.get("ask_room") and pick is None and one and (tie or (suggest and not (fit and fit.get("room") in suggest))):
        connection.send_result(msg["id"], {"ok": False, "code": "which_room", "message": SCAN_WORDS["which_room"],
                                           "suggest": suggest, "suggested": suggested, **({"near_tie": tie} if tie else {})})
        return
    pic = await hass.async_add_executor_job(scan_plan_png, frame)
    if not pic:
        return no("empty", SCAN_WORDS["empty"])
    png, w, h = pic
    info = await ms.async_add_map(msg["name"].strip() or SCAN_NAMES.get(parsed["file"], "Room scan"), "room-scan.png", "image/png", w, h,
                                  base64.b64encode(png).decode("ascii"), floor_id, kind="scan")
    across, down = frame["across_m"], frame["down_m"]
    # The walls are what the phone measured; a scan's floor outline can run a little outside them (a sample's ran
    # 0.18 m out on every side). So the wall ends are kept as the corners a drawn room lands on, and each corner of a
    # room's outline within SCAN_CORNER_M of a wall end is put on it.
    ends = list({(e[0], e[1]) for w_ in frame["walls"] for e in w_})[:400]
    frac = lambda p: [round(p[0] / across, 4), round(p[1] / down, 4)]  # noqa: E731

    def _on_wall(p):
        e = min(ends, key=lambda q: math.dist(q, p), default=None)
        return e if e is not None and math.dist(e, p) <= SCAN_CORNER_M else p

    info["scan"] = {"rooms": [{"name": r.get("name"), "points": [frac(_on_wall(p)) for p in r["points_m"]]} for r in frame["rooms"]][:60],
                    "corners": [frac(e) for e in ends],
                    "heights_m": (parsed.get("heights_m") or [])[:40],
                    "furniture": furniture,
                    # Which kind of file it came from, and what of it was left out (said on the plan, rough_plan.js).
                    "source": parsed["file"], "skipped": (parsed.get("skipped") or [])[:20],
                    # The room the person picked for it (the request's `room`): its key in the model's room_geometry_m
                    # ("SpareBedroom", "The office"), drawn on this plan's floor; None when they left "Let PadSpan work it
                    # out". On every new scan map, None included: a scan's correction reads it (feat/lidar-correct).
                    # It names a room of the model, which may be in no plan's room_bounds (drawn on another plan of the
                    # floor, or on none): whoever reads it looks it up in room_geometry_m.
                    "room_pick": pick}
    await ms.store.async_save(ms.data)
    ref = {"p1": [0.0, 0.5], "p2": [1.0, 0.5], "distance_m": round(across, 4), "px_per_meter": round(w / across * 100) / 100,
           "angle_deg": 0, "date": _time.strftime("%Y-%m-%d", _time.gmtime()), "source": "scan"}
    await async_write_measured_transform(hass, info["id"], {"scale_x_m": round(across, 4), "scale_y_m": round(down, 4),
                                                           "reference_measurements": [ref], "floor_id": floor_id})
    # Autoplace (roomplan_import.autoplace): on a floor that already has rooms, the scan is put where its outline
    # fits them, by the Align editor's own writer. Only the new plan is placed; nothing that exists is moved. Where it
    # fits nowhere, or as well in two places, it stays where every new plan starts and the answer says so. With a room
    # picked (`pick`), it goes into that room alone, whatever the sizes (roomplan_import._place_picked).
    # The answer's `placed` (read by the scan's correction, feat/lidar-correct): fit; room, the room_geometry_m key it
    # was placed in, picked or found, None when not placed; picked, True when that room is the person's pick; with a
    # pick, fit_score and size_ratio_x / size_ratio_y (the room's drawn size over the scan's, along the room's edges,
    # as placed), and turn_unsure where a quarter turn either way fits about as well (a near-square room or scan); near_tie
    # when two places fit about as well. Answered on a floor with any rooms, outlined or not.
    placed: dict | None = None
    try:
        if on_floor:
            placed = {"fit": False, "room": None, "picked": False, **({"near_tie": True} if "near_tie" in said else {})}
            if fit:
                res = await mdl.async_reanchor_map(info["id"], info, hass.data.get(DOMAIN, {}).get(DATA_CALIBRATION),
                                                   origin_x_m=fit["origin_x_m"], origin_y_m=fit["origin_y_m"], rotation_rad=fit["rotation_rad"])
                if res.get("ok"):
                    if res.get("map_items_rederived"):
                        await ms.store.async_save(ms.data)
                    placed = {"fit": True, "room": fit.get("room"), "picked": bool(fit.get("picked")),
                              **{k: fit[k] for k in ("score", "fits_both_ways", "size_scan_m", "fit_score", "size_ratio_x", "size_ratio_y", "turn_unsure") if k in fit},
                              **({"size_room_m": fit["size_room_m"]} if fit.get("size_room_m") else {})}
    except Exception:  # noqa: BLE001 — the plan is saved either way: it is only not placed
        _quiet_error("ws_maps:scan_create_model")
        _LOGGER.debug("PadSpan: a scan could not be placed among the floor's rooms", exc_info=True)
    # Kept on the record as scan.placed, the answer's very keys (None on a floor with no rooms), so the scan's
    # correction (feat/lidar-correct) reads later what the upload said: the room, the pick, the size gap, turn_unsure.
    try:
        rec = ms.get_map(info["id"]) or info
        rec.setdefault("scan", info["scan"])["placed"] = dict(placed) if placed is not None else None
        info["scan"]["placed"] = rec["scan"]["placed"]
        await ms.store.async_save(ms.data)
    except Exception:  # noqa: BLE001 — the answer still says it; only the record misses it
        _quiet_error("ws_maps:scan_create_placed_kept")
    # The usage report (telemetry.SCAN_GUESS_EVENTS): a scan that brought furniture guessed as boxes, and each box by the
    # kind guessed. Counts only.
    guessed = scan_guess_counts(furniture)
    if guessed:
        try:
            from .telemetry import bump  # noqa: PLC0415
            bump(hass, "scan_guess:scan")
            for kind, n in guessed.items():
                bump(hass, f"scan_guess:{kind}", n)
        except Exception:  # noqa: BLE001 — the report never stops a scan being added
            _quiet_error("ws_maps:scan_guess")
    connection.send_result(msg["id"], {"ok": True, "map": info, "rooms": len(frame["rooms"]), "walls": len(frame["walls"]),
                                       **({"placed": placed} if placed is not None else {}),
                                       "heights_m": info["scan"]["heights_m"], "warnings": parsed.get("warnings") or [],
                                       "file": parsed["file"], "named": any(r.get("name") for r in frame["rooms"]),
                                       **({"suggest": suggest, "suggested": suggested} if suggest else {}),
                                       **({"unit_slip": slip} if slip else {}),
                                       "skipped": info["scan"]["skipped"], "scale": parsed.get("scale") or "file"})
