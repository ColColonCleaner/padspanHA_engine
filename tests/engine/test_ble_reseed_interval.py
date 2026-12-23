# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Manage → HA Entities → BLE Proxy Compatibility, "Enable aggressive BLE
reseed (5s) for passive proxy scanners", did nothing.

The reseed read ble_reseed_interval_s first and the checkbox only when that
was missing, but DEFAULT_SETTINGS (30) is merged into every load, so it never
was: the panel said "reseeding every 5 seconds" while it stayed at 30.
"""

from padspan_engine.bluetooth_live import reseed_interval_s


def test_out_of_range_and_bad_values_are_safe():
    assert reseed_interval_s({"ble_reseed_interval_s": 0}) == 1
    assert reseed_interval_s({"ble_reseed_interval_s": 999}) == 60
    assert reseed_interval_s({"ble_reseed_interval_s": "x"}) == 5
