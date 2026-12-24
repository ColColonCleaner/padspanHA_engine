# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Websocket commands for guest tags (guest_tags.py).

- guests_get: reads. Works while the feature is off (says so) and writes
  nothing; with it off it does not even create the store.
- guests_here: the visitors in the house now and their rooms, for the Atlas's
  corner list (views/atlas_visitors.js). Never refuses: with Enhanced security
  on, a caller who is not an admin gets no names (as guests_get refuses them).
- guest_tag_mark / guest_tag_unmark / guest_session_start / _update / _end /
  _forget: admin only, refused while settings.guest_tags_enabled is off.

The engine's file of the same name (engine/padspan_engine/ws_guests.py) holds the body of each of those six commands.
Each of their handlers here keeps its schema and its access rule, and forwards the command to the engine. The bodies
of the two reads are in the engine's file too, because the topic `guests` gives their result. The two read handlers
here call those functions until Phase 3 removes the reads, and `guests_here` gives its function the user's role.
"""
from __future__ import annotations

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant

from .engine.padspan_engine.ws_guests import guests_get, guests_here
from .engine_forward import forward
from .guest_tags import RETENTION_CHOICES
from .ws_common import admin_if_enhanced_security, finite_float, name_text, ROOMS_MAX


@websocket_api.websocket_command({"type": "padspan_ha/guests_get"})
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_guests_get(hass: HomeAssistant, connection, msg) -> None:
    """The guest tags, the stays (running and kept), and the labelled devices
    that could become a guest tag."""
    connection.send_result(msg["id"], await guests_get(hass))


@websocket_api.websocket_command({"type": "padspan_ha/guest_tag_mark", vol.Required("key"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_guest_tag_mark(hass: HomeAssistant, connection, msg) -> None:
    """Make a labelled device a guest tag. Its label stays the tag's."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/guest_tag_unmark", vol.Required("pid"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_guest_tag_unmark(hass: HomeAssistant, connection, msg) -> None:
    await forward(hass, connection, msg)


_OPTS = {
    vol.Optional("off_limits"): vol.All([name_text], vol.Length(max=ROOMS_MAX)),
    vol.Optional("notify_arrive"): bool,
    vol.Optional("notify_leave"): bool,
    vol.Optional("notify_target"): name_text,
    vol.Optional("quiet"): str,
    vol.Optional("counts_home"): bool,
}


@websocket_api.websocket_command({"type": "padspan_ha/guest_session_start", vol.Required("pid"): str,
                                  vol.Required("name"): str, vol.Optional("end_at"): vol.Any(None, finite_float),
                                  **_OPTS})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_guest_session_start(hass: HomeAssistant, connection, msg) -> None:
    """Lend a guest tag: who, until when, and how the stay is watched."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/guest_session_update", vol.Required("session"): str,
                                  vol.Optional("name"): name_text, vol.Optional("end_at"): vol.Any(None, finite_float),
                                  **_OPTS})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_guest_session_update(hass: HomeAssistant, connection, msg) -> None:
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/guest_session_end", vol.Required("session"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_guest_session_end(hass: HomeAssistant, connection, msg) -> None:
    """The tag is back: the stay ends, its report is kept."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/guest_session_forget", vol.Required("session"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_guest_session_forget(hass: HomeAssistant, connection, msg) -> None:
    """Delete a finished stay now, name and report."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/guests_here"})
@websocket_api.async_response
async def ws_guests_here(hass: HomeAssistant, connection, msg) -> None:
    """The visitors in the house now, for the Atlas's corner list: {enabled, here: [{name, room}]}, each stay running
    now whose tag is here (its live present), by name, with
    the room it was last placed in (null: here, room not known yet). Guests off: enabled false, nobody. Reads only
    what the stays hold (guest_tags.async_poll keeps their live), so a screen may ask every few seconds; never creates
    the store. With Enhanced security on, names go only to an administrator (guests_get is gated for them); anyone
    else gets nobody, never a refusal, so a screen polling it shows no "admin only" message."""
    user = getattr(connection, "user", None)
    connection.send_result(msg["id"], guests_here(hass, getattr(user, "is_admin", False) is True))


WS_COMMANDS = (ws_guests_get, ws_guests_here, ws_guest_tag_mark, ws_guest_tag_unmark, ws_guest_session_start,
               ws_guest_session_update, ws_guest_session_end, ws_guest_session_forget)
__all__ = ["WS_COMMANDS", "RETENTION_CHOICES"]
