# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""What the device names review found (2026-11-02), held."""

from __future__ import annotations
from types import SimpleNamespace

import pytest
from padspan_engine import settings_store as SS


# ── 6. A stored False survives, for the way back ──────────────────────────────

@pytest.mark.parametrize("stored,kept", [(False, True), (True, False)])
@pytest.mark.asyncio
async def test_a_switched_off_lookup_stays_off_after_a_downgrade(stored, kept) -> None:
    store = SS.SettingsStore.__new__(SS.SettingsStore)

    class _Disk:
        async def async_load(self):
            return {"vendor_lookup_enabled": stored}

        async def async_save(self, data):
            pass

    async def _first():
        return False

    async def _job(f, *a):
        return False

    store.store = _Disk()
    store.engine = SimpleNamespace(data={}, config=SimpleNamespace(path=lambda *a: "."), async_add_executor_job=_job)
    store.data = {}
    store._first_run = _first
    await store.async_load()
    assert ("vendor_lookup_enabled" in store.data) is kept
