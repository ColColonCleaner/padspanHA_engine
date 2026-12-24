# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Tests for TracebackStore append-only segment persistence.

The store moved into the engine package, and its cases are in tests/engine/test_traceback_store.py. The case here
is the legacy build's move of the older single store padspan_ha.traceback into the segment files at its start: the
engine does not read that store (CONVERSION_PLAN.md, section 8), so the case waits for the bridge.
"""

from __future__ import annotations

import time

from custom_components.padspan_ha.traceback_store import TracebackStore

from tests.conftest import MockHass, MockStore


def _make_store(tmp_path) -> TracebackStore:
    tb = TracebackStore(MockHass(tmp_path))
    tb._store = MockStore()
    return tb


async def test_legacy_store_migrates_once(tmp_path) -> None:
    tb = _make_store(tmp_path)
    legacy_frame = {"ts": time.time() - 60, "o": [{"k": "ble:OLD", "r": "Garage"}]}
    tb._store._data = {"frames": [legacy_frame]}

    await tb.async_load()
    assert len(tb.frames) == 1
    # Migrated into a segment file and the legacy blob removed.
    assert list(tb._seg_dir.glob("*.jsonl"))
    assert tb._store._data is None

    tb2 = _make_store(tmp_path)
    await tb2.async_load()
    assert len(tb2.frames) == 1
    assert tb2.frames[0]["o"][0]["r"] == "Garage"
