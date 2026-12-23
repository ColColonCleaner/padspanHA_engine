# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A receiver's own beacon is never a beacon placed on a plan (receiver_beacons.is_receiver_placement, T0389).

Since the receivers' own beacons became stored pins of kind receiver_beacon, a plan's re-derive drew each one onto
the plan as an ordinary placed beacon, and Calibration listed them with Relocate and Unplace. The owner, with a
screenshot of Calibration: "The receiver beacons are still visible and listed." The re-derive now drops such a
placement and adds none, a plan save keeps none, and each start removes those already stored."""

from __future__ import annotations
from padspan_engine.receiver_beacons import RECEIVER_PIN_KIND, is_receiver_placement

RX_KEY = "ibeacon:fde3b150-2f64-43ba-aee9-867f75ee4a6f:346:23056"


def test_the_rule_is_the_kind() -> None:
    assert is_receiver_placement({"key": RX_KEY, "kind": RECEIVER_PIN_KIND})
    assert not is_receiver_placement({"key": RX_KEY, "kind": "ble"})       # a pin the owner set for the key stays
    assert not is_receiver_placement(None)
