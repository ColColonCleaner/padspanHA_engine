# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Per-receiver minimum signal (opt-in; Ben Hines, 2026-10-16).

A receiver on an outside wall or floor hears the street, the shop below and the
neighbours. `scanner_min_rssi` = {source: dBm}: weaker readings at that receiver
are ignored by positioning and the occupancy phone count. It is an option: empty
by default, and with nothing set every reading counts exactly as before. Nothing
that needs every reading reads it: the snapshot's per-device sources (Find My
following, the lists), Forensics, Traceback, calibration and capture.
"""

from __future__ import annotations

from padspan_engine import ws_occupancy as OC


def _ad(addr, src, rssi):
    # An Apple Nearby advert: what _phone_class takes for a phone.
    return {"address": addr, "source": src, "rssi": rssi, "manufacturer_data": {76: bytes.fromhex("10050b1c")}}


def test_occupancy_drops_a_neighbours_phone_only_when_floors_say_so():
    nb = "7A:11:22:33:44:55"            # rotating (RPA) address
    ads = [_ad(nb, "wall", -72), _ad(nb, "door", -74)]
    same_as_before = OC._phone_candidates(ads, set())
    assert OC._phone_candidates(ads, set(), {}) == same_as_before and nb in same_as_before
    # The wall receiver ignores anything weaker than -70: one scanner left, not counted.
    assert nb not in OC._phone_candidates(ads, set(), {"wall": -70.0})
