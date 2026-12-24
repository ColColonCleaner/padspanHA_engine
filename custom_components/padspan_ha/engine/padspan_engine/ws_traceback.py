# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The Traceback history's three commands, from the legacy module `websocket.py`.

The module table gives the legacy `websocket.py` to the bridge, so the engine has no file of its name. This file
holds the bodies of the three commands that read the Traceback store (traceback_store.py).

- traceback_get: the frames of a time window for a replay, thinned to a largest count.
- traceback_objects: each device in the week's history.
- insights_get: the time in each room, the entries and the occupancy, from each frame of the last days.

Each handler is the body of the legacy websocket handler of the same command (command_registry.py). The legacy
file keeps each command's schema.
"""

from __future__ import annotations

import time as _time
from typing import Any

from .command_registry import command
from .const import DATA_TRACEBACK, DOMAIN
from .context import Engine


@command("padspan_ha/traceback_get")
async def traceback_get(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Return traceback position frames for playback."""
    tb = engine.data.get(DOMAIN, {}).get(DATA_TRACEBACK)
    if not tb:
        return {"frames": [], "range": {"start": 0, "end": 0, "count": 0}}
    frames, matched = await tb.async_get_frames(
        start_ts=data.get("start_ts"),
        end_ts=data.get("end_ts"),
        obj_key=data.get("obj_key"),
        max_frames=data.get("max_frames", 4000),
        with_count=True,
    )
    return {
        "frames": frames,
        # Frames the window held before evenly thinning to max_frames.
        "matched": matched,
        "range": await tb.async_get_time_range(),
    }


@command("padspan_ha/traceback_objects")
async def traceback_objects(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Return all object keys seen in traceback history."""
    tb = engine.data.get(DOMAIN, {}).get(DATA_TRACEBACK)
    if not tb:
        return {"objects": [], "range": {"start": 0, "end": 0, "count": 0}}
    return {
        "objects": await tb.async_get_object_keys(),
        "range": await tb.async_get_time_range(),
    }


@command("padspan_ha/insights_get")
async def insights_get(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Aggregate TracebackStore frames into time-in-room / entries / occupancy.

    Days is capped at 7 — TracebackStore itself only retains 7 days
    (traceback_store.py's MAX_AGE_S), so asking for more would silently
    return the same data, not a longer history.
    """
    tb = engine.data.get(DOMAIN, {}).get(DATA_TRACEBACK)
    if not tb:
        return {"objects": {}, "days": [], "dwell": {}, "entries": {}, "occupancy": {}}
    days = data.get("days", 7)
    end_ts = _time.time()
    start_ts = end_ts - days * 86400
    # Every frame, unthinned (thinning would corrupt per-day time-in-room),
    # streamed from Traceback's rows off the loop. The home's time zone comes
    # from the bridge (the Init message and the input `home`).
    tz_name = engine.home.get("time_zone") or "UTC"
    return await tb.async_dwell(start_ts, end_ts, tz_name)
