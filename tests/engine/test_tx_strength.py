# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Each device's own strength at 1m (tx_strength.py), in ESPresense's order (T0389).

The owner, 2026-12-16: "Make sure we support per-type and per-device strength calibration at 1m with this update."
ESPresense firmware v5.0.1 main/BleFingerprint.cpp get1mRssi: the device's own value, then an iBeacon's own, then its
type's, then the TX Power Level, then the house's.
"""

from __future__ import annotations

import math

from padspan_engine import tx_strength as tx

HOUSE = -59.0


def test_the_order_is_device_then_ibeacon_then_type_then_tx_level_then_house():
    tile = {"service_uuids": ["0000feed-0000-1000-8000-00805f9b34fb"], "tx_power": 4}
    store = {"devices": {"ble:AA": -70.0}}
    assert tx.strength(tile, "ble:AA", HOUSE, store) == (-70.0, "device")
    assert tx.strength({"tx_power": -65}, "ibeacon:u:1:2", HOUSE) == (-65.0, "ibeacon")
    assert tx.strength(tile, "ble:BB", HOUSE) == (HOUSE + 2.0, "type")          # Tile -4 against the unknown -6
    assert tx.strength({"tx_power": 4}, "ble:CC", HOUSE) == (HOUSE + 10.0, "tx_level")
    assert tx.strength({}, "ble:DD", HOUSE) == (HOUSE, "house")


def test_each_type_by_its_service_or_maker_and_an_ibeacon_is_no_apple_device():
    assert tx.device_type({"service_uuids": ["ffe0"]}) == "itag"
    assert tx.device_type({"service_uuids": ["0x1803"]}) == "nut"
    assert tx.device_type({"service_uuids": ["FE95"]}) == "flora"
    assert tx.device_type({"service_uuids": ["fd6f"]}) == "exposure"
    assert tx.device_type({"manufacturer_data": {76: b"\x10\x05\x01"}}) == "apple"
    assert tx.device_type({"manufacturer_data": {"76": "0x02 0x15 0x00"}}) is None     # an iBeacon: Apple's number only
    assert tx.TYPE_DB == {"apple": 6.0, "tile": 2.0, "itag": -4.0, "nut": -6.0, "flora": -4.0, "exposure": -6.0}


def test_an_owners_type_amount_wins_and_values_out_of_range_are_not_taken():
    nut = {"service_uuids": ["1803"]}
    assert tx.strength(nut, "ble:A", HOUSE, {"types": {"nut": -2.0}}) == (HOUSE - 2.0, "type")
    assert tx.strength(nut, "ble:A", HOUSE, {"types": {"nut": 99}}) == (HOUSE - 6.0, "type")
    assert tx.strength({}, "ble:A", HOUSE, {"devices": {"ble:A": 5}}) == (HOUSE, "house")
    assert tx.strength({"tx_power": -120}, "ibeacon:u:1:2", HOUSE) == (HOUSE, "house")   # ESPresense's bogus byte


def test_a_pins_strength_comes_from_its_known_distances():
    # A tag 4dB under the house's strength, three receivers at slope 2.5, one of them reading 3dB hot.
    recv = {"a": (HOUSE, 2.5), "b": (HOUSE + 3.0, 2.5), "c": (HOUSE, 2.5)}
    dist = {"a": 2.0, "b": 4.0, "c": 6.0}
    reads = {s: (HOUSE - 4.0) + (recv[s][0] - HOUSE) - 25.0 * math.log10(dist[s]) for s in recv}
    assert tx.from_pin(reads, dist, recv, HOUSE) == HOUSE - 4.0
    assert tx.from_pin({"a": reads["a"]}, dist, recv, HOUSE) is None
