# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A receiver's own beacon judges no receiver (presence_coordinator.is_receiver_beacon, T0389).

A receiver never hears its own advertisement: in one house, no kiosk was among the hearers of its own beacon.
So the receiver that hears such a beacon loudest always sits in another room, and each poll that judged it
counted as a disagreement. Health then said that three correctly placed kiosks often point to the wrong room,
the one that heard three other kiosks' beacons loudest at 3% agreement. Health names each receiver by its
display name, the name it goes by everywhere in the panel, not by the scanner's own name with its address.

The case of Health's names for a receiver, in the command `system_critics`, which runs in the engine, is in
tests/engine/test_ws_diagnostics.py.
"""

from __future__ import annotations

import random

from custom_components.padspan_ha import presence_coordinator as pc
from custom_components.padspan_ha.receiver_beacons import receiver_beacon_key
from tests.test_honest_accuracy import S2A, S2F, ROOMS, make_coord, rssi_at

KITCHEN_KIOSK_BEACON = receiver_beacon_key("90:AA:5A:5A:5A:0D")


def _walk(key: str):
    """The receiver k1 beside the object is set to the Office: it hears the object best, and the object is in
    the Kitchen."""
    coord = make_coord()
    wrong_area = {**S2A, "k1": "Office"}
    rng = random.Random(5)
    for _ in range(40):
        coord._smooth_room(key, "AA:00:00:00:00:01", {"AA:00:00:00:00:01": rssi_at(1.2, 1.2, rng, sd=1.0)},
                           wrong_area, 3, 2, S2F, ROOMS)
    return coord


def test_a_receiver_beacon_marks_no_receiver_down() -> None:
    coord = _walk(KITCHEN_KIOSK_BEACON)
    assert coord._confirmed_room[KITCHEN_KIOSK_BEACON] == "Kitchen"
    assert coord._scanner_agree == {} and coord._scanner_reliability == {}


def test_any_other_object_still_marks_the_receiver_down() -> None:
    coord = _walk("01")
    assert coord._scanner_reliability["k1"] < 0.8
