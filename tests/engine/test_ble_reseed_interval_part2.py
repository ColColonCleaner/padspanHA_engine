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
from padspan_engine.settings_store import DEFAULT_SETTINGS


def test_the_default_is_5_seconds():
    # Every poll (it was 30 s): no scanner's view of a device older than one.
    assert reseed_interval_s(dict(DEFAULT_SETTINGS)) == 5
    assert reseed_interval_s(None) == 5


def test_the_checkbox_now_takes_it_to_5_seconds():
    assert reseed_interval_s({**DEFAULT_SETTINGS, "ble_reseed_interval_s": 30,
                              "aggressive_ble_reseed": True}) == 5


def test_a_shorter_interval_set_in_presence_stays():
    assert reseed_interval_s({**DEFAULT_SETTINGS, "aggressive_ble_reseed": True, "ble_reseed_interval_s": 2}) == 2
    assert reseed_interval_s({**DEFAULT_SETTINGS, "ble_reseed_interval_s": 10}) == 10
