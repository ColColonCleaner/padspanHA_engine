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

The case of what the screen copy says of the forest (snapshot_builder.screen_copy) is in
tests/engine/test_rf_background.py. The cases of the retrain button and of Compute, the commands
`calibration_retrain_rf` and `calibration_compute_model`, are in tests/engine/test_ws_calibration.py. The cases of
the settings command's switch to "rf" and of an excluded receiver are in tests/engine/test_ws_settings_set_rules.py.
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from custom_components.padspan_ha.calibration_store import CalibrationStore, train_in_executor
from custom_components.padspan_ha.const import DATA_CALIBRATION, DATA_SETTINGS, DOMAIN
from custom_components.padspan_ha.presence_coordinator import PresenceCoordinator
from custom_components.padspan_ha.random_forest import RandomForestLocator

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
    store.hass = house
    store.store = SimpleNamespace(async_save=AsyncMock())
    store.data = {"points": [], "model": {}}
    store._rf = RandomForestLocator()
    store._model = None
    store._rf_gap_s = 0.0      # the cases below count trainings; the gap between them has its own cases at the end
    # The scheduling, counted through the executor above; the child process has its own cases (test_rf_process.py).
    store._rf_trainer = train_in_executor
    for i in range(n_points):
        store.data["points"].append(store._clean_point(_point(i)))
    house.data[DOMAIN][DATA_CALIBRATION] = store
    return store


# ── Asked for: the retrain button and Compute ────────────────────────────────

# ── What the panel is told ───────────────────────────────────────────────────

async def _fabric_rf_check(house: _House) -> dict:
    from custom_components.padspan_ha.ws_fabric import ws_fabric_health
    hass = MagicMock()
    hass.data = house.data
    hass.states.async_all = MagicMock(return_value=[])
    conn = MagicMock()
    await ws_fabric_health(hass, conn, {"id": 1})
    return next(c for c in conn.send_result.call_args.args[1]["checks"] if c["name"] == "RF Model")


async def test_the_health_check_says_not_used_with_knn_and_is_not_a_fault() -> None:
    house = _House("knn")
    _store(house, 6)
    check = await _fabric_rf_check(house)
    assert check["ok"] is True and check["value"] == "not used"
    assert "k-NN" in check["detail"]


async def test_the_health_check_with_rf_training_ready_and_too_few_points() -> None:
    house = _House("rf")
    house.hold = asyncio.Event()
    store = _store(house, 6)
    store.rf_train_if_used()
    await asyncio.sleep(0.01)
    check = await _fabric_rf_check(house)
    assert (check["ok"], check["value"]) == (True, "training")
    house.hold.set()
    await house.settle()
    check = await _fabric_rf_check(house)
    assert (check["ok"], check["value"]) == (True, "metres")
    few = _House("rf")
    _store(few, 2).rf_train_if_used()
    await few.settle()
    check = await _fabric_rf_check(few)
    assert (check["ok"], check["value"]) == (False, "not trained")
