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
import sys

from padspan_engine import fabric_process as fp
from padspan_engine import fabric_refresh as fr
from padspan_engine import fabric_work as fw
from padspan_engine import fabric_worker as fwk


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


def test_the_refresh_makes_the_model_in_the_child_process():
    """The default maker is the child process; Home Assistant's executor is only the tests' (fabric_refresh._make)."""
    assert fr._make is fp.work_in_process and fr.work is fw.work
