# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The match never counts a receiver's own beacon's receiver as missing (Projects T0389 A228).

No receiver hears its own beacon, so every automatic point of a receiver's beacon lacks the very receiver that a
device at that spot hears loudest, and the match added the missing-receiver penalty for it against every query that
hears that receiver. Measured offline on the house's points, 83 held-out spots: CEP50 2.55m without the rule and 2.35m
with it, CE90 4.55m and 4.38m, 8.4% and 10.8% under 1.0m. The rule equals leaving that receiver out of the query for
that row only, in the live match (fp_distances) and in the held-out test's own copy of the metric (heldout)."""

from __future__ import annotations
from padspan_engine.receiver_beacons import own_receivers, receiver_beacon_key

A, B, C = "AA:BB:CC:DD:EE:01", "AA:BB:CC:DD:EE:02", "AA:BB:CC:DD:EE:03"
RX_A = receiver_beacon_key(A)


def test_each_key_finds_its_own_receiver():
    assert own_receivers([RX_A, "ble:AA:BB:CC:DD:EE:09", None], [A, B, C]) == [A, None, None]
    assert own_receivers([RX_A], [B, C]) == [None], "its receiver is not among them"
    twin = "11:22:33:DD:EE:01"                  # the same last three octets as A: either could send it
    assert own_receivers([RX_A], [A, twin]) == [None]
