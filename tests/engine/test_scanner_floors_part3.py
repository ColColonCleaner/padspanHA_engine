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
from padspan_engine.settings_store import DEFAULT_SETTINGS


def test_off_by_default_and_nothing_is_below_no_floor():
    assert DEFAULT_SETTINGS["scanner_min_rssi"] == {}
    assert scanner_floors(DEFAULT_SETTINGS) == {}
    assert not below_floor({}, "kit", -99) and not below_floor(None, "kit", -99)
