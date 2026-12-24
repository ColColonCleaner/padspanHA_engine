# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Ignore device removes every place an ignored device holds (ignored_strip.py, T0389).

An ignored key loses its pin in metres, its beacon on each plan and its calibration points, in either
key form, `ble:D0:AF:5A:5A:5A:15` or `D0:AF:5A:5A:5A:15`. An ignored device also takes its Home
Assistant name for the Ignored devices list (ws_objects.ha_names_by_address).

The case of the Home Assistant name, `test_an_ignored_device_takes_its_home_assistant_name`, is in
tests/engine/test_ws_objects.py.

The module is in the engine package, and its cases are in tests/engine/test_ignored_strip.py and
tests/engine/test_ignored_strip_engine.py. This file keeps the one case that reads the two callers: the
settings command, which is the bridge's, and the start, which is the engine's process now.
"""

from __future__ import annotations

from tests.product_source import module_text


def test_settings_set_and_the_start_run_it() -> None:
    ws = module_text("ws_settings.py")
    assert 'await async_strip_ignored(hass, payload["excluded_objects"])' in ws
    # The legacy setup ran the strip after its stores. The engine's process runs it once after the engine's start,
    # as the first step of the start's work that asks the bridge for a backup.
    assert "return await async_strip_ignored(engine, _ex)" in module_text("start.py")
    assert '"strip_ignored": await strip_ignored(engine)' in module_text("start.py")
    assert "create_task(start.after_start(self.engine)" in module_text("process.py")
    assert "async_strip_ignored" not in module_text("__init__.py")
