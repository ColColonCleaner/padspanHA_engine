# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Manage → HA Entities → BLE Proxy Compatibility, "Enable aggressive BLE
reseed (5s) for passive proxy scanners", did nothing.

The reseed read ble_reseed_interval_s first and the checkbox only when that
was missing, but DEFAULT_SETTINGS (30) is merged into every load, so it never
was: the panel said "reseeding every 5 seconds" while it stayed at 30.
"""
from types import SimpleNamespace
from unittest.mock import MagicMock

from custom_components.padspan_ha.bluetooth_live import reseed_interval_s
from custom_components.padspan_ha.settings_store import DEFAULT_SETTINGS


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


def test_the_reseed_uses_it(monkeypatch):
    """A snapshot reseeds from HA's discovered devices only once the set interval has passed."""
    import datetime as dt
    import sys
    import types

    bt = types.ModuleType("homeassistant.components.bluetooth")
    bt.async_current_scanners = lambda hass: []
    monkeypatch.setitem(sys.modules, "homeassistant.components.bluetooth", bt)
    import homeassistant.components as hc
    monkeypatch.setattr(hc, "bluetooth", bt, raising=False)
    from custom_components.padspan_ha import bluetooth_live as bl
    from custom_components.padspan_ha.const import DATA_SETTINGS, DOMAIN

    hass = MagicMock()
    hass.data = {DOMAIN: {DATA_SETTINGS: SimpleNamespace(data={**DEFAULT_SETTINGS, "ble_reseed_interval_s": 20})}}
    b = bl.BluetoothLive(hass)
    seeds: list = []
    b._seed_from_discovered = lambda: seeds.append(1)
    b._seen_by_source["11:22:33:44:55:66"] = {"AA:BB:CC:DD:EE:01": bl._Adv(
        record={"address": "11:22:33:44:55:66", "source": "AA:BB:CC:DD:EE:01", "rssi": -60}, seen=bl._now())}
    b._last_reseed = bl._now() - dt.timedelta(seconds=10)
    diag = b.get_snapshot(max_age_s=900)["diag"]
    assert seeds == [] and diag["reseed_interval_s"] == 20
    b._last_reseed = bl._now() - dt.timedelta(seconds=25)
    b.get_snapshot(max_age_s=900)
    assert seeds == [1]
