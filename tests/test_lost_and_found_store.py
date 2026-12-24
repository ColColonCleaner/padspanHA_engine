# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Unit tests for custom_components.padspan_ha.lost_and_found_store (gap #10
of the best-in-class roadmap, docs/BEST_IN_CLASS_ROADMAP.md).

The one property that matters: this store NEVER evicts a record on its own
(no age prune, no count cap) — that is the whole reason it exists instead
of reusing movement_store.py's MovementStore, which has both.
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


async def test_a_record_for_someones_device_survives_the_startup_prune(tmp_path):
    """The once-per-start prune judged records by whether the device was still
    heard, so an HA-linked tag away for two days lost its record at restart.
    Records are marked when made; only unmarked (pre-0.38.106 stranger)
    records are judged."""
    import time as _t
    from unittest.mock import MagicMock
    from tests.conftest import MockHass
    from custom_components.padspan_ha.lost_and_found_store import LostAndFoundStore
    lf = LostAndFoundStore(MockHass(tmp_path))
    lf.store = MagicMock()
    await lf.record("ble:AA:BB:CC:DD:EE:02", "Garage", label="Suitcase tag", seen_at=_t.time() - 2 * 86400)
    lf.records["ble:AA:BB:CC:DD:EE:09"] = {"room": "Street", "ts": 1.0}     # an old stranger
    from custom_components.padspan_ha.snapshot_builder import _prune_lost_and_found_strangers
    from custom_components.padspan_ha.const import DOMAIN, DATA_DEVICE_REGISTRY, DATA_OBJECTS, DATA_SETTINGS
    from types import SimpleNamespace
    dev_reg = MagicMock(); dev_reg.get_label_by_key.return_value = None
    dev_reg.get.return_value = None; dev_reg.resolve.return_value = None
    obj_store = MagicMock(); obj_store.get_label.return_value = None
    hass = SimpleNamespace(data={DOMAIN: {DATA_DEVICE_REGISTRY: dev_reg, DATA_OBJECTS: obj_store,
                                          DATA_SETTINGS: SimpleNamespace(data={"followed_addrs": []})}})
    _prune_lost_and_found_strangers(hass, lf, [])
    assert list(lf.records) == ["ble:AA:BB:CC:DD:EE:02"]


def test_a_followed_unlabelled_device_is_recorded():
    """The Follow button needs no label; the snapshot passed identified=
    obj_is_identified(obj) alone, so a followed device was never recorded."""
    # Run (snapshot_builder.ws_live_snapshot, as test_room_hold_and_reason._run_snapshot runs it), where this test
    # read one line of the snapshot builder as text before (T0389).
    recorded: dict = {}

    class _LF:
        async def record(self, key, room, **kw):
            recorded[key] = (room, kw.get("identified"))
    lf = _LF()
    gone = {"kind": "ble", "age_s": 3600.0, "room": "Garage"}
    objects = [{**gone, "key": "ble:AA:BB:CC:DD:EE:01", "address": "aa:bb:cc:dd:ee:01"},   # followed, no label
               {**gone, "key": "ble:AA:BB:CC:DD:EE:02", "address": "AA:BB:CC:DD:EE:02"}]   # nobody's
    settings = {"followed_addrs": ["AA:BB:CC:DD:EE:01"], "away_timeout_m": 5}
    snap = _run_with_lost_and_found(settings, objects, lf)
    assert recorded == {"ble:AA:BB:CC:DD:EE:01": ("Garage", True), "ble:AA:BB:CC:DD:EE:02": ("Garage", False)}, recorded
    assert all(o["room"] == "" and o["last_room"] == "Garage" for o in snap["objects"]["list"])


def _run_with_lost_and_found(settings, objects, lf):
    """test_room_hold_and_reason._run_snapshot, with a Lost & Found store in the house."""
    import asyncio
    import copy
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch
    from custom_components.padspan_ha import snapshot_builder as sb
    from custom_components.padspan_ha.const import DATA_LOST_AND_FOUND, DATA_SETTINGS, DOMAIN
    hass = MagicMock()
    hass.data = {DOMAIN: {DATA_SETTINGS: SimpleNamespace(data=dict(settings)), "presence_coordinator": None,
                          DATA_LOST_AND_FOUND: lf}}
    conn = MagicMock()
    snap = {"objects": {"list": copy.deepcopy(objects)}, "ble": {"advertisements": [], "radios": []}}

    async def _snap(_hass):
        return snap
    with patch.object(sb, "_live_snapshot", _snap), \
         patch("custom_components.padspan_ha.perf_sampler.note_snapshot_request", lambda h: None):
        asyncio.run(sb.ws_live_snapshot(hass, conn, {"id": 1}))
    return conn.send_result.call_args[0][1]["snapshot"]
