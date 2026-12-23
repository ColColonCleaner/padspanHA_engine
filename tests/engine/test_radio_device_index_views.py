# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The index of the device registry for a receiver, and the lifetime of an object with no name, on the engine's own
objects (ws_common.py).

The legacy tests of the index give it stand-ins for Home Assistant's devices (test_radio_device_index_part2.py).
These cases give it the engine's view, filled from an input message of the kind `devices`, where each pair of a
device's connections and identifiers is a list of JSON.
"""
from __future__ import annotations

import sqlite3
from types import SimpleNamespace

import pytest

from padspan_engine import ha_views
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.ws_common import RadioDeviceIndex, _object_history_ttl_s

DEVICES = [
    {"id": "d1", "name": "btproxy", "area_id": "hall", "connections": [["mac", "02:00:00:5a:5a:01"]]},
    {"id": "d2", "name": "btproxy_kitchen", "name_by_user": "Kitchen proxy", "area_id": "kitchen"},
    # A Shelly lists its network address, and its scanner goes by that address plus 2.
    {"id": "d3", "name": "Example light", "area_id": "den", "identifiers": [["shelly", "0200005a5a10"]],
     "connections": [["mac", "02:00:00:5a:5a:10"]]},
    # The scanner device that Home Assistant's Bluetooth integration makes, with no area of its own.
    {"id": "d4", "name": "Example light scanner", "via_device_id": "d3", "connections": [["bluetooth", "02:00:00:5A:5A:12"]]},
]


@pytest.fixture
def engine(tmp_path):
    connection = sqlite3.connect(":memory:")
    engine = Engine(database=connection, data_dir=tmp_path)
    assert ha_views.apply_input(engine, "devices", {"devices": DEVICES})
    yield engine
    connection.close()


def test_the_index_reads_the_engines_view_of_the_device_registry(engine) -> None:
    index = RadioDeviceIndex(engine)
    assert index.devices_n == 4
    by_address = index.resolve("02:00:00:5A:5A:01")
    assert (by_address.device.id, by_address.reason) == ("d1", "mac")
    # A whole name, also the name that a person gave, and never a part of another name.
    assert index.resolve("btproxy").device.id == "d1" and index.resolve("btproxy_kitchen").device.id == "d2"
    assert index.resolve("kitchen_proxy").device.id == "d2"
    assert index.resolve("no_such_receiver").device is None


def test_a_shellys_scanner_finds_its_device_and_a_scanner_device_takes_its_via_devices_area(engine) -> None:
    index = RadioDeviceIndex(engine)
    # The scanner device lists its own Bluetooth address, so the address finds that device first.
    found = index.resolve("02:00:00:5A:5A:12")
    assert (found.device.id, found.reason, index.shelly_matched) == ("d4", "mac", 0)
    # With no scanner device, the Shelly's own device answers for its network address plus 2.
    ha_views.apply_input(engine, "devices", {"devices": DEVICES[:3]})
    alone = RadioDeviceIndex(engine)
    by_rule = alone.resolve("02:00:00:5A:5A:12")
    assert (by_rule.device.id, by_rule.reason, alone.shelly_matched) == ("d3", "mac", 1)
    ha_views.apply_input(engine, "devices", {"devices": DEVICES})
    index = RadioDeviceIndex(engine)
    scanner = engine.devices.async_get("d4")
    assert index.area_id_of(scanner) == "den" and index.area_from_via == 1
    assert index.parent_of(scanner).id == "d3" and index.parent_of(engine.devices.async_get("d1")) is None


def test_an_engine_with_no_device_gives_an_empty_index(tmp_path) -> None:
    connection = sqlite3.connect(":memory:")
    try:
        index = RadioDeviceIndex(Engine(database=connection, data_dir=tmp_path))
        assert index.devices_n == 0 and index.resolve("btproxy").reason == "none"
    finally:
        connection.close()


@pytest.mark.parametrize("settings,days", [
    ({}, 1), ({"object_history_days": 7}, 7), ({"object_history_days": 14}, 14),
    ({"object_history_days": 3}, 1),                                    # no choice of the list: the default
    ({"object_history_days": 14, "low_memory_mode": True}, 1),          # low-memory mode keeps one day
])
def test_the_lifetime_of_an_object_with_no_name_comes_from_the_settings(engine, settings, days) -> None:
    engine.data[DOMAIN] = {DATA_SETTINGS: SimpleNamespace(data=settings, get=settings.get)}
    assert _object_history_ttl_s(engine) == days * 86400


def test_the_lifetime_is_the_default_with_no_settings_store(engine) -> None:
    assert _object_history_ttl_s(engine) == 86400
