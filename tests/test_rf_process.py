# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The random forest trains in a child process (rf_process.py, rf_worker.py), so that its pure-Python training holds
no lock in Home Assistant.

On the house's NAS, an executor training on 1,395 points stopped Home Assistant from answering for about 3 minutes,
about every 20 minutes (Projects T0395 A055, T0389). Each piece is tested on its own, in this process: no test here
starts a process (the operator, 2026-12-17: a unit test does not run across processes). The child process is a
stand-in that runs the worker's own main() on the request it is sent."""

from __future__ import annotations

import asyncio
import inspect
import io
import json
import logging
import math
import random
import re
import sys
from types import SimpleNamespace

import pytest

from custom_components.padspan_ha import rf_process as RP
from custom_components.padspan_ha import rf_worker as RW
from custom_components.padspan_ha.calibration_store import CalibrationStore, train_in_executor
from custom_components.padspan_ha.random_forest import RandomForestLocator

_SCANNERS = {f"sc_{i}": (float(i % 4) * 4.0, float(i // 4) * 4.0) for i in range(8)}


def _points(n: int, seed: int = 1) -> list[dict]:
    rng = random.Random(seed)
    out = []
    for i in range(n):
        x, y = rng.uniform(0, 12), rng.uniform(0, 4)
        reads = [{"source": s, "mean_rssi": -50.0 - 22.0 * math.log10(1.0 + math.hypot(x - sx, y - sy)) + rng.gauss(0, 2)}
                 for s, (sx, sy) in _SCANNERS.items() if rng.random() < 0.85]
        out.append({"x_m": x, "y_m": y, "room": f"r{int(x // 4)}", "floor_id": "main", "map_id": "m",
                    "scanner_readings": reads})
    return out


_QUERIES = [{s: -60.0 - 3 * k for k, s in enumerate(list(_SCANNERS)[j:j + 5])} for j in range(4)]


def _same(a: RandomForestLocator, b: RandomForestLocator) -> bool:
    return all(a.predict(q) == b.predict(q) for q in _QUERIES)


class _Hass:
    async def async_add_executor_job(self, fn, *args):
        return fn(*args)


def _worker(body: bytes, monkeypatch) -> tuple[int, bytes]:
    """rf_worker.main on `body` as its stdin: its exit code and its stdout."""
    out = io.StringIO()
    with monkeypatch.context() as m:
        m.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(body)))
        m.setattr(sys, "stdout", out)
        m.setattr(RW, "lower_priority", lambda: None)     # the child's own; never this process's priority
        try:
            code = RW.main()
        except Exception:  # noqa: BLE001 - a child that fails exits non-zero
            code = 1
    return code, out.getvalue().encode("utf-8")


class _Proc:
    """A stand-in child: the worker's main() on what it is sent; or an exit code; or no answer at all."""

    def __init__(self, monkeypatch, code=None, err=b"", hang=False):
        self.mp, self.code, self.err, self.hang = monkeypatch, code, err, hang
        self.returncode = None
        self.killed = False

    async def communicate(self, body):
        if self.hang:
            await asyncio.sleep(3600)
        if self.code is None:
            self.returncode, out = _worker(body, self.mp)
            return out, b""
        self.returncode = self.code
        return b"", self.err

    def kill(self):
        self.killed = True
        self.returncode = -9

    async def wait(self):
        return self.returncode


def _start(monkeypatch, proc):
    started = []

    async def _exec(*argv, **kw):
        started.append(argv)
        return proc
    monkeypatch.setattr(RP.asyncio, "create_subprocess_exec", _exec)
    return started


def test_the_worker_lowers_its_priority_first_and_goes_on_where_it_cannot(monkeypatch) -> None:
    steps = []
    body = io.BytesIO(RP._request(_points(30), frozenset()))
    monkeypatch.setattr(RW.os, "nice", lambda n: steps.append(n) or n, raising=False)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=SimpleNamespace(read=lambda: (steps.append("read"), body.read())[1])))
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    assert RW.main() == 0
    assert steps == [RW.NICE, "read"] and RW.NICE > 0

    def refused(n):
        raise PermissionError("not allowed")
    monkeypatch.setattr(RW.os, "nice", refused, raising=False)
    RW.lower_priority()
    monkeypatch.delattr(RW.os, "nice", raising=False)       # Windows has no os.nice
    RW.lower_priority()


def test_the_worker_trains_the_same_forest(monkeypatch) -> None:
    pts = _points(150)
    here = RandomForestLocator()
    here.train(pts, frozenset())
    code, out = _worker(RP._request(pts, frozenset()), monkeypatch)
    assert code == 0 and _same(here, RandomForestLocator.from_dict(json.loads(out), pts))


async def test_the_child_is_the_worker_and_its_forest_comes_back(monkeypatch) -> None:
    pts = _points(80)
    started = _start(monkeypatch, _Proc(monkeypatch))
    there = await RP.train_in_process(_Hass(), pts, frozenset())
    here = RandomForestLocator()
    here.train(pts, frozenset())
    assert started[0][1:] == ("-I", str(RP.WORKER)) and RP.WORKER.name == "rf_worker.py"
    assert there.is_trained and _same(here, there)


async def test_the_store_trains_through_the_child_process(monkeypatch) -> None:
    pts = _points(80)
    _start(monkeypatch, _Proc(monkeypatch))
    store = CalibrationStore.__new__(CalibrationStore)
    store.hass = _Hass()
    store.data = {"points": pts, "model": {}, "settings": {}}
    store._rf = RandomForestLocator()
    store._rf_changes, store._rf_trained_at, store._rf_running = 1, 0, 0
    store._model = None
    store.excluded_sources = lambda: frozenset()
    assert CalibrationStore._rf_trainer is RP.train_in_process
    await store._async_train_rf()
    here = RandomForestLocator()
    here.train(pts, frozenset())
    assert store._rf.is_trained and _same(store._rf, here) and not store.rf_stale


async def test_a_training_that_cannot_start_keeps_the_old_forest_and_says_so(monkeypatch, caplog) -> None:
    pts = _points(40)
    old = RandomForestLocator()
    old.train(pts, frozenset())
    store = CalibrationStore.__new__(CalibrationStore)
    store.hass = _Hass()
    store.data = {"points": pts + _points(5, seed=9), "model": {}, "settings": {}}
    store._rf = old
    store._rf_changes, store._rf_trained_at, store._rf_running = 2, 1, 0
    store._model = None
    store.excluded_sources = lambda: frozenset()

    async def _cannot(*a, **k):
        raise OSError("no such file")
    monkeypatch.setattr(RP.asyncio, "create_subprocess_exec", _cannot)
    with caplog.at_level(logging.WARNING):
        await store._async_train_rf()
    assert store._rf is old and store.rf_stale and store._rf_running == 0
    assert "did not train" in caplog.text and "could not start" in caplog.text


async def test_a_child_that_fails_is_a_training_that_failed(monkeypatch) -> None:
    _start(monkeypatch, _Proc(monkeypatch, code=1, err=b"Traceback\nValueError: boom"))
    with pytest.raises(RP.TrainingFailed, match=re.escape("exited with 1: Traceback | ValueError: boom")):
        await RP.train_in_process(_Hass(), _points(10), frozenset())


async def test_a_child_out_of_time_is_stopped(monkeypatch) -> None:
    proc = _Proc(monkeypatch, hang=True)
    _start(monkeypatch, proc)
    with pytest.raises(asyncio.TimeoutError):
        await RP.train_in_process(_Hass(), _points(10), frozenset(), timeout=0.05)
    assert proc.killed


def test_the_scheduling_tests_still_have_the_executor_trainer() -> None:
    # tests/test_rf_background.py counts trainings through its executor with this one.
    assert inspect.iscoroutinefunction(train_in_executor) and RP.WORKER.is_file()
