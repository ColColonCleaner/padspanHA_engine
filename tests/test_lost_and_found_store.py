# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Unit tests for custom_components.padspan_ha.lost_and_found_store (gap #10
of the best-in-class roadmap, docs/BEST_IN_CLASS_ROADMAP.md).

The one property that matters: this store NEVER evicts a record on its own
(no age prune, no count cap) — that is the whole reason it exists instead
of reusing movement_store.py's MovementStore, which has both.

The cases of the start-up prune and of the record that the screen copy makes are in
tests/engine/test_lost_and_found_store.py.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.padspan_ha.lost_and_found_store import LostAndFoundStore


def _make_store() -> LostAndFoundStore:
    store = LostAndFoundStore.__new__(LostAndFoundStore)
    store.hass = MagicMock()
    store.store = AsyncMock()
    store.store.async_load = AsyncMock(return_value=None)
    store.store.async_save = AsyncMock()
    store.store.async_delay_save = MagicMock()
    store.records = {}
    return store


def test_a_backup_carries_lost_and_found_and_a_restore_takes_it_back():
    """The store exists so a last-seen room "never resets to Unknown" — and a
    restore reset all of it: it was never in a backup. Its live data is
    `records`, which the backup reads; the restore joins the backup's into the
    running store (async_merge), so the next save can't put the old ones back
    and a record made since the backup isn't lost."""
    import inspect
    from custom_components.padspan_ha import ws_backup
    from custom_components.padspan_ha.const import DATA_LOST_AND_FOUND, LOST_AND_FOUND_STORE_KEY
    from custom_components.padspan_ha.ws_common import _ALL_STORE_KEYS, _DATA_KEY_MAP
    assert LOST_AND_FOUND_STORE_KEY in _ALL_STORE_KEYS
    assert _DATA_KEY_MAP[LOST_AND_FOUND_STORE_KEY] == DATA_LOST_AND_FOUND
    src = inspect.getsource(ws_backup)
    assert "stores_data[store_key] = store_obj.records" in src
    assert "await lf_obj.async_merge(data)" in src


@pytest.mark.asyncio
async def test_the_report_counts_each_restore_merge_and_the_records_it_kept():
    """#150 from the field: lost_and_found_restore_merged once per merge, and
    lost_and_found_restore_kept_current the records here newer than the
    backup's (the ones a replacing restore rolled back); none, nothing sent."""
    from types import SimpleNamespace
    from custom_components.padspan_ha.const import DATA_SETTINGS, DOMAIN
    from custom_components.padspan_ha.telemetry import _DATA_COUNTERS
    store = _make_store()
    store.hass = SimpleNamespace(data={DOMAIN: {DATA_SETTINGS: SimpleNamespace(data={"telemetry_enabled": True})}})
    store.records = {"ble:TAG": {"room": "Garage", "ts": 300.0},
                     "ble:KEYS": {"room": "Hall", "ts": 300.0},
                     "ble:PHONE": {"room": "Office", "ts": 150.0}}
    await store.async_merge({"ble:TAG": {"room": "Garage", "ts": 300.0},       # the same record
                             "ble:KEYS": {"room": "Kitchen", "ts": 100.0},     # older: this one kept
                             "ble:PHONE": {"room": "Lounge", "ts": 200.0},
                             "ble:WALLET": {"room": "Bedroom", "ts": 100.0}})
    counters = store.hass.data[DOMAIN][_DATA_COUNTERS]
    assert counters == {"lost_and_found_restore_merged": 1, "lost_and_found_restore_kept_current": 1}
    await store.async_merge({"ble:BAG": {"room": "Hall", "ts": 100.0}})
    assert counters == {"lost_and_found_restore_merged": 2, "lost_and_found_restore_kept_current": 1}
