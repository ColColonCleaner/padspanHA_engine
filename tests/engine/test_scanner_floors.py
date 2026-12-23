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
from padspan_engine.presence_rules import below_floor, clean_floors, scanner_floors


def test_only_sources_with_a_floor_in_range_count():
    s = {"scanner_min_rssi": {"wall": -90, "door": "-80", "junk": "x", "loud": -10, "deaf": -200, "": -85}}
    assert scanner_floors(s) == {"wall": -90.0, "door": -80.0}
    assert clean_floors(s["scanner_min_rssi"]) == {"wall": -90, "door": -80}
    assert clean_floors("nope") == {} and clean_floors({"a": -84.6}) == {"a": -85}
    fl = scanner_floors(s)
    assert below_floor(fl, "wall", -91) and not below_floor(fl, "wall", -90) and not below_floor(fl, "other", -100)
