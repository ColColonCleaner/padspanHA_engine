# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The phone report reads Home Assistant through the engine's views, and it marks a save for the bridge
(phone_report.py, ha_views.py, report.py).

The cases that came from the legacy suite, in test_phone_report.py, give the rule stand-ins for the registries. These
cases give it the engine's real views, filled by input messages as the bridge sends them.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from padspan_engine import inputs, phone_report, report
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.storage import db


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    engine = Engine(database=connection, data_dir=tmp_path / "data")
    yield engine
    connection.close()


def _home(engine: Engine, report_on: bool) -> None:
    engine.data[DOMAIN] = {DATA_SETTINGS: SimpleNamespace(data={"telemetry_enabled": report_on})}
    inputs.apply(engine, "config_entries", {"entries": [
        {"entry_id": "e-phone", "domain": "mobile_app", "title": "Example Phone",
         "data": {"model": "iPhone16,2", "manufacturer": "Apple", "os_name": "iOS", "webhook_id": "a webhook id", "secret": "a secret"}},
        {"entry_id": "e-tablet", "domain": "mobile_app", "title": "Example Tablet", "data": {"os_name": "Android"}},
        {"entry_id": "e-key", "domain": "private_ble_device", "title": "Example Watch", "data": {"irk": "a key"}},
    ]})
    inputs.apply(engine, "devices", {"devices": [
        {"id": "dev-phone", "name": "Example Phone", "config_entry_id": "e-phone", "config_entries": ["e-phone"]},
        {"id": "dev-tablet", "name": "Example Tablet", "manufacturer": "Example Maker", "config_entries": ["e-tablet"]},
        {"id": "dev-lamp", "name": "Example Lamp", "config_entries": ["e-lights"]},
    ]})
    inputs.apply(engine, "entities", {"entities": [
        {"entity_id": "device_tracker.example_phone", "device_id": "dev-phone", "platform": "mobile_app"},
        {"entity_id": "device_tracker.example_phone_old", "device_id": "dev-phone", "platform": "mobile_app", "disabled_by": "user"},
        {"entity_id": "device_tracker.example_tablet", "device_id": "dev-tablet", "platform": "mobile_app"},
        {"entity_id": "sensor.example_tablet_ble_transmitter", "device_id": "dev-tablet", "platform": "mobile_app"},
        {"entity_id": "light.example_lamp", "device_id": "dev-lamp", "platform": "example_lights"},
    ]})
    inputs.apply(engine, "entity_states", {"states": [
        {"entity_id": "device_tracker.example_phone", "state": "home", "attributes": {"source_type": "gps"}},
        {"entity_id": "device_tracker.example_tablet", "state": "not_home", "attributes": {"source_type": "bluetooth_le"}},
        {"entity_id": "sensor.example_tablet_ble_transmitter", "state": "Transmitting", "attributes": {"Major": 100, "Minor": 7}},
        {"entity_id": "person.example_owner", "state": "home",
         "attributes": {"device_trackers": ["device_tracker.example_phone"], "source": "device_tracker.example_phone"}},
        {"entity_id": "zone.home", "state": "1", "attributes": {"latitude": 10.0, "longitude": 20.0, "radius": 100.0}},
    ]})


def test_the_rule_reads_the_apps_the_people_and_the_trackers_from_the_engines_views(engine) -> None:
    _home(engine, report_on=True)
    known = phone_report.classify(engine, {})
    apps = {app.device_id: app for app in known.apps}
    assert sorted(apps) == ["dev-phone", "dev-tablet"], "a device of no Companion app counted as an app, or an app is missing"
    phone, tablet = apps["dev-phone"], apps["dev-tablet"]
    # The kind comes from the model, the maker and the system that the config entry's allowed keys give.
    assert (phone.kind, tablet.kind) == ("iphone", "android")
    # A disabled tracker is none of the app's trackers. A tracker that hears Bluetooth is the app's, and it may not
    # say whether its phone is home.
    assert phone.trackers == ["device_tracker.example_phone"] and phone.own == ["device_tracker.example_phone"]
    assert tablet.trackers == ["device_tracker.example_tablet"] and tablet.own == []
    assert tablet.sent == ["transmitting 100 7"]
    assert [(p.entity_id, sorted(p.all_trackers)) for p in known.people] == [("person.example_owner", ["device_tracker.example_phone"])]
    assert known.zones, "the home zone of the states gave no zone"


def test_the_polls_entry_does_nothing_while_the_report_is_off_and_marks_a_save_while_it_is_on(engine) -> None:
    _home(engine, report_on=False)
    phone_report.note_poll(engine, {}, None, now=100.0, wall=1_790_000_000.0)
    assert phone_report._DATA not in engine.data[DOMAIN] and report.DATA_SAVE_DUE not in engine.data[DOMAIN]

    _home(engine, report_on=True)
    phone_report.note_poll(engine, {}, None, now=100.0, wall=1_790_000_000.0)
    counter = engine.data[DOMAIN][phone_report._DATA]
    assert counter.known is not None and counter.failed is False, "the rule could not work out who is followed"
    assert report.DATA_SAVE_DUE not in engine.data[DOMAIN], "the first poll asked for a save, and the legacy rule asks from the second refresh on"
    # After the time of a refresh the rule works it out again, and it asks for a save of the counters. The engine
    # sets its mark for the bridge.
    phone_report.note_poll(engine, {}, None, now=100.0 + phone_report.REFRESH_S + 1.0, wall=1_790_000_000.0 + phone_report.REFRESH_S + 1.0)
    assert engine.data[DOMAIN][report.DATA_SAVE_DUE] == "soon"
    report.persist_counters(engine, now=True)
    report.persist_counters(engine)
    assert engine.data[DOMAIN][report.DATA_SAVE_DUE] == "now", "a later mark for soon took the mark for now away"


def test_no_secret_of_a_config_entry_is_in_what_the_rule_holds(engine) -> None:
    _home(engine, report_on=True)
    phone_report.note_poll(engine, {}, None, now=100.0, wall=1_790_000_000.0)
    held = repr([(e.entry_id, e.data) for e in engine.config_entries.async_entries()])
    for secret in ("a webhook id", "a secret", "a key"):
        assert secret not in held
