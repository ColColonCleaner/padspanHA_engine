# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The radio model's remake in a child process (fabric_process.py, fabric_worker.py, fabric_work.py; Projects T0389
A186), each piece tested on its own, in this process: no test here starts a process (the operator, 2026-12-17).

In an executor thread the remake held Python's interpreter lock for about 5 minutes on the house's NAS. Home
Assistant answered nothing, and the Supervisor's watchdog restarted it, which started the remake again about every
13 minutes.
"""

from __future__ import annotations

import asyncio
import io
import json
import re
import sys
import types
from types import SimpleNamespace

import pytest

from custom_components.padspan_ha import fabric_process as fp
from custom_components.padspan_ha import fabric_refresh as fr
from custom_components.padspan_ha import fabric_work as fw
from custom_components.padspan_ha import fabric_worker as fwk
from tests.test_radio_model import ROOMS, _site, _walked
from tests.test_pin_tune import _pins


def _pinned():
    return _pins(copies=2)


def pt_min() -> int:
    from custom_components.padspan_ha.pin_tune import MIN_PINS
    return MIN_PINS


def _args():
    site = _site()
    site.tx_1m = {"devices": {"keys": -50.0}}
    return _walked(), site, ROOMS, [], frozenset({"zz"}), "lines", False


def _hass():
    async def _exec(fn, *a):
        return fn(*a)
    return SimpleNamespace(async_add_executor_job=_exec)


def test_the_site_survives_json_as_it_was():
    _p, site, *_ = _args()
    site.barriers = [{"points": [(1.0, 2.0), (3.0, 4.0)], "attenuation_dbm": 6.0, "floor_id": "main"}]
    back = fw.site_from_dict(json.loads(json.dumps(fw.site_to_dict(site))))
    assert vars(back) == vars(site)


def test_the_worker_gives_what_work_gives_on_the_same_input(monkeypatch):
    points, site, geometry, readings, excluded, current, learn = _args()
    want = json.loads(json.dumps(fw.work(points, site, geometry, readings, excluded, current, learn)))
    body = fp._request(points, site, geometry, readings, excluded, current, learn)
    out = io.StringIO()
    steps = []
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(body)))
    monkeypatch.setattr(sys, "stdout", out)
    # The module itself; its own loading is the next test's. Its priority is lowered first, and not this process's.
    monkeypatch.setattr(fwk, "load", lambda: (steps.append("load"), fw)[1])
    monkeypatch.setattr(fwk, "lower_priority", lambda: steps.append("lower"))
    assert fwk.main() == 0
    assert json.loads(out.getvalue()) == want and want["kind"]
    assert steps == ["lower", "load"]


def _from_home_assistant(v) -> bool:
    name = v.__name__ if isinstance(v, types.ModuleType) else getattr(v, "__module__", None)
    return isinstance(name, str) and name.split(".")[0] == "homeassistant"


def test_the_remake_in_the_worker_uses_no_part_of_home_assistant():
    """The whole remake, with learning on, pins and walls, run under the worker's own package: no module it loads
    holds anything of Home Assistant's. This process holds Home Assistant already, so the test reads what each loaded
    module holds, not which modules are new. (Before T0389 A187 the solve imported presence_coordinator and the
    rooms model_store, and both import Home Assistant.)"""
    points, site, geometry, readings, excluded, current, _learn = _args()
    points = points + _pinned()
    site.barriers = [{"points": [(6.0, 0.0), (6.0, 3.5)], "attenuation_dbm": 5.0, "floor_id": "main"}]
    before = set(sys.modules)
    mod = fwk.load()
    new = set(sys.modules) - before
    try:
        wsite = mod.site_from_dict(json.loads(json.dumps(fw.site_to_dict(site))))
        wpt = sys.modules[f"{fwk.PACKAGE}.pin_tune"]
        tunings, real = [], wpt.tune
        wpt.tune = lambda *a: tunings.append(len(a[1])) or real(*a)
        got = mod.work(points, wsite, geometry, readings, excluded, current, True)
        new = set(sys.modules) - before
        assert got["kind"] and max(tunings) >= pt_min(), tunings      # kind "pins" was tuned, on real pins
        loaded = {n: sys.modules[n] for n in new if n.startswith(fwk.PACKAGE + ".")}
        assert {f"{fwk.PACKAGE}.{m}" for m in ("pin_tune", "solve_geometry", "fabric_judge", "heldout")} <= set(loaded)
        assert not {f"{fwk.PACKAGE}.{m}" for m in ("model_store", "presence_coordinator", "const")} & set(loaded)
        held = sorted(f"{n}.{a}" for n, m in loaded.items() for a, v in vars(m).items() if _from_home_assistant(v))
        assert held == []
    finally:
        for m in new:
            sys.modules.pop(m, None)


class _Proc:
    """A stand-in for the child process: answers `out` with `code`, or never answers."""

    def __init__(self, out=b"", code=0, err=b"", hang=False):
        self.out, self.code, self.err, self.hang = out, code, err, hang
        self.returncode = None
        self.sent = None
        self.killed = False

    async def communicate(self, body):
        self.sent = body
        if self.hang:
            await asyncio.sleep(3600)
        self.returncode = self.code
        return self.out, self.err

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
    monkeypatch.setattr(fp.asyncio, "create_subprocess_exec", _exec)
    return started


async def test_the_child_gets_the_inputs_and_its_answer_comes_back(monkeypatch):
    points, site, geometry, readings, excluded, current, learn = _args()
    proc = _Proc(out=json.dumps({"kind": "visits", "why": "better"}).encode())
    started = _start(monkeypatch, proc)
    got = await fp.work_in_process(_hass(), points, site, geometry, readings, excluded, current, learn)
    assert got == {"kind": "visits", "why": "better"}
    assert started[0][1:] == ("-I", str(fp.WORKER)) and fp.WORKER.name == "fabric_worker.py"
    sent = json.loads(proc.sent)
    assert sent["points"] == json.loads(json.dumps(points)) and sent["excluded"] == ["zz"] and sent["current"] == "lines"
    assert vars(fw.site_from_dict(sent["site"])) == vars(site)


@pytest.mark.parametrize("proc,why", [
    (_Proc(code=1, err=b"Traceback\nValueError: boom"), "exited with 1: Traceback | ValueError: boom"),
    (_Proc(out=b"not json"), "returned no result"),
    (_Proc(out=b"{}"), "returned no result"),
])
async def test_a_child_that_fails_is_a_failed_remake(monkeypatch, proc, why):
    _start(monkeypatch, proc)
    with pytest.raises(fp.RemakeFailed, match=re.escape(why)):
        await fp.work_in_process(_hass(), *_args())


async def test_a_child_that_cannot_start_is_a_failed_remake(monkeypatch):
    async def _cannot(*a, **k):
        raise OSError("no such file")
    monkeypatch.setattr(fp.asyncio, "create_subprocess_exec", _cannot)
    with pytest.raises(fp.RemakeFailed, match="could not start"):
        await fp.work_in_process(_hass(), *_args())


async def test_a_child_out_of_time_is_stopped(monkeypatch):
    proc = _Proc(hang=True)
    _start(monkeypatch, proc)
    with pytest.raises(asyncio.TimeoutError):
        await fp.work_in_process(_hass(), *_args(), timeout=0.05)
    assert proc.killed
