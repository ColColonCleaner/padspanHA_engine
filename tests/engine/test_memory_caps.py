# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Issue #91 and the low-memory switch: what PadSpan holds and works on
next to a busy street.

The report (HA Green, four proxies): ~4,982 objects held, 4,969 of them
unidentified, 214 heard in the last 10 s — and every one went through the
full per-object pipeline every poll, Core CPU 3.6% -> 13.9%. Alongside: an
ID cache that thrashed past ~1,000 devices and gave each stranger a new ID
every build, which Lost & Found read as a new departure and kept forever.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from padspan_engine.const import DATA_DEVICE_REGISTRY, DATA_OBJECTS, DATA_SETTINGS, DOMAIN
from padspan_engine.findmy import _payload_bytes, parse_findmy
from padspan_engine.lost_and_found_store import LostAndFoundStore
from padspan_engine.snapshot_builder import _prune_lost_and_found_strangers


def _mac(n: int) -> str:
    return f"02:00:00:5A:5A:{n:02X}"


def _engine(settings: dict[str, Any] | None = None) -> SimpleNamespace:
    return SimpleNamespace(data={DOMAIN: {DATA_SETTINGS: SimpleNamespace(data=dict(settings or {}))}})


def _lf() -> LostAndFoundStore:
    store = LostAndFoundStore.__new__(LostAndFoundStore)
    store.engine = MagicMock()
    store.store = AsyncMock()
    store.store.async_delay_save = MagicMock()
    store.records = {}
    return store


# ── Lost and Found keeps only someone's objects (the start-up prune) ─────────

class TestLostAndFoundKeepsOnlySomeonesObjects:
    async def test_a_stranger_is_not_recorded(self):
        lf = _lf()
        await lf.record("ble:" + _mac(1), "Garage", identified=False)
        assert lf.records == {}
        lf.store.async_delay_save.assert_not_called()

    async def test_someones_object_still_is(self):
        lf = _lf()
        await lf.record("ble:" + _mac(1), "Garage", label="Keys", identified=True)
        assert lf.records["ble:" + _mac(1)]["room"] == "Garage"

    def test_the_strangers_older_versions_kept_are_cleared_once(self):
        lf = _lf()
        keys = {n: "ble:" + _mac(n) for n in range(1, 7)}
        lf.records = {k: {"room": "Hall", "ts": 1.0, "padspan_id": f"ps_{n:012x}"} for n, k in keys.items()}
        lf.records["ibeacon:u:1:2"] = {"room": "Hall", "ts": 1.0}
        lf.records["irk:abc"] = {"room": "Hall", "ts": 1.0}
        obj_store = MagicMock()
        obj_store.get_label.side_effect = lambda mac: "Keys" if mac == _mac(1) else None
        dev_reg = MagicMock()
        dev_reg.get_label_by_key.side_effect = lambda k: "Bag" if k == keys[2] else None
        dev_reg.get.side_effect = lambda pid: {"label": None} if pid == f"ps_{3:012x}" else None
        dev_reg.resolve.return_value = None
        engine = _engine({"followed_addrs": [_mac(4)]})
        engine.data[DOMAIN][DATA_OBJECTS] = obj_store
        engine.data[DOMAIN][DATA_DEVICE_REGISTRY] = dev_reg
        # The legacy helper ble_object (tests/test_poll_level.py) has no engine form: the object it made.
        live = [{"key": keys[5], "address": _mac(5), "kind": "ble", "name": keys[5], "identified": True}]
        _prune_lost_and_found_strangers(engine, lf, live)
        # 1 labelled, 2 registry label, 3 registered, 4 followed, 5 identified
        # in the list now; 6 nobody's. Non-MAC keys are never touched.
        assert set(lf.records) == {keys[n] for n in range(1, 6)} | {"ibeacon:u:1:2", "irk:abc"}
        _prune_lost_and_found_strangers(engine, lf, [])       # once per start
        lf.records[keys[6]] = {"room": "Hall", "ts": 1.0}
        _prune_lost_and_found_strangers(engine, lf, [])
        assert keys[6] in lf.records

    def test_waits_for_the_label_stores(self):
        lf = _lf()
        lf.records = {"ble:" + _mac(1): {"room": "Hall", "ts": 1.0}}
        _prune_lost_and_found_strangers(_engine(), lf, [])
        assert lf.records


# ── Find My parsing ───────────────────────────────────────────────────────────

class TestPayloadCache:
    @pytest.mark.parametrize("value", ["0x12 0x19 0x10", "121910", "0x12,0x19,0x10", " 121910 "])
    def test_every_string_shape_reads_the_same(self, value):
        assert _payload_bytes(value) == b"\x12\x19\x10"

    def test_bad_hex_is_still_none(self):
        assert _payload_bytes("zz") is None
        assert _payload_bytes("0xzz") is None

    def test_parse_hands_out_its_own_dict(self):
        md = {"76": "0x12 0x19 0x10"}
        a, b = parse_findmy(md), parse_findmy(md)
        assert a == b and a is not b
        a["status"] = 0
        assert parse_findmy(md)["status"] == 0x10
