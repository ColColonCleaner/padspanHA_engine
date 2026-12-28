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
import logging
import math
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from padspan_engine import snapshot_builder as SB
from padspan_engine.calibration_store import CalibrationStore
from padspan_engine.const import DATA_CALIBRATION, DATA_SETTINGS, DOMAIN
from padspan_engine.random_forest import RandomForestLocator
from padspan_engine.ws_common import _DATA_SNAPSHOT_CACHE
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


# ── k-NN, the default: nothing trains ────────────────────────────────────────

async def test_with_knn_a_point_added_trains_nothing_and_returns_at_once() -> None:
    house = _House("knn")
    house.hold = asyncio.Event()            # a training would never finish
    store = _store(house, 6)
    saved = await asyncio.wait_for(store.async_add_point(_point(6)), 2.0)
    assert saved["label"] == "p6"
    await asyncio.sleep(0)
    assert house.trainings == [] and house.tasks == []
    assert store.rf_stale and not store.rf_trained
    assert store.rf_state == "not_used"


async def test_with_knn_no_automatic_change_trains() -> None:
    """Trimmed, deleted, a room walk, moved, a map cleared, start-up: all
    automatic, none trains with k-NN. The forest is marked out of date."""
    house = _House("knn")
    store = _store(house, 6)
    before = store._rf_changes
    pid = store.data["points"][0]["id"]
    assert await store.async_delete_point(pid)
    assert await store.async_move_points({store.data["points"][0]["id"]: (2.0, 2.0)}) == 1
    for i in range(2):
        p = store._clean_point({**_point(10 + i), "label": "[auto] tag", "device_id": "tag"})
        store.data["points"].append(p)
    added = await store.async_add_point({**_point(12), "label": "[auto] tag", "device_id": "tag"}, auto_cap=1)
    assert [p["id"] for p in store.data["points"] if p["device_id"] == "tag"] == [added["id"]]
    await store.async_clear_map("")
    store.rf_train_if_used()                 # start-up
    await asyncio.sleep(0)
    assert house.trainings == [] and house.tasks == []
    assert store._rf_changes > before and store.rf_stale


# ── "rf": in the background, coalesced ───────────────────────────────────────

async def test_with_rf_add_point_returns_before_the_training_finishes() -> None:
    house = _House("rf")
    house.hold = asyncio.Event()
    store = _store(house, 5)
    await asyncio.wait_for(store.async_add_point(_point(5)), 2.0)
    await asyncio.sleep(0.01)
    assert len(house.trainings) == 1 and store.rf_training
    assert store.rf_state == "training"
    house.hold.set()
    await house.settle()
    assert store.rf_trained and not store.rf_stale and store.rf_state == "ready"


async def test_with_rf_many_points_make_at_most_two_trainings_and_the_last_has_them_all() -> None:
    house = _House("rf")
    house.hold = asyncio.Event()
    store = _store(house, 5)
    await store.async_add_point(_point(5))
    await asyncio.sleep(0.01)                # the first training is under way
    for i in range(6, 26):
        await asyncio.wait_for(store.async_add_point(_point(i)), 2.0)
        await asyncio.sleep(0)
    assert len(house.trainings) == 1
    house.hold.set()
    await house.settle()
    assert len(house.trainings) == 2
    assert house.trainings[-1] == sorted(f"p{i}" for i in range(26))
    assert store.rf_trained and not store.rf_stale
    assert len(store._rf._points) == 26


async def test_the_poll_adding_then_trimming_makes_one_training() -> None:
    house = _House("rf")
    store = _store(house, 5)
    for i in range(3):
        store.data["points"].append(store._clean_point({**_point(10 + i), "label": "[auto] tag", "device_id": "tag"}))
    await store.async_add_point({**_point(20), "label": "[auto] tag", "device_id": "tag"}, auto_cap=3)
    await house.settle()
    assert len(house.trainings) == 1
    assert house.trainings[0].count("[auto] tag") == 3
    assert not store.rf_stale


async def test_unloading_during_a_training_is_clean(caplog) -> None:
    """Home Assistant cancels background tasks when it stops; a reload leaves
    the store (and its training) as it is. Cancelled mid-training: nothing is
    logged, the old forest stays, and the next change trains again."""
    house = _House("rf")
    house.hold = asyncio.Event()
    store = _store(house, 5)
    await store.async_add_point(_point(5))
    await asyncio.sleep(0.01)
    assert store.rf_training
    with caplog.at_level(logging.DEBUG):
        for t in house.tasks:
            t.cancel()
        await asyncio.gather(*house.tasks, return_exceptions=True)
    assert not store.rf_training and store.rf_stale and not store.rf_trained
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]
    house.hold.set()
    await store.async_add_point(_point(6))
    await house.settle()
    assert store.rf_trained and not store.rf_stale


async def test_a_failed_training_stops_and_positioning_keeps_knn() -> None:
    house = _House("rf")
    store = _store(house, 5)
    with patch.object(RandomForestLocator, "train", side_effect=RuntimeError("boom")):
        store.rf_points_changed()
        await house.settle()
    assert len(house.tasks) == 1 and not store.rf_trained and store.rf_stale
    assert store.rf_state == "not_trained"


async def test_an_older_training_finishing_last_does_not_replace_a_newer_one() -> None:
    house = _House("rf")
    first = house.hold = asyncio.Event()
    store = _store(house, 5)
    store.rf_points_changed()
    await asyncio.sleep(0.01)                   # the background training learns 5 points, held
    store.data["points"].append(store._clean_point(_point(5)))
    store.rf_points_changed()
    house.hold = None                           # the retrain button's training is not held
    await store._async_train_rf()
    assert len(store._rf._points) == 6 and not store.rf_stale
    first.set()                                 # the older one finishes last
    await house.settle()
    assert [len(t) for t in house.trainings] == [5, 6]
    assert len(store._rf._points) == 6 and not store.rf_stale


async def test_clear_all_leaves_no_old_forest() -> None:
    house = _House("rf")
    house.hold = asyncio.Event()
    store = _store(house, 6)
    store.rf_points_changed()
    await asyncio.sleep(0.01)
    await store.async_clear_all()
    house.hold.set()
    await house.settle()
    assert not store.rf_trained and not store.rf_stale


# ── The gap between background trainings (T0389) ─────────────────────────────
# The owner's house, 2026-12-16: automatic points about every 23 s kept the forest training without a pause, and
# Home Assistant's watchdog restarted it 6 times in 2 hours. The background trainings start _rf_gap_s apart.

async def test_points_inside_the_gap_wait_for_it_then_train_once() -> None:
    house = _House("rf")
    store = _store(house, 5)
    store._rf_gap_s = 0.3
    await store.async_add_point(_point(5))
    await asyncio.sleep(0.05)
    assert len(house.trainings) == 1                       # the first one at once
    for i in range(6, 12):
        await store.async_add_point(_point(i))
    await asyncio.sleep(0.05)
    assert len(house.trainings) == 1 and store.rf_stale   # the new points wait for the gap
    await house.settle()
    assert len(house.trainings) == 2 and house.trainings[-1] == sorted(f"p{i}" for i in range(12))
    assert not store.rf_stale


async def test_a_wait_in_the_gap_is_not_a_training_and_an_asked_for_model_does_not_wait_it_out() -> None:
    """tests_ha found it in a real Home Assistant: after a training, the queued one waits out the gap, and the panel
    said "training" all that time, and Calibration's model waited up to _rf_gap_s for it."""
    house = _House("rf")
    store = _store(house, 5)
    store._rf_gap_s = 600.0
    await store.async_add_point(_point(5))
    await house.settle()
    await store.async_add_point(_point(6))
    await asyncio.sleep(0.05)
    assert store._rf_task_alive() and store.rf_stale          # queued: it waits out the gap
    assert not store.rf_training and store.rf_state == "ready"
    await asyncio.wait_for(store.async_rf_settled(), 2.0)     # asked for: trained now, not in 600 s
    assert not store.rf_stale and len(house.trainings) == 2
    for t in house.tasks:
        t.cancel()
    await asyncio.gather(*house.tasks, return_exceptions=True)


async def test_switching_to_rf_or_the_retrain_button_is_not_held_by_the_gap() -> None:
    house = _House("rf")
    store = _store(house, 5)
    store._rf_gap_s = 600.0
    await store.async_add_point(_point(5))
    await house.settle()
    assert len(house.trainings) == 1
    await store.async_add_point(_point(6))
    await asyncio.sleep(0.05)
    assert len(house.trainings) == 1                       # held: 600 s
    for t in house.tasks:
        t.cancel()
    await asyncio.gather(*house.tasks, return_exceptions=True)
    store.rf_train_if_used()                               # a switch to "rf", or a start
    await asyncio.sleep(0.05)
    assert len(house.trainings) == 2
    await store._async_train_rf()                          # the retrain button
    assert len(house.trainings) == 3


# ── What the panel is told ───────────────────────────────────────────────────

async def _snapshot_calibration(house: _House) -> dict:
    """screen_copy on an empty build in the cache, in the house of the calibration store."""
    house.data[DOMAIN][_DATA_SNAPSHOT_CACHE] = (
        time.monotonic(), {"objects": {"list": []}, "ble": {"advertisements": [], "radios": []}})
    return await SB.screen_copy(house)


async def test_the_snapshot_says_what_the_forest_is_doing() -> None:
    for algorithm, want in (("knn", "not_used"), ("rf", "ready")):
        house = _House(algorithm)
        store = _store(house, 6)
        store.rf_train_if_used()
        await house.settle()
        cs = (await _snapshot_calibration(house))["calibration_status"]
        assert cs["rf_state"] == want, algorithm
        assert cs["rf_trained"] is (algorithm == "rf")
