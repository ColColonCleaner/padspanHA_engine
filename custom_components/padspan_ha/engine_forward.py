# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The bridge's forward of a command of the engine's side to PadSpan's engine (CONVERSION_PLAN.md, section 6)."""

from __future__ import annotations

from typing import Any


async def forward(hass: Any, connection: Any, msg: dict[str, Any]) -> None:
    """Sends a command of the engine's side to PadSpan's engine, and sends the engine's reply to the client.

    The websocket handler of the command keeps its schema and its access rule, and calls this function as its whole
    body. Phase 3 writes the body of this function.
    """
    raise NotImplementedError("The forward of a command to PadSpan's engine is not written yet.")


async def send(hass: Any, name: str, data: dict[str, Any]) -> Any:
    """Sends a command of the bridge's own to PadSpan's engine, and gives the engine's reply.

    A bridge feature sends data that the engine owns this way, such as a person whom Home Assistant's entity registry
    reports as deleted (house3d_people.py). No client sent the command, so no connection gets the reply. A command
    that only the bridge sends has no websocket handler, and tools/conversion/tables/commands-added.json names each
    one. Phase 3 writes the body of this function.
    """
    raise NotImplementedError("The send of a bridge command to PadSpan's engine is not written yet.")
