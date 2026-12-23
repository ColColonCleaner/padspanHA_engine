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
from unittest.mock import MagicMock
from padspan_engine.const import DATA_SETTINGS, DOMAIN


def test_the_coordinator_reads_floors_with_its_masks():
    from padspan_engine.presence_coordinator import PresenceCoordinator
    hass = MagicMock()
    st = MagicMock(); st.data = {"scanner_min_rssi": {"wall": -90}}
    hass.data = {DOMAIN: {DATA_SETTINGS: st}}
    c = PresenceCoordinator(hass)
    assert c._floor_cache == {}
    c._excluded_sources()
    assert c._floor_cache == {"wall": -90.0}
