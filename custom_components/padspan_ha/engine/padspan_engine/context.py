# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""What each part of the engine gets in place of Home Assistant's object (CONVERSION_PLAN.md, section 7).

The legacy code passed `hass` to each store and each function. A module that
moves into the engine takes an `Engine` in its place. Where the engine can give
what the legacy line read, it gives it under the same name, so the line keeps
its shape and only the object's name changes:

    engine.data                           as `hass.data`: `engine.data[DOMAIN]` holds PadSpan's own objects by their
                                          legacy names, so `x.data.get(DOMAIN, {}).get(DATA_SETTINGS)` reads as it did
    engine.states                         as `hass.states`, from the input message `entity_states` (ha_views.py)
    engine.areas                          as Home Assistant's area registry, from the input message `areas`
    engine.floors, devices, entities      as the floor, device and entity registries. A moved line reaches each one as
                                          it did, through `area_registry.async_get(engine)` and the like (ha_views.py)
    engine.config_entries                 as `hass.config_entries` for `async_entries(domain)`. An entry holds its id,
                                          its title and the few data keys that the contract allows, never a secret
    engine.bus.async_fire(type, data)     an event for Home Assistant's bus. The bridge fires it, for a type that the
                                          contract's BUS_EVENTS names
    engine.async_add_executor_job(f, ..)  runs a blocking function off the loop, as the executor did
    engine.async_create_task(coro)        starts a coroutine on the engine's loop
    engine.async_create_background_task(coro, name)   the same, for a task that nothing waits for
    engine.loop                           the engine's asyncio loop, as `hass.loop`

What has no legacy name:

    engine.database                the engine's database, for a Store
    engine.data_dir, config_dir    the engine's data folder, and Home Assistant's config folder once the bridge named it
    engine.bump(event, n)          counts an occurrence, where the legacy code called the opt-in report's counter
    engine.bridge.ask(type, data)  asks the bridge for an act on Home Assistant, and gives its result (bridge_calls.py)

It holds no Home Assistant object. A fact of Home Assistant reaches the engine
as an input message of the contract.
"""
from __future__ import annotations

import asyncio
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Coroutine

from .bridge_calls import BridgeCalls
from .contract import messages
from .ha_views import Areas, ConfigEntries, Devices, Entities, Floors, States


class Bus:
    """As `hass.bus`, for the one call that the legacy rules make: `async_fire`.

    An event waits in `outbox` until the engine's process sends it to the bridge, which fires it on Home Assistant's
    bus (contract/messages.py, Event). A replay reads `outbox` as the record of what the rules fired. A type that
    the contract's BUS_EVENTS does not name is refused and counted, because the bridge would not fire it.
    """

    def __init__(self) -> None:
        self.outbox: list[messages.Event] = []
        self.refused: dict[str, int] = {}
        # The engine's process sets it, so an event that a task fires between two frames goes out at once.
        self.on_waiting: Callable[[], None] | None = None

    def async_fire(self, event_type: str, event_data: dict[str, Any] | None = None) -> None:
        if event_type not in messages.BUS_EVENTS:
            self.refused[str(event_type)] = self.refused.get(str(event_type), 0) + 1
            return
        self.outbox.append(messages.Event(type=event_type, data=dict(event_data or {})))
        if self.on_waiting is not None:
            self.on_waiting()

    def take(self) -> list[messages.Event]:
        """Each event that waits, in the order of its firing. The outbox is empty after it."""
        events, self.outbox = self.outbox, []
        return events


@dataclass
class Engine:
    """The engine's own objects and services for the modules that run in it."""

    database: sqlite3.Connection
    data_dir: Path
    config_dir: Path | None = None
    data: dict[str, Any] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)
    # Home Assistant's own settings, by the contract's HOME_INPUT_KEYS: the time zone, the unit system, the language,
    # the home's place and country, and the time when PadSpan came up in Home Assistant. The Init message and the input
    # message `home` fill it (inputs.py).
    home: dict[str, Any] = field(default_factory=dict)
    states: States = field(default_factory=States)
    areas: Areas = field(default_factory=Areas)
    floors: Floors = field(default_factory=Floors)
    devices: Devices = field(default_factory=Devices)
    entities: Entities = field(default_factory=Entities)
    config_entries: ConfigEntries = field(default_factory=ConfigEntries)
    bus: Bus = field(default_factory=Bus)
    bridge: BridgeCalls = field(default_factory=BridgeCalls)
    background_tasks: set[asyncio.Task] = field(default_factory=set)
    bound_loop: asyncio.AbstractEventLoop | None = None

    @property
    def loop(self) -> asyncio.AbstractEventLoop:
        """The engine's loop. The engine runs one loop, and each legacy read of `hass.loop` runs on it.

        A legacy rule also reads it from a worker thread, for `call_soon_threadsafe`. No loop runs in that thread, so
        the engine gives the loop that `bind_loop` kept. Code on the loop gets the running loop.
        """
        try:
            return asyncio.get_running_loop()
        except RuntimeError:
            if self.bound_loop is None:
                raise
            return self.bound_loop

    def bind_loop(self) -> None:
        """Keeps the running loop as the engine's loop, for a read from a worker thread. The engine's process calls
        it at its start."""
        self.bound_loop = asyncio.get_running_loop()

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

    async def async_add_executor_job(self, func: Callable[..., Any], *args: Any) -> Any:
        """The legacy name of run_in_worker."""
        return await self.run_in_worker(func, *args)

    def async_create_task(self, coro: Coroutine[Any, Any, Any], name: str | None = None) -> asyncio.Task:
        """The legacy name of create_task. A task takes the name that the legacy call gave it."""
        return asyncio.get_running_loop().create_task(coro, name=name)

    def async_create_background_task(self, coro: Coroutine[Any, Any, Any], name: str) -> asyncio.Task:
        """The legacy name for a task that nothing waits for, such as the forest's training. The engine keeps the
        task until it ends, because the loop holds a task by a weak reference alone."""
        task = asyncio.get_running_loop().create_task(coro, name=name)
        self.background_tasks.add(task)
        task.add_done_callback(self.background_tasks.discard)
        return task
