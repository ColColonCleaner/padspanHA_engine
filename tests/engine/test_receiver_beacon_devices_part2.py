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
from padspan_engine.receiver_beacons import RECEIVER_BEACON_UUID, is_receiver_beacon_key

RX = [f"ibeacon:{RECEIVER_BEACON_UUID}:{major}:{minor}" for major, minor in ((298, 63040), (333, 14194), (461, 65286))]
GENERIC = "iBeacon fde3b150"


def test_an_auto_point_never_carries_a_generic_beacon_name():
    from padspan_engine.presence_coordinator import _auto_point_name, is_receiver_beacon
    assert _auto_point_name({"user_label": GENERIC}, RX[0]) == RX[0], "the key is unique where the name is not"
    assert _auto_point_name({"user_label": "Keys"}, "ble:AA:BB:CC:DD:EE:01") == "Keys"
    assert _auto_point_name(None, RX[1]) == RX[1]
    assert is_receiver_beacon(RX[2]) and not is_receiver_beacon("ble:AA:BB:CC:DD:EE:01")
