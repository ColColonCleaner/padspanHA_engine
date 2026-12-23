# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Each receiver's own beacon is a device of its own (Projects T0389 A228).

The device registry's backfill from the object store joined every key of one label into one device. The kiosks'
beacons all carried the generic label `iBeacon fde3b150`, so nine receivers' beacons became one device, and Home
Assistant's entities, which take the registry's padspan_id as their identity, became one set for all nine. A label
now joins keys only when it can name one device, the load splits a device that holds several receiver beacons, and a
generic beacon label loses to the receiver's name."""

from __future__ import annotations
from padspan_engine.device_detail import own_device_name
from padspan_engine.object_store import is_generic_beacon_label
from padspan_engine.receiver_beacons import RECEIVER_BEACON_UUID, is_receiver_beacon_key

RX = [f"ibeacon:{RECEIVER_BEACON_UUID}:{major}:{minor}" for major, minor in ((298, 63040), (333, 14194), (461, 65286))]
GENERIC = "iBeacon fde3b150"


def test_the_predicates():
    assert all(is_receiver_beacon_key(k) for k in RX)
    assert is_receiver_beacon_key(RX[0].upper().replace("IBEACON:", "ibeacon:"))
    assert not is_receiver_beacon_key("ibeacon:5e5e5e5e-0000-4000-8000-000000000003:100:40004")
    assert not is_receiver_beacon_key("ble:AA:BB:CC:DD:EE:FF") and not is_receiver_beacon_key(None)
    assert is_generic_beacon_label(GENERIC) and is_generic_beacon_label(" iBeacon 97d29f81 ")
    assert not is_generic_beacon_label("Kiosk - Kitchen's own beacon") and not is_generic_beacon_label(None)


def test_a_generic_beacon_label_loses_to_the_receivers_name():
    obj = {"user_label": GENERIC, "best_name": "Kiosk - Kitchen's own beacon", "name_source": "receiver"}
    assert own_device_name(obj, "x") == "Kiosk - Kitchen's own beacon"
    assert own_device_name({**obj, "user_label": "Kitchen kiosk"}, "x") == "Kitchen kiosk"
    assert own_device_name({"user_label": GENERIC}, "x") == GENERIC, "with nothing better, the generic name stands"
