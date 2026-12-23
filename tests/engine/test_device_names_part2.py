# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Getting device makers right (the device detail plan's n1-n6, n13, n14).

The official lists behind every maker, what each list may be used for, the
wrong labels on Bluetooth → Advertisements, the tool that regenerates the
tables, and how much the usage report can see of all this. Merging and the
device identifiers have their own file (test_merge_guard.py).
"""

from __future__ import annotations
from types import SimpleNamespace

import pytest
from padspan_engine.bluetooth_live import (
    _service_info_to_record,
    _service_info_to_record_from_adv,
    receiver_type,
)


# ── n6: the wrong labels ────────────────────────────────────────────────────

def test_tx_power_minus_127_means_none_on_both_paths() -> None:
    dev = SimpleNamespace(details={}, name=None)
    si = SimpleNamespace(address="AA:BB:CC:DD:EE:FF", name=None, source="s", rssi=-60, time=0, device=dev,
                         manufacturer_data={}, service_data={}, service_uuids=[], tx_power=-127, connectable=True)
    assert _service_info_to_record(si)["tx_power"] is None
    si.tx_power = -12
    assert _service_info_to_record(si)["tx_power"] == -12
    si.tx_power = None
    si.advertisement = SimpleNamespace(tx_power=-127)
    assert _service_info_to_record(si)["tx_power"] is None
    import datetime as dt
    adv = SimpleNamespace(local_name=None, manufacturer_data={}, service_data={}, service_uuids=[], tx_power=-127)
    now = dt.datetime.now(dt.timezone.utc)
    assert _service_info_to_record_from_adv("AA:BB:CC:DD:EE:FF", "s", -60, dev, adv, now)["tx_power"] is None
    adv.tx_power = -4
    assert _service_info_to_record_from_adv("AA:BB:CC:DD:EE:FF", "s", -60, dev, adv, now)["tx_power"] == -4


# ── n14: what the usage report can see ──────────────────────────────────────

@pytest.mark.parametrize("cls,kind", [
    ("ESPHomeScanner", "esphome"), ("ShellyBLEScanner", "shelly"), ("HaScanner", "ha_adapter"),
    ("HaScannerMgmt", "ha_adapter"), ("RuuviGatewayScanner", "ruuvi"), ("SomethingNew", "other"),
])
def test_a_receiver_type_comes_from_its_scanner_class(cls, kind) -> None:
    assert receiver_type(type(cls, (), {})()) == kind
