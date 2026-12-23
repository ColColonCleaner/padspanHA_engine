# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The poll's input: the device list that the snapshot build makes from the Bluetooth feed.

The legacy solver took its input from `websocket._live_snapshot(hass)`, a
function of the command handlers. The engine's solver takes it from the
function of the same name here. The function calls the source that the engine
registered in its data under DATA_SOURCE: a coroutine function that takes the
engine and gives the snapshot.

The snapshot build registers itself there when it is in the engine. Until
then, and in a replay, a test registers a source that gives a recorded input,
as the legacy harness replaced `websocket._live_snapshot`. With no source the
function raises, and the solver's poll ends with its legacy error,
`PadSpan snapshot error`.
"""
from __future__ import annotations

from typing import Any

from .const import DOMAIN

DATA_SOURCE = "live_snapshot_source"


async def _live_snapshot(engine: Any) -> dict[str, Any]:
    """The snapshot of now, from the registered source."""
    source = engine.data.get(DOMAIN, {}).get(DATA_SOURCE)
    if source is None:
        raise RuntimeError("the engine has no source for the live snapshot")
    return await source(engine)
