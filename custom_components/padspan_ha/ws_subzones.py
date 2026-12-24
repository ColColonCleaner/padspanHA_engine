# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Websocket commands for sub-zones (subzones.py).

- subzones_list: any user, and it works while the feature is off. It reads;
  it never writes (an install with no sub-zones still has no file).
- subzone_add / subzone_update / subzone_remove / subzone_from_piece: admin
  only, refused while settings.subzones_enabled is off. A sub-zone's
  geometry is metres on its floor, the same shapes a room has (a polygon or
  a circle). Its room, when not given, is the fabric room its centre is in.
  Removing one also removes its two entities from HA's registry.
- subzone_from_piece: a sub-zone over a Live Aboard furniture piece's
  footprint (the bed, the couch), read from house3d_store; the piece itself
  is never written.

The engine's file of the same name (engine/padspan_engine/ws_subzones.py) holds the body of each command. Each
handler here keeps its schema and its access rule, and forwards the command to the engine. This file also keeps the
names of a sub-zone's two entities: the engine asks the bridge to remove them when a sub-zone goes, with the request
`subzone_entities_remove`.
"""

from __future__ import annotations

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant

from .engine_forward import forward
# The engine's part of this module. Each name stays importable from here, for the bridge's other files.
from .engine.padspan_engine.ws_subzones import OFF_CODE, OFF_MESSAGE  # noqa: F401

ENTITY_SUFFIXES = (("binary_sensor", "occupied"), ("sensor", "who"))


def unique_id(zid: str, suffix: str) -> str:
    return f"padspan_ha__subzone__{zid}__{suffix}"


@websocket_api.websocket_command({"type": "padspan_ha/subzones_list"})
@websocket_api.async_response
async def ws_subzones_list(hass: HomeAssistant, connection, msg) -> None:
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/subzone_add", vol.Required("zone"): dict})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_subzone_add(hass: HomeAssistant, connection, msg) -> None:
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/subzone_update", vol.Required("zone_id"): str,
                                  vol.Required("zone"): dict})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_subzone_update(hass: HomeAssistant, connection, msg) -> None:
    """The whole sub-zone, changed fields merged over what is stored."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/subzone_remove", vol.Required("zone_id"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_subzone_remove(hass: HomeAssistant, connection, msg) -> None:
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/subzone_from_piece", vol.Required("piece_id"): str,
                                  vol.Optional("name"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_subzone_from_piece(hass: HomeAssistant, connection, msg) -> None:
    await forward(hass, connection, msg)


WS_COMMANDS = (ws_subzones_list, ws_subzone_add, ws_subzone_update, ws_subzone_remove, ws_subzone_from_piece)
