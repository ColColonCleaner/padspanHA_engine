# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Websocket handlers for floorplan-file import (gap #7, best-in-class
roadmap) — Sweet Home 3D and Apple RoomPlan JSON today; image
room-detection is the future tier that belongs in this same module.

These handlers only PARSE a file into a room-layout candidate; nothing is
written to the fabric here. The frontend (maps.js's Rooms tab) plugs the
result into its existing candidate/preview/commit mechanism, the same one
"Map placements"/"Blended" already use.

Split out of websocket.py; registration stays there.

The engine's file of the same name (engine/padspan_engine/ws_floorplan_import.py) holds the body of each command.
Each handler here keeps its schema and its access rule, and forwards the command to the engine.
"""

from __future__ import annotations

import logging

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant

from .engine_forward import forward
# The engine's part of this module. Each name stays importable from here, for the bridge's other files.
from .engine.padspan_engine.ws_floorplan_import import (  # noqa: F401
    MAX_SH3D_BYTES,
    ROOMPLAN_ADDON_CODE,
    ROOMPLAN_ADDON_MESSAGE,
    ROOMPLAN_OFF_CODE,
)

_LOGGER = logging.getLogger(__name__)


@websocket_api.websocket_command({
    "type": "padspan_ha/floorplan_import_sh3d",
    "sh3d_base64": str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_floorplan_import_sh3d(hass: HomeAssistant, connection, msg) -> None:
    """Parse a Sweet Home 3D (.sh3d) file into levels + room polygons.

    Admin-gated (Phase 2i security audit, 2026-09-19) — parsing an untrusted
    file (even with the size cap and DOCTYPE rejection in sh3d_import.py) is
    exactly the kind of action a household guest account shouldn't be able
    to trigger unattended.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command({
    "type": "padspan_ha/floorplan_import_roomplan",
    "roomplan_base64": str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_floorplan_import_roomplan(hass: HomeAssistant, connection, msg) -> None:
    """Parse an Apple RoomPlan JSON export into levels + room polygons.

    The .sh3d command's twin: same admin gate, same upload cap and errors,
    same result contract (roomplan_import.py), so maps.js previews it the
    same way. Refused while the setting is off.
    """
    await forward(hass, connection, msg)
