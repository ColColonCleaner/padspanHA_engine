# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Carry-along: what was placed on a floor plan, moved with it when the plan is.

This file is the bridge's part. Each handler here keeps its schema and its access rule, and forwards the command to
the engine. The engine's file of the same name (engine/padspan_engine/plan_carry.py) holds the rules and the body of
each command.
"""
from __future__ import annotations

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant

from .engine_forward import forward
# The engine's part of this module. Each name stays importable from here, for the bridge's other files.
from .engine.padspan_engine.plan_carry import (  # noqa: F401
    KINDS,
    MORE_KINDS,
    _edge_dist,
    _inside,
    attach,
    moves_between,
    write_moves,
)


@websocket_api.websocket_command({"type": "padspan_ha/plan_carry_list"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_plan_carry_list(hass: HomeAssistant, connection, msg) -> None:
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/plan_carry_apply", vol.Required("map_id"): str, vol.Required("kinds"): [vol.In(KINDS)]})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_plan_carry_apply(hass: HomeAssistant, connection, msg) -> None:
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/plan_carry_dismiss", vol.Required("map_id"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_plan_carry_dismiss(hass: HomeAssistant, connection, msg) -> None:
    """They are right where they are: the plan is no longer listed, and nothing is moved."""
    await forward(hass, connection, msg)


WS_COMMANDS = (ws_plan_carry_list, ws_plan_carry_apply, ws_plan_carry_dismiss)
