# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Websocket commands for Live Aboard's file (house3d_store.py).

Plan: docs/IDEA_ATLAS_3D_HOUSE.md on the live-aboard branch. This is the
first build step, the switch and the empty store: house3d_get and
house3d_clear. Later phases add the piece, light, opening, photo, terms and
library commands, each refused while the feature is off.

- house3d_get: any user, and it works while the feature is off (backups
  label the file from it). It reads; it never writes. It says whether this
  version writes the file (writable): the browser can't tell a schema of 1.0
  from 1 once JSON has read it. Neither it nor house3d_edit ever sends the
  library's owner tokens (house3d_library.without_tokens).
- house3d_clear: admin only, refused while the feature is off and below Pro
  (as if off), and takes an automatic backup of the file first. No backup, no
  clear. A file that was never written has nothing to clear: no backup, no
  write. With only="pieces" it is "Remove all furniture" (P2): every piece
  goes and every other section stays; no furniture, nothing to remove.
- house3d_edit: the 3D editor's Save (P1 part C, P2 Furnish): its whole
  draft — doors and windows drawn on walls, a barrier's hinge, swing, sill
  and head, 3D-only heights of lights and other devices, and furniture —
  checked, then written in one
  store write, or not at all. The light-placement gate (ws_fabric: any user,
  no admin, at the paid tier), inside the Pro-only feature: refused while off
  and below Pro, as if off. The first Save creates the file; from then on
  backups carry it. heights_set names the devices whose height the Save
  writes here because they have no placement record (live_aboard_draft.js
  splitSave): the newest height each has, so one a removed record had made
  out of date in this file (fabric_store "light_heights_gone") counts again
  once the file holds it, and the answer says which are still out of date.

A file that is there but cannot be read is never shown as empty or written
over: the commands answer read_failed until a read succeeds. The two that
write leave a newer PadSpan's file alone (house3d_newer). A write counts only
once the file reads back as written (save_failed otherwise, with nothing
changed), and the writes take turns (House3dStore.lock).

The engine's file of the same name (engine/padspan_engine/ws_house3d.py) holds the bodies of house3d_clear and
house3d_edit. Each of those two handlers here keeps its schema and its access rule, and forwards the command to the
engine. The read house3d_get stays here whole until the topic `house3d` replaces it.
"""

from __future__ import annotations

import logging

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant

from .engine_forward import forward
from .house3d_library import without_tokens
from .engine.padspan_engine.house3d_store import House3dStore, ReadFailed, async_get_store, enabled, writable
# The engine's part of this module (the engine package's ws_house3d.py): the bodies of house3d_clear and house3d_edit,
# with the codes and the sentences of their refusals. Each name stays importable from here, for this file's own code
# and for the bridge's other files.
from .engine.padspan_engine.ws_house3d import (  # noqa: F401
    MAPS_ORIGINS,
    NEWER_CODE,
    OFF_CODE,
    OFF_MESSAGE,
    PRO_MESSAGE,
    READ_CODE,
    READ_MESSAGE,
    _heights_back,
    _maps_edit,
)
from .ws_common import admin_if_enhanced_security
from .quiet_errors import note as _quiet_error

_LOGGER = logging.getLogger(__name__)


async def _loaded(hass: HomeAssistant, connection, msg) -> House3dStore | None:
    """The store, or None once read_failed is sent."""
    try:
        return await async_get_store(hass)
    except ReadFailed:
        connection.send_error(msg["id"], READ_CODE, READ_MESSAGE)
        return None


@websocket_api.websocket_command({"type": "padspan_ha/house3d_get"})
@websocket_api.async_response
async def ws_house3d_get(hass: HomeAssistant, connection, msg) -> None:
    store = await _loaded(hass, connection, msg)
    if store is None:
        return
    out = {"enabled": enabled(hass), "data": without_tokens(store.data), "writable": writable(store.data), "counts": store.counts()}
    # A scanned plan's furniture, beside the file and never in it (ws_house3d_import.scan_pieces): only where there is some,
    # and with PadSpan Pro or Advanced map creation (the maps add-on: "Furniture from scans"). Free for every house, as
    # it was, while that add-on is not on sale (licence.hass_addon_gate).
    try:
        from .licence import hass_addon_gate  # noqa: PLC0415
        from .ws_house3d_import import scan_pieces  # noqa: PLC0415
        sp = scan_pieces(hass) if hass_addon_gate(hass, "maps") else None
        if sp:
            out["scan_pieces"] = sp
    except Exception:  # noqa: BLE001 — a guide to draw; the file is what the view came for
        _quiet_error("ws_house3d:get")
        _LOGGER.debug("PadSpan: scan furniture not read", exc_info=True)
    # The furniture the robot vacuum's map shows (robot_furnish.robot_pieces), beside the file the same way: only where
    # Furnish can show it (robot_furnish.allowed: Pro with Live Aboard on, the Robot Vacuum Import switch, a robot
    # linked); and its map, faint, to draw under Furnish's plan. A read of the robot's map at most hourly, off this
    # answer (a new render for next time).
    try:
        from . import robot_furnish as RF  # noqa: PLC0415
        if RF.any_allowed(hass):
            from .house3d_builders import async_data, recipe_defaults  # noqa: PLC0415
            await async_data(hass)
            rp = RF.robot_pieces(hass, recipe_defaults)
            if rp:
                out["robot_pieces"] = rp
            rm = RF.robot_map(hass)
            if rm:
                out["robot_map"] = rm
            if hasattr(hass, "async_create_task"):
                hass.async_create_task(RF.async_read_all(hass))
    except Exception:  # noqa: BLE001 — a guide to draw; the file is what the view came for
        _quiet_error("ws_house3d:get_robot")
        _LOGGER.debug("PadSpan: robot furniture not read", exc_info=True)
    # The furniture models that the file's pieces of kind "model" name (house3d_models.py, Projects T0389 A225): where
    # they are served and each one's catalog entry, so the view can fetch and fit them. Only where a piece names one.
    try:
        from .house3d_models import models_for  # noqa: PLC0415
        mods = await hass.async_add_executor_job(models_for, hass.config.config_dir, store.data)
        if mods["items"]:
            out["models"] = mods
    except Exception:  # noqa: BLE001 — a model to draw; the file is what the view came for
        _quiet_error("ws_house3d:get_models")
        _LOGGER.debug("PadSpan: furniture models not read", exc_info=True)
    connection.send_result(msg["id"], out)


@websocket_api.websocket_command({"type": "padspan_ha/house3d_clear", vol.Optional("only"): vol.In(("pieces",))})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_house3d_clear(hass: HomeAssistant, connection, msg) -> None:
    await forward(hass, connection, msg)


@websocket_api.websocket_command({
    "type": "padspan_ha/house3d_edit",
    vol.Optional("openings"): dict,
    vol.Optional("lights"): dict,
    vol.Optional("devices"): dict,
    vol.Optional("pieces"): dict,
    vol.Optional("figures"): dict,
    # Floors and walls (Furnish): each room's floor and wall colours, each floor's outside walls.
    vol.Optional("rooms"): dict,
    vol.Optional("floors"): dict,
    # The devices with no placement record whose height this Save writes here.
    vol.Optional("heights_set"): [str],
    # The railings a file from before 2026-11-02 showed are choices now (house3d_store.apply_edit).
    vol.Optional("rails_chosen"): bool,
})
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_house3d_edit(hass: HomeAssistant, connection, msg) -> None:
    """Save the 3D editor's draft: {openings, lights, devices, pieces, figures, rooms, floors}, each
    {key: entry to set | None to remove}, and heights_set (see above). Returns
    the whole file."""
    await forward(hass, connection, msg)


WS_COMMANDS = (ws_house3d_get, ws_house3d_clear, ws_house3d_edit)
