# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The name of PadSpan's own Home Assistant device for a tracked object, and the
receiver name in a per-receiver distance sensor.

A label that holds only the object's address carries no name. A stored label
of that form made each tracked SwitchBot meter's device read as its address,
while the snapshot's best_name already held the meter's Home Assistant name.
"""

from __future__ import annotations

import sys
import types
from types import SimpleNamespace

import pytest

import tests.conftest  # noqa: F401  (HA stubs)

from custom_components.padspan_ha.device_detail import own_device_name
from custom_components.padspan_ha.ws_common import radio_names_by_source

ADDR = "D0:B4:5A:5A:5A:1A"


@pytest.fixture()
def P(monkeypatch):
    monkeypatch.setattr(sys.modules["homeassistant.components.sensor"], "SensorStateClass",
                        SimpleNamespace(MEASUREMENT="measurement"), raising=False)
    mod = types.ModuleType("homeassistant.components.binary_sensor")
    mod.BinarySensorEntity = type("BinarySensorEntity", (), {})
    mod.BinarySensorDeviceClass = SimpleNamespace(OCCUPANCY="occupancy")
    sys.modules.setdefault("homeassistant.components.binary_sensor", mod)
    from custom_components.padspan_ha import device_tracker, sensor
    return SimpleNamespace(T=device_tracker, S=sensor)


def _entity(cls, obj, radio_names=None, **extra):
    e = cls.__new__(cls)
    e.coordinator = SimpleNamespace(data={"k": obj}, radio_names=radio_names or {})
    e._key = "k"
    e._init_uid = "uid"
    e._uid_key = "uid"
    e._init_label = own_device_name(obj, "k")
    for attr, value in extra.items():
        setattr(e, attr, value)
    return e


def test_every_tracker_device_reads_the_home_assistant_name(P):
    obj = {"user_label": ADDR, "name": ADDR, "address": ADDR, "kind": "ble",
           "best_name": "Climate - AC Condenser", "name_source": "device"}
    for cls, extra in ((P.T.PadSpanDeviceTracker, {}), (P.S.PadSpanAreaSensor, {}),
                       (P.S.PadSpanDistanceSensor, {}),
                       (P.S.PadSpanScannerDistanceSensor, {"_source": "90:A9:5A:5A:5A:0C"})):
        e = _entity(cls, obj, **extra)
        assert e.device_info["name"] == "Climate - AC Condenser", cls.__name__


def test_a_per_receiver_sensor_names_the_receiver(P):
    obj = {"name": ADDR, "address": ADDR, "kind": "ble"}
    e = _entity(P.S.PadSpanScannerDistanceSensor, obj, {"90:A9:5A:5A:5A:0C": "Kitchen Kiosk"},
                _source="90:A9:5A:5A:5A:0C")
    assert e.name == "Distance Kitchen Kiosk"


def test_a_per_receiver_sensor_keeps_the_source_for_an_unknown_receiver(P):
    obj = {"name": ADDR, "address": ADDR, "kind": "ble"}
    e = _entity(P.S.PadSpanScannerDistanceSensor, obj, {}, _source="kitchen_proxy")
    assert e.name == "Distance kitchen_proxy"


def test_radio_names_by_source_takes_each_display_name():
    radios = [{"source": "90:A9:5A:5A:5A:0C", "display_name": "Kitchen Kiosk"},
              {"source": "90:AA:5A:5A:5A:0E", "display_name": "90:AA:5A:5A:5A:0E"},
              {"source": "kitchen_proxy"}, {"display_name": "No source"}]
    assert radio_names_by_source(radios) == {"90:A9:5A:5A:5A:0C": "Kitchen Kiosk"}
