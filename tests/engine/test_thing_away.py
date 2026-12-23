# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""An option: things nobody carries keep their room for hours.

One away timeout (default 5 min) covers every device, so keys in a drawer
read not_home five minutes after they were put there. With "Things keep their
room" set to a number of hours (Settings → Presence → Home/Away Timeout), a
device a Home Assistant person carries still goes away after the away
timeout, and any other labelled device is a thing: its area sensor and
tracker keep its last room for those hours and only then read not_home.

The option is off (0) unless a home turns it on: every labelled device no
person is linked to would count as a thing, a phone nobody linked and a car's
tag included. Off, every device goes away after the away timeout, as before.
`last_room` is there either way, and the entities never go unavailable.
"""

from __future__ import annotations
from types import SimpleNamespace
from unittest.mock import MagicMock
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.presence_rules import (
    DEFAULT_THING_AWAY_TIMEOUT_H,
    away_timeout_s,
    device_away_timeout_s,
    is_away,
    is_carried,
    thing_away_timeout_s,
)
K = "ble:AA:BB:CC:DD:EE:01"
ADDR = "AA:BB:CC:DD:EE:01"
HOUR = 3600.0
ON = {"thing_away_timeout_h": 6}      # the option turned on: things keep their room for 6 hours


def _keys(age: float, **extra) -> dict:
    return {"key": K, "kind": "ble", "address": ADDR, "user_label": "Keys", "room": "Kitchen", "age_s": age, **extra}


def _hass(settings: dict | None = None, persons: list | None = None, states: dict | None = None) -> MagicMock:
    hass = MagicMock()
    store = MagicMock()
    store.data = dict(settings or {})
    hass.data = {DOMAIN: {DATA_SETTINGS: store}}
    hass.states.async_all.side_effect = lambda domain=None: list(persons or []) if domain == "person" else []
    hass.states.get.side_effect = lambda eid: (states or {}).get(eid)
    return hass


def _person(name: str = "Alex", trackers: list | None = None, source: str | None = None):
    attrs = {"friendly_name": name, "device_trackers": list(trackers or [])}
    if source:
        attrs["source"] = source
    return SimpleNamespace(entity_id=f"person.{name.lower()}", attributes=attrs)


def _state(**attrs):
    return SimpleNamespace(attributes=attrs)


def test_the_setting_is_read_and_clamped():
    assert thing_away_timeout_s(_hass({"thing_away_timeout_h": 2})) == 2 * HOUR
    assert thing_away_timeout_s(_hass({"thing_away_timeout_h": 99})) == 48 * HOUR
    # What cannot be read as hours is off, not some number of hours.
    for unreadable in ("bad", float("nan"), float("inf"), None, [6]):
        assert thing_away_timeout_s(_hass({"thing_away_timeout_h": unreadable})) == 300.0, unreadable


def test_a_thing_is_never_dropped_sooner_than_a_person():
    # 0 = the same as the away timeout.
    assert thing_away_timeout_s(_hass({"thing_away_timeout_h": 0})) == 300.0
    assert thing_away_timeout_s(_hass({"thing_away_timeout_h": 0, "away_timeout_m": 20})) == 1200.0
    # An away timeout longer than the things' time wins.
    assert thing_away_timeout_s(_hass({"thing_away_timeout_h": 6, "away_timeout_m": 600})) == 600 * 60.0


# ── who carries what ─────────────────────────────────────────────────────────

def test_a_labelled_device_nobody_carries_is_a_thing():
    assert not is_carried(_hass(), _keys(10))
    assert not is_carried(_hass(persons=[_person("Sam", ["device_tracker.pixel"])],
                                states={"device_tracker.pixel": _state(friendly_name="Pixel")}), _keys(10))


def test_picked_for_a_person_in_people_and_devices():
    hass = _hass({"atlas_3d_carries": {"person.alex": [K]}})
    assert is_carried(hass, _keys(10))


def test_picked_under_another_key_of_the_same_device():
    """The phone wizard's iBeacon and IRK keys are one device, by its name."""
    other = "irk:0011"
    hass = _hass({"atlas_3d_carries": {"person.alex": [other]}})
    data = {K: _keys(10), other: {"key": other, "kind": "private_ble", "user_label": "keys"}}
    assert is_carried(hass, _keys(10), data)
    assert not is_carried(hass, _keys(10), {K: _keys(10)})


def test_its_own_tracker_is_on_a_person():
    hass = _hass(persons=[_person("Alex", ["device_tracker.alexs_thing"])])
    assert is_carried(hass, _keys(10), own_entity_id="device_tracker.alexs_thing")
    assert not is_carried(hass, _keys(10), own_entity_id="device_tracker.other")


def test_the_area_sensor_finds_the_tracker_on_a_person_by_its_name():
    """The sensor has no tracker id of its own: PadSpan's tracker says its label."""
    hass = _hass(persons=[_person("Alex", ["device_tracker.renamed"])],
                 states={"device_tracker.renamed": _state(user_label="Keys", friendly_name="Anything")})
    assert is_carried(hass, _keys(10))


def test_an_ha_entity_on_the_same_bluetooth_device_is_on_a_person():
    hass = _hass(persons=[_person("Alex", source="device_tracker.bermuda_keys")])
    assert is_carried(hass, _keys(10, linked_entities=["device_tracker.bermuda_keys"]))


def test_named_as_the_person_or_one_of_their_trackers():
    assert is_carried(_hass(persons=[_person("Keys")]), _keys(10))
    hass = _hass(persons=[_person("Alex", ["device_tracker.pixel_9"])],
                 states={"device_tracker.pixel_9": _state(friendly_name="Pixel 9")})
    assert is_carried(hass, _keys(10, user_label="Pixel 9"))
    assert is_carried(_hass(persons=[_person("Alex", ["device_tracker.alex_phone"])]),
                      _keys(10, user_label="Alex phone"))


def test_carried_uses_the_away_timeout_and_a_thing_the_longer_time():
    assert device_away_timeout_s(_hass(ON), _keys(10)) == 6 * HOUR
    assert device_away_timeout_s(_hass(ON, persons=[_person("Keys")]), _keys(10)) == 300.0
    assert device_away_timeout_s(_hass(), _keys(10)) == 300.0                  # the option off
