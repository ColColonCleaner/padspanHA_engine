# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Runs the engine's solver on each recorded poll of a reference set, and takes a record after each (CONVERSION_PLAN.md, section 13).

The legacy harness ran one real poll of the legacy solver for each interval of
a scenario, and `tools/write_sets.py` wrote three things that this module
reads:

    polls.jsonl    the input of each poll: the device list and the feed's snapshot
    script.jsonl   its `tick` lines give the two clock readings of each poll
    inputs.json    the settings, and what the harness's stand-ins held and did: the house model, the calibration
                   store, the learning store and the resolver of private addresses

`replay_solver` makes the engine's class `PresenceCoordinator` with stand-ins
that hold and do the same, gives it each recorded input at the recorded clock
readings, and takes a record after each poll with `recorder.py`. The engine's
solver did what the legacy solver did when each record equals the line of
`records.jsonl` for its poll.

What the stand-ins do is the harness's choice, and each one here does that and
no more:

    the model          gives the recorded values, and each of its writers does nothing
    the stores         save nothing
    a worker job       runs at once on the loop, as in the harness's house
    a new point's id   counts up from 1, and its date is the scenario's clock
    the bridge         is absent: each request is refused at once, and each event for the bus is kept

The harness's two walks gave the solver a mock for Home Assistant, on which a
worker job cannot run. The engine's solver gives the legacy records in those
walks with a worker job that runs, so no walk depends on it.
"""
from __future__ import annotations

import asyncio
import copy
import json
import sys
from contextlib import ExitStack
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable
from unittest.mock import patch

from padspan_engine import adaptive_store, calibration_store, live_snapshot, presence_coordinator, private_ble_resolver
from padspan_engine.const import DATA_ADAPTIVE, DATA_CALIBRATION, DATA_MODEL, DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.model_store import room_from_geometry
from padspan_engine.storage import db
from tests.engine.reference import replay
from tests.engine.reference.recorder import Recorder, line, plain, short

MODEL_COPIES = ("beacon_positions_m", "room_geometry_m", "scanner_positions_m", "scanner_absolute_z_m", "floor_base_elevations_m",
                "floor_stack_index", "rf_barriers_m", "adjacency")


class ReplayClock:
    """The scenario's clock, with the names of the `time` module that the solver reads. The legacy harness pointed
    each clock of the poll's path at one simulated clock, and a script's `tick` line holds its two readings."""

    def __init__(self) -> None:
        self.monotonic_s = 0.0
        self.wall_s = 0.0

    def set(self, now: float, wall: float) -> None:
        self.monotonic_s, self.wall_s = now, wall

    def monotonic(self) -> float:
        return self.monotonic_s

    def time(self) -> float:
        return self.wall_s

    def perf_counter(self) -> float:
        """The solver takes a duration alone from this clock, and the simulated clock stands still in a poll."""
        return self.monotonic_s

    thread_time = perf_counter

    def now(self) -> datetime:
        return datetime.fromtimestamp(self.wall_s, tz=timezone.utc)

    def now_iso(self) -> str:
        return self.now().replace(microsecond=0).isoformat()


class RecordedModel:
    """The house model of a scenario, as the legacy harness's stand-in gave it. It has a method that the harness's
    stand-in had, and no other, because the solver asks whether the model has some of them."""

    def __init__(self, values: dict[str, Any]) -> None:
        self._values = values
        self.data = copy.deepcopy(values["data"])
        for name in MODEL_COPIES:
            setattr(self, name, self._copy_of(name))
        if values["floors_status"] is not None:
            self.fabric = SimpleNamespace(floors_status=self._copy_of("floors_status"))
        if values["room_meta"] is not None:
            self.room_meta = self._copy_of("room_meta")
        if values["metres_to_map_frac"] != "absent":
            self.metres_to_map_frac = self._conversion(values["metres_to_map_frac"])
        if values["map_frac_to_metres"] != "absent":
            self.map_frac_to_metres = self._conversion(values["map_frac_to_metres"])
        for name in values["writers"]:
            setattr(self, name, self._writer)

    def _copy_of(self, name: str):
        """A method that gives a new copy of a recorded value at each call, as the harness made a new object."""
        return lambda: copy.deepcopy(self._values[name])

    @staticmethod
    def _conversion(recorded: dict[str, list[float]] | None):
        if recorded is None:
            return lambda x, y, map_id: None
        if "divide" in recorded:
            by_x, by_y = recorded["divide"]
            return lambda x, y, map_id: (x / by_x, y / by_y)
        by_x, by_y = recorded["multiply"]
        return lambda x, y, map_id: (x * by_x, y * by_y)

    @staticmethod
    async def _writer(*_args: Any, **_named: Any) -> None:
        return None

    def sync_mode(self) -> Any:
        return self._values["sync_mode"]

    def get_scanner_mappings(self) -> tuple:
        return tuple(copy.deepcopy(self._values["get_scanner_mappings"]))

    def room_centroids_m(self) -> dict[str, tuple]:
        return {room: tuple(value) for room, value in self._values["room_centroids_m"].items()}

    def beacon_room_from_geometry(self, x_m: float, y_m: float, floor_id: str) -> str:
        return room_from_geometry(self.room_geometry_m(), x_m, y_m, floor_id)


class RecordedResolver:
    """The resolver of private addresses, as the harness's stand-in answered."""

    def __init__(self, recorded: dict[str, Any]) -> None:
        self._has = bool(recorded["has_devices"])
        self._known = {address.upper() for address in recorded["addresses"]}
        self._answer = recorded["answer"]

    def has_devices(self) -> bool:
        return self._has

    def resolve_address(self, address: str) -> dict[str, Any] | None:
        return dict(self._answer) if address.upper() in self._known else None


class _CountedIds:
    """The `os` module for the calibration store, with random bytes that count up from 1. A new calibration point's
    id is random bytes, and the harness gave them from a counter so that a run writes the same points each time."""

    def __init__(self) -> None:
        self._count = 0

    def urandom(self, n: int) -> bytes:
        self._count += 1
        return self._count.to_bytes(n, "big")

    def __getattr__(self, name: str) -> Any:
        return getattr(sys.modules["os"], name)


async def _save_nothing(_data: Any) -> None:
    return None


def _calibration(engine: Engine, model: Any, data: dict[str, Any]) -> Any:
    store = calibration_store.CalibrationStore.__new__(calibration_store.CalibrationStore)
    store.engine = engine
    store.store = SimpleNamespace(async_save=_save_nothing)
    store.data = copy.deepcopy(data)
    store._rf = calibration_store.RandomForestLocator()
    store._model = model
    return store


def _adaptive(engine: Engine, data: dict[str, Any]) -> Any:
    store = adaptive_store.AdaptiveStore.__new__(adaptive_store.AdaptiveStore)
    store.engine, store.store, store.data = engine, SimpleNamespace(async_save=_save_nothing), copy.deepcopy(data)
    return store


@dataclass
class SolverRun:
    """What a replay gives: the records, and what the solver handed to the bridge, which the legacy records lack."""

    records: list[dict[str, Any]] = field(default_factory=list)
    # Each event for Home Assistant's bus, with the number of the poll that fired it, from 1.
    bus_events: list[tuple[int, messages.Event]] = field(default_factory=list)
    refused_events: dict[str, int] = field(default_factory=dict)
    # Each request to the bridge. The replay has no bridge, and it refuses each one.
    requests: list[messages.Request] = field(default_factory=list)
    # `poll_end` of the class after each poll: what the bridge's features at a poll's end take beside the result.
    poll_ends: list[dict[str, Any]] = field(default_factory=list)
    # Each attribute that the class's object held when the run ended.
    attributes: set[str] = field(default_factory=set)
    # What the caller's `after_poll` gave after each poll, when the caller gave one.
    after_poll: list[Any] = field(default_factory=list)

    def lines(self) -> list[str]:
        """Each record as a line of `records.jsonl`."""
        return [line(record) for record in self.records]


def replay_solver(folder: Path, data_dir: Path, polls: int | None = None,
                  after_poll: Callable[[int, Any, dict[str, Any]], Any] | None = None) -> SolverRun:
    """The record of each poll of the set in `folder`, from the engine's solver. `polls` stops after that many.

    `after_poll` runs after each poll's record, on the scenario's clock, with the poll's number from 1, the solver and
    the poll's result. It must leave the solver as it found it, because the next poll's record reads the solver.
    SolverRun.after_poll keeps what it gives."""
    inputs = json.loads((folder / "inputs.json").read_text(encoding="utf-8"))
    ticks = [value for kind, value in replay.read_script(folder / "script.jsonl") if kind == "tick"]
    given = (folder / "polls.jsonl").read_text(encoding="utf-8").splitlines()
    if len(ticks) != len(given):
        raise replay.ScriptError(f"{folder} holds {len(ticks)} tick lines and {len(given)} poll inputs")
    clock = ReplayClock()
    connection = db.open_database(data_dir / db.DATABASE_NAME)
    engine = Engine(database=connection, data_dir=data_dir)
    held = engine.data[DOMAIN] = {DATA_SETTINGS: SimpleNamespace(data=dict(inputs["settings"]))}
    model = RecordedModel(inputs["model"]) if inputs["model"] is not None else None
    if model is not None:
        held[DATA_MODEL] = model
    calibration = _calibration(engine, model, inputs["calibration"]) if inputs["calibration"] is not None else None
    if calibration is not None:
        held[DATA_CALIBRATION] = calibration
    learned = _adaptive(engine, inputs["adaptive"]) if inputs["adaptive"] is not None else None
    if learned is not None:
        held[DATA_ADAPTIVE] = learned
    resolver = RecordedResolver(inputs["resolver"])
    snapshot: list[Any] = [None]

    async def _source(_engine: Engine) -> Any:
        return snapshot[0]

    async def _get_resolver(_engine: Engine) -> RecordedResolver:
        return resolver

    async def _job_at_once(function, *args):
        return function(*args)

    held[live_snapshot.DATA_SOURCE] = _source
    engine.async_add_executor_job = _job_at_once  # type: ignore[method-assign]
    engine.bridge.handler = lambda _type, _data: messages.Result(ok=False, error="the replay has no bridge")
    run = SolverRun()
    loop = asyncio.new_event_loop()
    engine.bound_loop = loop
    poll_s = float(inputs["settings"]["presence_poll_interval_s"])
    with ExitStack() as patches:
        patches.enter_context(patch.object(presence_coordinator, "time", clock))
        patches.enter_context(patch.object(private_ble_resolver, "get_resolver", _get_resolver))
        patches.enter_context(patch.object(calibration_store, "os", _CountedIds()))
        patches.enter_context(patch.object(calibration_store, "_now_iso", clock.now_iso))
        patches.enter_context(patch.object(adaptive_store, "time", clock))
        patches.enter_context(patch.object(adaptive_store, "_now_iso", clock.now_iso))
        coordinator = presence_coordinator.PresenceCoordinator(engine)
        coordinator.update_interval = timedelta(seconds=poll_s)
        coordinator._pending_room_changes = []
        recorder = Recorder(coordinator, clock)
        run.records = recorder.polls
        try:
            for number, (tick, text) in enumerate(list(zip(ticks, given))[:polls], start=1):
                clock.set(tick["now"], tick["wall"])
                snapshot[0] = json.loads(text)
                points_before = len(calibration.data["points"]) if calibration is not None else 0
                result = loop.run_until_complete(coordinator._async_update_data())
                record = recorder.take(result)
                if calibration is not None:
                    record["saved_points"] = plain(calibration.data["points"][points_before:])
                    record["calibration_points"] = len(calibration.data["points"])
                if learned is not None:
                    record["learned"] = short(learned.data)
                run.bus_events.extend((number, event) for event in engine.bus.take())
                run.poll_ends.append(copy.deepcopy(getattr(coordinator, "poll_end", None)))
                if after_poll is not None:
                    run.after_poll.append(after_poll(number, coordinator, result))
            if learned is not None and recorder.polls and (polls is None or polls >= len(given)):
                recorder.polls[-1]["learned_in_all"] = plain(learned.data)
        finally:
            coordinator.shutdown_compute_executor()
            loop.close()
            connection.close()
        run.requests = list(engine.bridge.asked)
        run.refused_events = dict(engine.bus.refused)
        run.attributes = set(vars(coordinator))
    return run
