# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Websocket handlers for object labels and object history.

Split out of websocket.py; registration stays there.

The engine's file of the same name (engine/padspan_engine/ws_objects.py) holds the body of each command of this
file. Each handler here keeps its schema and its access rule, and forwards the command to the engine.
"""

from __future__ import annotations

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant
from .engine_forward import forward
from .ws_common import admin_if_enhanced_security, id_text, name_text


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/object_label_set",
        "address": id_text,
        "label": name_text,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_object_label_set(hass: HomeAssistant, connection, msg) -> None:
    """Assign a user label to a BLE object (MAC, ibeacon key, or canonical_id).

    Labels are the primary way users "identify" BLE objects.  A labelled object
    gets "identified: true", which keeps it in history forever and surfaces it
    prominently in the UI.

    Key behavior:
      - Rotating MACs (RPAs) are resolved to a stable canonical_id via IRK so
        the label survives address rotation.
      - The label is cross-stored under ALL stable identity keys for the same
        physical device (canonical_id, iBeacon key, static MAC).  This prevents
        the device from splitting into labelled + unlabelled halves when one
        identity is seen in a snapshot but not another.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/object_label_delete",
        "address": str,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_object_label_delete(hass: HomeAssistant, connection, msg) -> None:
    """Remove the user label for a BLE MAC address."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/object_label_list"})
@websocket_api.async_response
async def ws_object_label_list(hass: HomeAssistant, connection, msg) -> None:
    """Return all stored object labels from ObjectStore + DeviceRegistry."""
    await forward(hass, connection, msg)


_NAMES_MAX = 500


@websocket_api.websocket_command({
    "type": "padspan_ha/object_names",
    vol.Required("keys"): vol.All([id_text], vol.Length(max=_NAMES_MAX)),
})
@websocket_api.async_response
async def ws_object_names(hass: HomeAssistant, connection, msg) -> None:
    """The stored name for each key the panel shows with no live object, such as an
    ignored device or a beacon that is not heard now: {"names": {key: name}}. A key
    that no store names is left out, so the panel keeps its own fallback (T0389)."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/findmy_unlink", "key": str, vol.Optional("address"): str})
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_findmy_unlink(hass: HomeAssistant, connection, msg) -> None:
    """"Not this tag": undo a Find My tag's last address link (findmy.py
    FindMyBridge.unlink). `key` is the object's key (ble:<first address>) or
    its canonical_id. `address`: the address the person is looking at —
    only that one is unlinked (round 10)."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/label_link_answer", "key": str, vol.Required("address"): str, vol.Required("same"): bool})
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_label_link_answer(hass: HomeAssistant, connection, msg) -> None:
    """"This looks like <label>: same device?" answered (label_follow.py). Yes moves
    the name on screen and nothing else; No is remembered, and stops the questions
    about that device for a week."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/device_how_known", vol.Required("object"): dict})
@websocket_api.async_response
async def ws_device_how_known(hass: HomeAssistant, connection, msg) -> None:
    """The device window's "How we know": left off the snapshot, which goes to every
    screen every 5 s, and worked out from the fields the window already has."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/label_link_undo", "key": str})
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_label_link_undo(hass: HomeAssistant, connection, msg) -> None:
    """One click removes a link: the name goes back to the device's first address."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/label_link_hint_off", "key": id_text})
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_label_link_hint_off(hass: HomeAssistant, connection, msg) -> None:
    """The pointer to a device's IRK, dismissed for good."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/objects_clear_history"})
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_objects_clear_history(hass: HomeAssistant, connection, msg) -> None:
    """Purge untagged/unfollowed objects from the 7-day history cache.

    WHY: Over time the cache accumulates hundreds of transient neighbour
    devices.  This lets the user declutter without losing their labelled
    or followed devices.  Tagged and followed objects are always preserved.
    Forces an immediate disk save so the purge survives restarts.
    """
    await forward(hass, connection, msg)
