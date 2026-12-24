# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Setup checks shared by the opt-in report and the Overview's accuracy tips.

The report's own health checks found (2026-10-28, pad.traks.ca) that most
multi-floor homes skip three setup steps: 39% leave every floor at the
default height, 30% leave every receiver at the same height, 28% never give
a plan a real-world scale. The Overview now says so, quietly, to the person
who can fix it (padspan_ha/setup_tips); the same rules decide both, here.

Also counted for the report: rooms on one floor drawn over each other (a
hand-drawn outline slightly past its wall; one home's Garage and Laundry overlap
17 cm), and the stairs in Live Aboard's file. The report sends only how many
rooms overlap; Mapping's Edit and Layout name them to the person drawing
(2026-11-18, padspan_ha/rooms_overlap), by the same rule.

The rules are in the engine package's setup_checks.py. This file keeps the
three websocket handlers and the read of the 3D file's store. The engine's
file holds the body of `rooms_overlap`: its handler here keeps its schema, and
forwards the command to the engine. It also holds the bodies of the two reads
`setup_tips` and `setup_phones`, which the topic `setup` gives: their handlers
here call the engine's functions until Phase 3 removes the reads, and the
handler of `setup_tips` keeps the rule that only an administrator gets a tip.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant

from .const import DATA_HOUSE3D, DOMAIN
from .engine_forward import forward
# The engine's part of this module (the engine package's setup_checks.py). Each name stays importable from here,
# for this file's own code and for the bridge's other files.
from .engine.padspan_engine.setup_checks import (  # noqa: F401
    OVERLAP_M,
    SETUP_STEPS,
    SHAPE_OFF,
    TIPS,
    _edge_dist,
    _inside,
    _num,
    _poly,
    _reaches_into,
    clean_setup_progress,
    floor_has_height,
    overlapping_pairs,
    phones_tracked,
    plans_out_of_shape,
    rooms_overlapping,
    setup_phones_get,
    setup_tips,
    setup_tips_get,
    stairs_summary,
)


def house3d_pieces(hass: HomeAssistant) -> Any:
    """The 3D file's pieces, if Live Aboard's file is loaded (it loads on first
    use), else None: nothing is read from disk for this."""
    store = hass.data.get(DOMAIN, {}).get(DATA_HOUSE3D)
    data = getattr(store, "data", None)
    return data.get("pieces") if isinstance(data, dict) else None


@websocket_api.websocket_command({"type": "padspan_ha/setup_tips"})
@websocket_api.async_response
async def ws_setup_tips(hass: HomeAssistant, connection, msg) -> None:
    """The accuracy tips for the Overview: {tips: [ids that apply and are not
    hidden]}. Administrators only (they can make the fix); empty for anyone
    else, and with every tip hidden ("all")."""
    user = getattr(connection, "user", None)
    if not (user and getattr(user, "is_admin", False)):
        connection.send_result(msg["id"], {"tips": []})
        return
    connection.send_result(msg["id"], setup_tips_get(hass))


@websocket_api.websocket_command({
    "type": "padspan_ha/rooms_overlap",
    vol.Required("rooms"): vol.All(dict, vol.Length(max=1000)),
})
@websocket_api.async_response
async def ws_rooms_overlap(hass: HomeAssistant, connection, msg) -> None:
    """Which rooms are drawn over each other, for Mapping's Edit and Layout
    (2026-11-18: the report counted them and nobody was told). The outlines
    sent, one floor's, in metres ({room: [[x, y], ...]}, unsaved drafts
    included), by the report's own rule (overlapping_pairs): {pairs: [[room,
    room], ...]}. Reads and writes nothing, so anyone may ask."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/setup_phones"})
@websocket_api.async_response
async def ws_setup_phones(hass: HomeAssistant, connection, msg) -> None:
    """Setup's "Track your phone or watch" step: the phones and watches PadSpan follows as someone's
    (phones_tracked), {phones: [{name, how}]}. Reads and writes nothing else, so anyone may ask."""
    connection.send_result(msg["id"], await setup_phones_get(hass))


WS_COMMANDS = (ws_setup_tips, ws_rooms_overlap, ws_setup_phones)
