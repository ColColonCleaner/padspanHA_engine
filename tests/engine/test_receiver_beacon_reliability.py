# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A receiver's own beacon judges no receiver (presence_coordinator.is_receiver_beacon, T0389).

A receiver never hears its own advertisement: in one house, no kiosk was among the hearers of its own beacon.
So the receiver that hears such a beacon loudest always sits in another room, and each poll that judged it
counted as a disagreement. Health then said that three correctly placed kiosks often point to the wrong room,
the one that heard three other kiosks' beacons loudest at 3% agreement. Health names each receiver by its
display name, the name it goes by everywhere in the panel, not by the scanner's own name with its address.
"""

from __future__ import annotations

from padspan_engine import presence_coordinator as pc
from padspan_engine.receiver_beacons import receiver_beacon_key

KITCHEN_KIOSK_BEACON = receiver_beacon_key("90:AA:5A:5A:5A:0D")


def test_the_receiver_beacon_keys_are_known_whatever_their_major() -> None:
    assert pc.is_receiver_beacon(KITCHEN_KIOSK_BEACON)
    assert pc.is_receiver_beacon("ibeacon:fde3b150-2f64-43ba-aee9-867f75ee4a6f:1:63040")      # the first major
    assert pc.is_receiver_beacon("ibeacon:FDE3B150-2F64-43BA-AEE9-867F75EE4A6F:346:23053")
    assert not pc.is_receiver_beacon("ibeacon:74278bda-b644-4520-8f0c-720eaf059935:1:2")
    assert not pc.is_receiver_beacon("ble:90:AA:5A:5A:5A:0D")
    assert not pc.is_receiver_beacon(None)
