# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Websocket handlers for occupancy estimation: the bridge's part.

Split out of websocket.py; registration stays there.

The rules of the estimate are in the engine's file of the same name (engine/padspan_engine/ws_occupancy.py). The
handler of `occupancy_train` keeps its schema and its access rule here, and forwards the command to the engine. The
handler of the read `occupancy_estimate`, which the topic `occupancy` replaces, stays here until Phase 3 removes the
read: it sends the result of the engine's function `compute_occupancy_estimate`.
"""

from __future__ import annotations

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant

from .engine.padspan_engine.ws_occupancy import (  # noqa: F401  (_entity_area_name: flood_latch.py, presence_coordinator.py, telemetry.py and tell.py import it from here)
    _entity_area_name,
    compute_occupancy_estimate,
)
from .engine_forward import forward
from .ws_common import admin_if_enhanced_security, name_text


@websocket_api.websocket_command({"type": "padspan_ha/occupancy_estimate"})
@websocket_api.async_response
async def ws_occupancy_estimate(hass: HomeAssistant, connection, msg) -> None:
    """WS wrapper for occupancy estimation."""
    result = await compute_occupancy_estimate(hass)
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command({
    "type": "padspan_ha/occupancy_train",
    # A headcount: a whole number a home can hold. A number past 64 bits would
    # be kept in the settings, which could then never be saved again.
    vol.Required("actual_count"): vol.All(vol.Coerce(int), vol.Range(min=0, max=1000)),
    vol.Optional("room"): vol.All(name_text, vol.Length(max=120)),
})
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_occupancy_train(hass: HomeAssistant, connection, msg) -> None:
    """Record an actual headcount beside what the estimator said at the time."""
    await forward(hass, connection, msg)
