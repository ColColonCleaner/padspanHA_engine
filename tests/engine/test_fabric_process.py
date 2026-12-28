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

import io
import json
import sys
from types import SimpleNamespace

import padspan_engine
from padspan_engine import fabric_process as fp
from padspan_engine import fabric_refresh as fr
from padspan_engine import fabric_work as fw
from padspan_engine import fabric_worker as fwk
from padspan_engine.const import DATA_CALIBRATION, DOMAIN
from tests.engine import floor_sim as fs


def test_the_worker_lowers_its_priority_and_goes_on_where_it_cannot(monkeypatch):
    asked = []
    monkeypatch.setattr(fwk.os, "nice", lambda n: asked.append(n) or n, raising=False)
    fwk.lower_priority()
    assert asked == [fwk.NICE] and fwk.NICE > 0

    def refused(n):
        raise PermissionError("not allowed")
    monkeypatch.setattr(fwk.os, "nice", refused, raising=False)
    fwk.lower_priority()
    monkeypatch.delattr(fwk.os, "nice", raising=False)      # Windows has no os.nice
    fwk.lower_priority()


def test_the_worker_loads_the_remake_without_the_integrations_package(monkeypatch):
    """fabric_worker.load imports fabric_work under a package of its own, from its own folder: the integration's
    __init__.py, which imports Home Assistant, never runs. Every module it loads is under that package."""
    before = set(sys.modules)
    mod = fwk.load()
    new = set(sys.modules) - before
    try:
        assert mod.__name__ == f"{fwk.PACKAGE}.fabric_work" and callable(mod.work) and callable(mod.site_from_dict)
        assert all(m == fwk.PACKAGE or m.startswith(fwk.PACKAGE + ".") for m in new if "padspan" in m), sorted(new)
        assert not [m for m in new if m.startswith("homeassistant")], sorted(new)
        # The modules that import Home Assistant stay out (point_labels.py holds what the remake needs of the store's).
        assert not {f"{fwk.PACKAGE}.calibration_store", f"{fwk.PACKAGE}.safe_store", f"{fwk.PACKAGE}.const"} & new, sorted(new)
    finally:
        for m in new:
            sys.modules.pop(m, None)


class _Child:
    """A stand-in for the child process: the worker's own main() on the request that it is sent."""

    returncode = None

    def __init__(self, monkeypatch):
        self.monkeypatch = monkeypatch

    async def communicate(self, body):
        out, before = io.StringIO(), set(sys.modules)
        with self.monkeypatch.context() as m:
            m.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(body)))
            m.setattr(sys, "stdout", out)
            m.setattr(fwk, "lower_priority", lambda: None)     # the priority of the test's own process stays
            self.returncode = fwk.main()
        for name in set(sys.modules) - before:
            if name.startswith(fwk.PACKAGE):
                sys.modules.pop(name)
        return out.getvalue().encode("utf-8"), b""


async def test_the_refresh_makes_the_model_in_the_child_process_and_keeps_its_answer(monkeypatch):
    """async_make starts the worker once, and the calibration store holds what the worker answered. The robot's
    modules that async_make names are not in the engine package, so a stand-in takes the place of each one."""
    started, counted = [], []

    async def _start(*argv, **kw):
        started.append(argv)
        return _Child(monkeypatch)

    async def _fabric_changed(engine):
        counted.append("fabric changed")

    monkeypatch.setattr(fp.asyncio, "create_subprocess_exec", _start)
    monkeypatch.setattr(padspan_engine, "vacuum_import", SimpleNamespace(
        count_event_daily=lambda engine, event: counted.append(event)), raising=False)
    monkeypatch.setattr(padspan_engine, "robot_tighten", SimpleNamespace(async_fabric_changed=_fabric_changed), raising=False)

    async def _no_readings(engine):
        return []
    monkeypatch.setattr(fr, "_readings", _no_readings)

    pts, site = fs.points(fs.EVEN), fs.EVEN.site()
    coord = fs.coordinator(fs.EVEN, points=pts)
    # A coordinator knows its receivers' places from a poll, and this one ran none.
    monkeypatch.setattr(coord, "spatial_site", lambda sources, walls=None: site)
    here = json.loads(json.dumps(fw.work(pts, site, fs.EVEN.rooms, [], frozenset(), "default")))

    made = await fr.async_make(coord, "points.geometry")
    assert [argv[1:] for argv in started] == [("-I", str(fp.WORKER))]
    assert here["why"] != "too_few" and {k: made[k] for k in here} == here and made["sig"] == "points.geometry"
    assert coord.engine.data[DOMAIN][DATA_CALIBRATION].data["radio"] == made
    assert counted[0] == f"radio_model:{made['kind']}"
