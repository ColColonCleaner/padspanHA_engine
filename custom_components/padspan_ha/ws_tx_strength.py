# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Websocket commands for each device's own strength at 1m (tx_strength.py).

The values live in the calibration store as "tx_1m": {"devices": {key: dBm}, "types": {type: dB}}, beside the points
they calibrate, so a backup and a factory reset take them as they take the points. A pinned device's value is worked
out from its pin and shown; the owner keeps it with a set, as ESPresense Companion's "Accept New Calibration" does
(Projects T0389).

The engine's file of the same name (engine/padspan_engine/ws_tx_strength.py) holds the body of each command. Each
handler here keeps its schema, with the range of each value, and its access rule, and forwards the command to the
engine.
"""

from __future__ import annotations

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant

from .engine.padspan_engine import tx_strength as txs
from .engine_forward import forward
from .ws_common import admin_if_enhanced_security, id_text

_DEVICE_1M = vol.Any(None, vol.All(vol.Coerce(float), vol.Range(min=txs.DEVICE_1M[0], max=txs.DEVICE_1M[1])))
_TYPE_DB = vol.Any(None, vol.All(vol.Coerce(float), vol.Range(min=-txs.TYPE_LIMIT_DB, max=txs.TYPE_LIMIT_DB)))


@websocket_api.websocket_command({"type": "padspan_ha/tx_strength_get"})
@websocket_api.async_response
async def ws_tx_strength_get(hass: HomeAssistant, connection, msg) -> None:
    """Each device's own value, and each type's amount (as set in the panel, else ESPresense's)."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/tx_strength_device_set", vol.Required("key"): id_text,
                                  vol.Required("rssi_1m"): _DEVICE_1M})
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_tx_strength_device_set(hass: HomeAssistant, connection, msg) -> None:
    """A device's strength at 1m in dBm; null clears it, so the device takes its iBeacon's, type's or the house's."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/tx_strength_type_set", vol.Required("device_type"): vol.In(sorted(txs.TYPE_DB)),
                                  vol.Required("amount_db"): _TYPE_DB})
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_tx_strength_type_set(hass: HomeAssistant, connection, msg) -> None:
    """A type's amount against the house's strength in dB; null gives it back its default."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/tx_strength_from_pin", vol.Required("key"): id_text})
@websocket_api.async_response
async def ws_tx_strength_from_pin(hass: HomeAssistant, connection, msg) -> None:
    """A pinned device's strength at 1m, worked out from what its receivers read now at their distances from its pin.
    Shown, not kept: the owner keeps it with tx_strength_device_set."""
    await forward(hass, connection, msg)


HANDLERS = (ws_tx_strength_get, ws_tx_strength_device_set, ws_tx_strength_type_set, ws_tx_strength_from_pin)
