"""The occupancy number is people in the building, not devices.

Pinned from the live install on 2026-08-27: two people were home and the
card said "~8 · 7 identified · 3 BLE clusters · 3 persons home". The seven
"identified" were a key fob, a test beacon, one truck beacon counted twice,
a closet beacon, a box and one phone; "3 persons home" was two person.*
entities on one Pixel plus Jordan; the two "unidentified" were a Windows
PC's non-rotating address and an AirTag-class Find My tag; Jordan's iPhone
— the one phone on the air that IS a person — never became an object.

These tests build that house and require the answer to be 2.

The cases are in the engine's suite: tests/engine/test_occupancy_people.py holds the moved cases, and the case of the
training command is in tests/engine/test_ws_occupancy_engine.py. This file keeps the helpers that other legacy files
import.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.padspan_ha import ws_occupancy
from custom_components.padspan_ha.const import DATA_MODEL, DATA_SETTINGS, DOMAIN

# Apple continuity subtype bytes (ble_enrichment.APPLE_SUBTYPES)
APPLE = {"Nearby Info": 0x10, "AirPlay": 0x09, "iBeacon": 0x02, "Find My": 0x12, "Handoff": 0x0C, "AirPods": 0x07}
MICROSOFT, GOOGLE, GARMIN, POLAR, POLAR_EU, OURA, OURA_2, WITHINGS = 6, 224, 0x0087, 0x006B, 0x00D1, 0x02B2, 0x0304, 0x03FF
LOGITECH = 0x01DA    # the old table's "Oura"


# ── builders ────────────────────────────────────────────────────────────────

def _state(entity_id, state, *, changed_s_ago=0.0, **attrs):
    # "now" at the moment THIS fixture is built, not once when the module was
    # collected. compute_occupancy_estimate measures held time against the
    # real wall clock (time.time(), ws_occupancy.py) — a module-level NOW
    # fixed at collection made "cleared 60s ago" drift later and later as the
    # suite ran, until a long enough run pushed it past MOTION_RECENT_S (120s)
    # and flipped this test to failing depending on where in the suite (and
    # how long the suite had been running) it happened to land — passed every
    # time run alone, failed only sometimes under the full ~1s-per-test suite.
    now = datetime.now(timezone.utc)
    return SimpleNamespace(entity_id=entity_id, state=state, attributes=attrs,
                           last_changed=now - timedelta(seconds=changed_s_ago))


def _person(eid, name, tracker, state="home"):
    attrs = {"friendly_name": name}
    if tracker:
        attrs["source"] = tracker
        attrs["device_trackers"] = [tracker]
    return _state(eid, state, **attrs)


def _tracker(eid, name):
    return _state(eid, "home", friendly_name=name)


def _sensor(eid, device_class, state, area, *, changed_s_ago=0.0, name=None):
    """(state, HA area) — the area is what the registry would answer."""
    return _state(eid, state, changed_s_ago=changed_s_ago, device_class=device_class,
                  friendly_name=name or eid), area


def _ad(addr, source, rssi, *, apple=None, company=None, name=None, services=()):
    manuf = {}
    if apple is not None:
        manuf["76"] = f"0x{APPLE[apple]:02X} 0x05 0x00"
    if company is not None:
        manuf[str(company)] = "0x00 0x01"
    return {"address": addr, "name": name or addr, "source": source, "rssi": rssi,
            "manufacturer_data": manuf, "service_uuids": list(services)}


def _obj(key, kind, *, label=None, room=None, age=5.0, padspan_id=None, address=None,
         linked=(), name=None, all_addresses=()):
    return {"key": key, "kind": kind, "user_label": label, "room": room, "age_s": age,
            "padspan_id": padspan_id, "address": address or key.split(":", 1)[-1],
            "linked_entities": list(linked), "name": name or label or key,
            "all_addresses": list(all_addresses)}


def _hass(monkeypatch, *, persons=(), trackers=(), sensors=(), objects=None, ads=(),
          scanners=None, settings=None, ble_missing=False):
    h = MagicMock()
    st = SimpleNamespace(data=dict(settings or {}), store=SimpleNamespace(async_save=AsyncMock()))
    scanners = scanners or {}
    mdl = SimpleNamespace(get_scanner_mappings=lambda: (
        {s: r for s, (r, _f) in scanners.items()}, {s: f for s, (_r, f) in scanners.items()}))
    pc = SimpleNamespace(data=dict(objects or {}))
    h.data = {DOMAIN: {DATA_SETTINGS: st, DATA_MODEL: mdl, "presence_coordinator": pc}}
    states = list(persons) + list(trackers) + [s for s, _a in sensors]
    areas = {s.entity_id: a for s, a in sensors}
    h.states.async_all = lambda domain=None: [
        s for s in states if domain is None or s.entity_id.startswith(domain + ".")]
    h.states.get = lambda eid: next((s for s in states if s.entity_id == eid), None)
    ble = MagicMock()
    ble.get_snapshot = lambda **kw: {"advertisements": list(ads)}
    monkeypatch.setattr(ws_occupancy, "get_bluetooth_live", lambda hass: None if ble_missing else ble)
    monkeypatch.setattr(ws_occupancy, "_entity_area_name", lambda hass, eid: areas.get(eid))
    return h


def _estimate(h):
    return asyncio.new_event_loop().run_until_complete(ws_occupancy.compute_occupancy_estimate(h))


SCANNERS = {"s1": ("Living Room", "main"), "s2": ("Kitchen", "main"), "s3": ("Bedroom", "upper")}

PERSONS = [
    _person("person.remote", "remote", "device_tracker.pixel_8_pro"),
    _person("person.pixel", "pixel", "device_tracker.pixel_8_pro"),
    _person("person.jordan", "Jordan", "device_tracker.iphone"),
    _person("person.admin", "admin", None, state="unknown"),
]
TRACKERS = [_tracker("device_tracker.pixel_8_pro", "Pixel 8 Pro"), _tracker("device_tracker.iphone", "iPhone")]

# A phone + its watch (or its last rotation): same fingerprint, both Nearby Info.
IPHONE_PAIR = [
    _ad("4F:49:7F:E7:CD:2B", "s1", -69, apple="Nearby Info"), _ad("4F:49:7F:E7:CD:2B", "s2", -80, apple="Nearby Info"),
    _ad("75:88:1D:26:CE:2B", "s1", -70, apple="Nearby Info"), _ad("75:88:1D:26:CE:2B", "s2", -81, apple="Nearby Info"),
]
NOT_PEOPLE_ON_THE_AIR = [
    _ad("7F:4B:C2:3F:12:01", "s1", -52, apple="AirPlay"), _ad("7F:4B:C2:3F:12:01", "s2", -60, apple="AirPlay"),   # Apple TV
    _ad("2E:02:12:A7:8B:69", "s1", -74, company=MICROSOFT), _ad("2E:02:12:A7:8B:69", "s2", -76, company=MICROSOFT),  # Windows PC, NRPA
    _ad("E7:AA:DF:CD:66:7D", "s1", -71, apple="Find My"), _ad("E7:AA:DF:CD:66:7D", "s2", -82, apple="Find My"),   # AirTag, static
    _ad("64:24:24:DF:5F:7A", "s1", -65, company=GOOGLE, name="Living Room TV"),
    _ad("64:24:24:DF:5F:7A", "s2", -66, company=GOOGLE, name="Living Room TV"),                                     # named hardware
    _ad("55:C0:1F:A1:C7:1B", "s1", -62, apple="iBeacon"), _ad("55:C0:1F:A1:C7:1B", "s3", -70, apple="iBeacon"),   # the Pixel's transmitter
]
THINGS = {
    "ibeacon:pixel": _obj("ibeacon:pixel", "ibeacon", label="Pixel 8 Pro", room="Living Room",
                          padspan_id="ps_pixel", address="55:C0:1F:A1:C7:1B"),
    "ble:DD:E1:C8:89:75:73": _obj("ble:DD:E1:C8:89:75:73", "ble", label="AlexBroncoKeys", room="Bedroom", padspan_id="ps_keys"),
    "ibeacon:bronco:a": _obj("ibeacon:bronco:a", "ibeacon", label="Bronco", room="Alex's Office", padspan_id="ps_bronco"),
    "ibeacon:bronco:b": _obj("ibeacon:bronco:b", "ibeacon", label="Bronco", room="Alex's Office", padspan_id="ps_bronco"),
    "ibeacon:e2c5": _obj("ibeacon:e2c5", "ibeacon", label="iBeacon e2c56db5", room="Living Room", padspan_id="ps_e2c5"),
    "ibeacon:box": _obj("ibeacon:box", "ibeacon", label="MaschineBOX", room="Spare Bedroom Closet", padspan_id="ps_box"),
    "entity:sensor.fsc_bp103b_area_last_seen": _obj("entity:sensor.fsc_bp103b_area_last_seen", "entity",
                                                    room="Alex's Office", age=None, padspan_id="ps_fsc",
                                                    name="Test Beacon Feasycom"),
}
SENSORS = [
    _sensor("binary_sensor.living_room_occupancy", "occupancy", "on", "Living Room"),
    _sensor("binary_sensor.smartsensor_occupancy", "occupancy", "on", "Bedroom", name="G7TG Occupancy"),
    _sensor("binary_sensor.alarm_di1", "motion", "on", "Utility", changed_s_ago=30 * 3600, name="Utility Room"),
    _sensor("binary_sensor.garage_radar_occupancy", "occupancy", "on", "Outside", name="Driveway Radar Occupancy"),
    _sensor("binary_sensor.pantry_motion", "motion", "off", "Pantry", changed_s_ago=3000),
]


def _the_house(monkeypatch, **over):
    kw = dict(persons=PERSONS, trackers=TRACKERS, sensors=SENSORS, objects=THINGS,
              ads=IPHONE_PAIR + NOT_PEOPLE_ON_THE_AIR, scanners=SCANNERS)
    kw.update(over)
    return _hass(monkeypatch, **kw)


BEDROOM_PAIR = [
    _ad("4F:49:7F:E7:CD:2B", "s3", -60, apple="Nearby Info"), _ad("4F:49:7F:E7:CD:2B", "s2", -85, apple="Nearby Info"),
    _ad("75:88:1D:26:CE:2B", "s3", -61, apple="Nearby Info"), _ad("75:88:1D:26:CE:2B", "s2", -86, apple="Nearby Info"),
]


# ── accuracy, from confirmed headcounts ──────────────────────────────────────

def _obs(estimated, actual):
    return {"estimated": estimated, "actual": actual}
