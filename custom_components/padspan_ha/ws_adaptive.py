# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Websocket handlers for the adaptive learning store.

Split out of websocket.py; registration stays there.

The engine's file of the same name (engine/padspan_engine/ws_adaptive.py) holds the body of each command. Each
handler here keeps its schema and its access rule, and forwards the command to the engine.
"""

from __future__ import annotations

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant
from .engine_forward import forward
from .ws_common import admin_if_enhanced_security


@websocket_api.websocket_command({"type": "padspan_ha/adaptive_status_get"})
@websocket_api.async_response
async def ws_adaptive_status_get(hass: HomeAssistant, connection, msg) -> None:
    """Return adaptive learning summary stats, and the rooms where the location checks hold it back."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/adaptive_fingerprints_get"})
@websocket_api.async_response
async def ws_adaptive_fingerprints_get(hass: HomeAssistant, connection, msg) -> None:
    """Return raw adaptive learning fingerprints for heatmap visualization.

    Returns per-room, per-scanner mean RSSI from confirmed observations.
    Format: { room_name: { scanner_source: { mean, var, n } } }
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/adaptive_reset"})
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_adaptive_reset(hass: HomeAssistant, connection, msg) -> None:
    """Clear all adaptive learning data."""
    await forward(hass, connection, msg)
