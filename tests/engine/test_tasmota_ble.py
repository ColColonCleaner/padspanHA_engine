# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Tasmota BLE over MQTT (tasmota_ble.py). Payloads as a tester posted them
from Sonoff Dual R3s running Tasmota (discussion #40)."""

from __future__ import annotations

import datetime as dt
from unittest.mock import MagicMock

from padspan_engine.tasmota_ble import TasmotaBle, _mac

_LIST = {"Time": "2026-05-16T11:07:33", "BLEDevices": {
    "total": 2, "4A9EBAAAAAAA": {"i": 0, "r": -87}, "D0C24BBBBBBB": {"i": 1, "n": "Samsung TV", "r": -76}}}


def _t(s: float = 0) -> dt.datetime:
    return dt.datetime(2026, 10, 13, 12, 0, tzinfo=dt.timezone.utc) + dt.timedelta(seconds=s)


def test_addresses_are_read_from_the_device_list():
    assert _mac("4A9EBAAAAAAA") == "4A:9E:BA:AA:AA:AA"
    assert _mac("total") is None
    tb = TasmotaBle(MagicMock())
    tb.handle("sonoff_kitchen", _LIST, _t())
    assert set(tb._seen) == {"4A:9E:BA:AA:AA:AA", "D0:C2:4B:BB:BB:BB"}
    r = tb._seen["D0:C2:4B:BB:BB:BB"]["tasmota_sonoff_kitchen"]
    assert r.rssi == -76 and r.name == "Samsung TV"


def test_the_snapshot_has_the_scanner_and_its_readings(monkeypatch):
    from padspan_engine import tasmota_ble as T
    tb = TasmotaBle(MagicMock())
    tb.handle("sonoff_kitchen", _LIST, _t())
    monkeypatch.setattr(T, "_now", lambda: _t(30))
    snap = tb.get_snapshot(max_age_s=900)
    radio = snap["radios"][0]
    assert radio["source"] == "tasmota_sonoff_kitchen" and radio["scanning"] is True
    assert radio["device_count"] == 2 and radio["name"] == "sonoff_kitchen (Tasmota)"
    ads = {a["address"]: a for a in snap["advertisements"]}
    assert ads["4A:9E:BA:AA:AA:AA"]["rssi"] == -87 and ads["4A:9E:BA:AA:AA:AA"]["age_s"] == 30.0
    assert ads["4A:9E:BA:AA:AA:AA"]["source"] == "tasmota_sonoff_kitchen"


def test_two_devices_hearing_one_address_are_two_readings():
    tb = TasmotaBle(MagicMock())
    tb.handle("sonoff_kitchen", _LIST, _t())
    tb.handle("sonoff_hall", {"BLEDevices": {"4A9EBAAAAAAA": {"i": 0, "r": -60}}}, _t(5))
    assert set(tb._seen["4A:9E:BA:AA:AA:AA"]) == {"tasmota_sonoff_kitchen", "tasmota_sonoff_hall"}


def test_junk_never_becomes_a_reading():
    tb = TasmotaBle(MagicMock())
    tb.handle("x", {"BLEDevices": {"total": 3, "nothex000000": {"r": -50}, "AABBCCDDEEFF": {"r": "loud"},
                                   "112233445566": {"i": 1}}}, _t())
    assert tb._seen == {}


def test_the_address_cap_follows_low_memory_mode():
    tb = TasmotaBle(MagicMock())
    tb.max_addrs = 3
    tb.handle("t", {"BLEDevices": {f"AABBCCDDEE{i:02X}": {"r": -60} for i in range(6)}}, _t())
    assert len(tb._seen) == 3
