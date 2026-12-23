# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Getting device makers right (the device detail plan's n1-n6, n13, n14).

The official lists behind every maker, what each list may be used for, the
wrong labels on Bluetooth → Advertisements, the tool that regenerates the
tables, and how much the usage report can see of all this. Merging and the
device identifiers have their own file (test_merge_guard.py).
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest


@pytest.mark.asyncio
async def test_the_setting_is_dropped_from_an_older_file() -> None:
    from padspan_engine.settings_store import DEFAULT_SETTINGS, RETIRED_SETTINGS, SettingsStore

    assert "vendor_lookup_enabled" in RETIRED_SETTINGS and "vendor_lookup_enabled" not in DEFAULT_SETTINGS
    store = SettingsStore.__new__(SettingsStore)

    class _Disk:
        saved = None

        async def async_load(self):
            return {"vendor_lookup_enabled": False, "room_change_delay_s": 12.0}

        async def async_save(self, data):
            type(self).saved = dict(data)

    store.store = _Disk()
    store.engine = SimpleNamespace(data={}, config=SimpleNamespace(path=lambda *a: "."),
                                 async_add_executor_job=lambda f, *a: _done(False))
    store.data = {}

    async def _first():
        return False

    store._first_run = _first
    await store.async_load()
    assert store.data["vendor_lookup_enabled"] is False and store.data["room_change_delay_s"] == 12.0
    assert _Disk.saved["vendor_lookup_enabled"] is False, "an older version read back with no key turns the lookup on"


def _done(value):
    fut = asyncio.get_event_loop().create_future()
    fut.set_result(value)
    return fut
