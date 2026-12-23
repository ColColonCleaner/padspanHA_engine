# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""What each part of the engine gets in place of Home Assistant's object (CONVERSION_PLAN.md, section 7).

The legacy code passed `hass` to each store and each function, and it read
four things from it: the table of PadSpan's own objects, the store files, the
executor and the loop. A module that moves into the engine takes an `Engine`
in its place:

    engine.data                    PadSpan's own objects by their legacy names, as `hass.data[DOMAIN]` held them
    engine.database                the engine's database, for a Store
    engine.run_in_worker(f, ...)   runs a blocking function off the loop, as the executor did
    engine.create_task(coro)       starts a coroutine on the engine's loop
    engine.bump(event, n)          counts an occurrence, where the legacy code called the opt-in report's counter

It holds no Home Assistant object. A fact of Home Assistant reaches the engine
as an input message of the contract.
"""
from __future__ import annotations

import asyncio
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Coroutine


@dataclass
class Engine:
    """The engine's own objects and services for the modules that run in it."""

    database: sqlite3.Connection
    data_dir: Path
    config_dir: Path | None = None
    data: dict[str, Any] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)

    def bump(self, event: str, n: int = 1) -> None:
        """Counts an occurrence for the bridge's opt-in report. The bridge takes the counts, and it decides whether
        the report is on."""
        self.counts[event] = self.counts.get(event, 0) + max(1, int(n))

    async def run_in_worker(self, func: Callable[..., Any], *args: Any) -> Any:
        """Runs a blocking function on a worker thread, and gives its result."""
        return await asyncio.get_running_loop().run_in_executor(None, func, *args)

    def create_task(self, coro: Coroutine[Any, Any, Any]) -> asyncio.Task:
        """Starts a coroutine on the running loop."""
        return asyncio.get_running_loop().create_task(coro)
