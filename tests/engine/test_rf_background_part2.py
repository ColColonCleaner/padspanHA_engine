# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Room tracking never waits for the Random Forest to train.

Replaying four hours of a real house: every automatic calibration point from
a pinned beacon (about 32 an hour) made the presence poll wait while
CalibrationStore.async_add_point trained a pure-Python Random Forest, about
25 s on a desktop. 75 results came 25-55 s late. And that house positions
with k-NN: only the "rf" positioning setting uses the forest.

Now nothing that changes the points waits for a training. With k-NN the
forest is only marked out of date; with "rf" it trains in the background, one
at a time with at most one more queued, and the coordinator matches
calibration points until it is trained. The retrain button still trains and
answers, whatever the setting.
"""

from __future__ import annotations

import asyncio
import math
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from padspan_engine.calibration_store import CalibrationStore
from padspan_engine.const import DATA_CALIBRATION, DATA_SETTINGS, DOMAIN
from padspan_engine.presence_coordinator import PresenceCoordinator
from padspan_engine.random_forest import RandomForestLocator
from tests.engine.store_fakes import train_at_once

_SCANNERS = {"sc_a": (0.0, 0.0), "sc_b": (8.0, 0.0), "sc_c": (4.0, 6.0)}


def _readings(x: float, y: float) -> list[dict]:
    out = []
    for src, (sx, sy) in _SCANNERS.items():
        rssi = -50.0 - 20.0 * math.log10(1.0 + math.hypot(x - sx, y - sy))
        out.append({"source": src, "rssi_samples": [rssi - 1, rssi, rssi + 1, rssi]})
    return out


def _point(i: int) -> dict:
    x, y = (i % 5) * 1.5, (i // 5) * 1.5
    return {"map_id": "", "x_m": x, "y_m": y, "room": f"room{i % 3}", "label": f"p{i}",
            "duration_s": 10, "scanner_readings": _readings(x, y)}


class _House:
    """Just enough Home Assistant for the calibration store: the settings, an
    executor whose forest trainings are counted (and can be held, the way a
    25 s training holds), and background tasks on the running loop."""

    def __init__(self, algorithm: str) -> None:
        self.settings = SimpleNamespace(data={"positioning_algorithm": algorithm, "beacon_auto_calibrate": True})
        self.data = {DOMAIN: {DATA_SETTINGS: self.settings}}
        self.trainings: list[list[str]] = []      # the point labels each training learnt from
        self.hold: asyncio.Event | None = None
        self.tasks: list[asyncio.Task] = []

    async def async_add_executor_job(self, fn, *args):
        if getattr(fn, "__name__", "") == "train":
            self.trainings.append(sorted(p["label"] for p in args[0]))
            if self.hold is not None:
                await self.hold.wait()
        return fn(*args)

    def async_create_background_task(self, coro, name, eager_start=True):
        task = asyncio.get_running_loop().create_task(coro, name=name)
        self.tasks.append(task)
        return task

    async def settle(self) -> None:
        """Every background training finished."""
        while any(not t.done() for t in self.tasks):
            await asyncio.gather(*self.tasks, return_exceptions=True)


def _store(house: _House, n_points: int = 0) -> CalibrationStore:
    store = CalibrationStore.__new__(CalibrationStore)
    store.engine = house
    store.store = SimpleNamespace(async_save=AsyncMock())
    store.data = {"points": [], "model": {}}
    store._rf = RandomForestLocator()
    store._model = None
    store._rf_gap_s = 0.0      # the cases below count trainings; the gap between them has its own cases at the end
    # The scheduling, counted through the executor above; the child process has its own cases (test_rf_process.py).
    store._rf_trainer = train_at_once
    for i in range(n_points):
        store.data["points"].append(store._clean_point(_point(i)))
    house.data[DOMAIN][DATA_CALIBRATION] = store
    return store


async def test_the_poll_never_waits_for_a_training() -> None:
    """The presence poll's own path: a pinned beacon's automatic point, with
    the forest's training held. It returns at once in both modes; with k-NN
    nothing trains at all."""
    for algorithm, trainings in (("knn", 0), ("rf", 1)):
        house = _House(algorithm)
        house.hold = asyncio.Event()
        store = _store(house, 5)
        hass = MagicMock()
        hass.data = house.data
        coord = PresenceCoordinator(hass)
        coord._beacon_autocal_buf = {"ble:B1": {"sc_a": [-60.0] * 3, "sc_b": [-70.0] * 3}}
        pinned = {"ble:B1": {"room": "room0", "x_m": 1.0, "y_m": 2.0, "floor_id": ""}}
        result = {"ble:B1": {"room": "room0", "address": "B1"}}
        # The training is held and never finishes: had the poll waited for it,
        # wait_for would give up. No wall-clock bound beside it (a busy CI runner
        # ran 10-30 times slower than the work takes).
        await asyncio.wait_for(
            coord._inject_beacon_calibration(time.monotonic() + 1e6, pinned, result, {}, {}), 2.0)
        assert len(store.data["points"]) == 6, algorithm
        await asyncio.sleep(0.01)
        assert len(house.trainings) == trainings, algorithm
        house.hold.set()
        await house.settle()
