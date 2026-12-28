# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine gives a moved rule the facts of Home Assistant under the names that the rule reads (ha_views.py, context.py)."""
from __future__ import annotations

import asyncio
import datetime as dt
import threading

import pytest

from padspan_engine import ha_views, presence_rules, util
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.contract import messages
from padspan_engine.context import Engine
from padspan_engine.ha_views import Areas, States
from padspan_engine.storage import db

STATES = [
    {"entity_id": "person.example_owner", "state": "home", "attributes": {"friendly_name": "Example Owner", "source": "device_tracker.example_phone"},
     "last_changed": 1_790_000_000.0},
    {"entity_id": "zone.home", "state": "1", "attributes": {"latitude": 10.0, "longitude": 20.0, "radius": 100.0},
     "last_changed": "2026-09-21T14:13:20+00:00"},
    {"entity_id": "device_tracker.example_phone", "state": "not_home", "attributes": {}},
]


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield Engine(database=connection, data_dir=tmp_path / "data")
    connection.close()


def test_the_states_answer_as_home_assistants_state_machine_does() -> None:
    states = States()
    states.replace(STATES)
    person = states.get("person.example_owner")
    assert (person.state, person.domain, person.object_id, person.name) == ("home", "person", "example_owner", "Example Owner")
    assert person.last_changed == dt.datetime.fromtimestamp(1_790_000_000.0, tz=dt.timezone.utc) == person.last_updated
    assert states.get("PERSON.Example_Owner") is person and states.get("person.nobody") is None
    assert [s.entity_id for s in states.async_all("zone")] == ["zone.home"]
    assert [s.entity_id for s in states.async_all(["zone", "person"])] == ["person.example_owner", "zone.home"]
    assert len(states.async_all()) == 3 and states.async_entity_ids("device_tracker") == ["device_tracker.example_phone"]
    assert states.get("zone.home").last_changed == dt.datetime(2026, 9, 21, 14, 13, 20, tzinfo=dt.timezone.utc)
    tracker = states.get("device_tracker.example_phone")
    assert tracker.name == "example phone" and tracker.last_changed is None and tracker.attributes == {}


def test_a_new_message_replaces_the_whole_set() -> None:
    states, areas = States(), Areas()
    states.replace(STATES)
    states.replace(STATES[:1] + [{"state": "no entity id"}, "no object"])
    assert states.async_entity_ids() == ["person.example_owner"]
    areas.replace([{"id": "hall", "name": "Hall", "floor_id": "ground"}, {"id": "den", "name": "Den"}])
    assert [(a.id, a.name, a.floor_id) for a in areas.async_list_areas()] == [("hall", "Hall", "ground"), ("den", "Den", None)]
    assert areas.async_get_area("den").name == "Den" and areas.async_get_area("attic") is None
    areas.replace([])
    assert areas.async_list_areas() == []


DEVICES = [
    {"id": "dev-receiver", "name": "hall-proxy", "name_by_user": "Hall proxy", "area_id": "hall", "identifiers": [["esphome", "5A5A00000001"]],
     "connections": [["mac", "02:00:00:5A:5A:01"]], "config_entries": ["entry-esphome"], "config_entry_id": "entry-esphome",
     "manufacturer": "Example Maker", "model": "Proxy 1", "sw_version": "2026.11.0"},
    {"id": "dev-lamp", "name": "Den lamp", "area_id": "den", "identifiers": [["example_lights", "lamp-1"], "not a pair"],
     "config_entries": ["entry-lights", "entry-other"], "via_device_id": "dev-receiver"},
    {"name": "no id"},
]
ENTITIES = [
    {"entity_id": "sensor.hall_proxy_uptime", "device_id": "dev-receiver", "platform": "esphome", "config_entry_id": "entry-esphome",
     "unique_id": "5A5A00000001-uptime"},
    {"entity_id": "light.den_lamp", "device_id": "dev-lamp", "area_id": "den", "platform": "example_lights"},
    {"entity_id": "switch.den_fan", "area_id": "den"},
    {"device_id": "no entity id"},
]


def test_the_registries_answer_through_the_names_of_home_assistants_helper_modules(engine) -> None:
    engine.areas.replace([{"id": "hall", "name": "Hall", "floor_id": "ground"}, {"id": "den", "name": "Den"}])
    engine.floors.replace([{"floor_id": "ground", "name": "Ground", "level": 0}, {"floor_id": "upper", "name": "Upper", "level": 1},
                           {"name": "no floor id"}])
    engine.devices.replace(DEVICES)
    engine.entities.replace(ENTITIES)

    assert ha_views.area_registry.async_get(engine) is engine.areas
    floors = ha_views.floor_registry.async_get(engine)
    assert [(f.floor_id, f.name, f.level) for f in floors.async_list_floors()] == [("ground", "Ground", 0), ("upper", "Upper", 1)]

    devices = ha_views.device_registry.async_get(engine)
    assert devices is engine.devices and sorted(devices.devices) == ["dev-lamp", "dev-receiver"]
    receiver = devices.async_get("dev-receiver")
    assert (receiver.name, receiver.name_by_user, receiver.area_id) == ("hall-proxy", "Hall proxy", "hall")
    assert receiver.identifiers == {("esphome", "5A5A00000001")} and receiver.connections == {("mac", "02:00:00:5A:5A:01")}
    assert (receiver.manufacturer, receiver.model, receiver.sw_version) == ("Example Maker", "Proxy 1", "2026.11.0")
    lamp = devices.async_get("dev-lamp")
    assert lamp.identifiers == {("example_lights", "lamp-1")} and lamp.via_device_id == "dev-receiver" and lamp.name_by_user is None
    assert devices.async_get("dev-nothing") is None
    assert [d.id for d in ha_views.device_registry.async_entries_for_area(devices, "den")] == ["dev-lamp"]

    entities = ha_views.entity_registry.async_get(engine)
    assert entities is engine.entities and len(entities.entities) == 3
    uptime = entities.async_get("sensor.hall_proxy_uptime")
    assert (uptime.device_id, uptime.platform, uptime.config_entry_id, uptime.unique_id, uptime.area_id) == (
        "dev-receiver", "esphome", "entry-esphome", "5A5A00000001-uptime", None)
    assert [e.entity_id for e in ha_views.entity_registry.async_entries_for_area(entities, "den")] == ["light.den_lamp", "switch.den_fan"]
    assert [e.entity_id for e in ha_views.entity_registry.async_entries_for_device(entities, "dev-lamp")] == ["light.den_lamp"]
    assert entities.async_get("light.nothing") is None


def test_a_disabled_entity_and_a_child_device_count_as_in_home_assistant(engine) -> None:
    """Home Assistant 2026.12: entity_registry.async_entries_for_device leaves a disabled entity out unless the caller
    asks for it, and device_registry.async_entries_for_area gives a child device that takes its parent's area."""
    engine.devices.replace(DEVICES + [{"id": "dev-child", "name": "Lamp channel", "via_device_id": "dev-lamp", "effective_area_id": "den"}])
    engine.entities.replace(ENTITIES + [{"entity_id": "light.den_lamp_night", "device_id": "dev-lamp", "disabled_by": "user"}])
    for_device = ha_views.entity_registry.async_entries_for_device
    assert [e.entity_id for e in for_device(engine.entities, "dev-lamp")] == ["light.den_lamp"]
    assert [e.entity_id for e in for_device(engine.entities, "dev-lamp", include_disabled_entities=True)] == [
        "light.den_lamp", "light.den_lamp_night"]
    assert engine.entities.async_get("light.den_lamp").disabled_by is None
    assert [d.id for d in ha_views.device_registry.async_entries_for_area(engine.devices, "den")] == ["dev-lamp", "dev-child"]
    assert engine.devices.async_get("dev-child").area_id is None
    # A device carries Home Assistant's word for who disabled it, and an enabled device carries none.
    engine.devices.replace(DEVICES + [{"id": "dev-off", "name": "Spare plug", "area_id": "den", "disabled_by": "user"}])
    assert engine.devices.async_get("dev-off").disabled_by == "user"
    assert engine.devices.async_get("dev-lamp").disabled_by is None


def test_an_input_message_reaches_its_view_and_each_view_reads_the_contracts_keys(engine) -> None:
    assert ha_views.apply_input(engine, "areas", {"areas": [{"id": "hall", "name": "Hall"}], "floors": [{"floor_id": "ground", "name": "Ground"}]})
    assert ha_views.apply_input(engine, "entity_states", {"states": STATES})
    assert ha_views.apply_input(engine, "devices", {"devices": DEVICES})
    assert ha_views.apply_input(engine, "entities", {"entities": ENTITIES})
    counts = (len(engine.areas.async_list_areas()), len(engine.floors.async_list_floors()), len(engine.states.async_all()),
              len(engine.devices.devices), len(engine.entities.entities))
    assert counts == (1, 1, 3, 2, 3)
    # A message is whole: a list that it does not hold is empty after it.
    assert ha_views.apply_input(engine, "areas", {"areas": [{"id": "den", "name": "Den"}]})
    assert [a.id for a in engine.areas.async_list_areas()] == ["den"] and engine.floors.async_list_floors() == []
    assert ha_views.apply_input(engine, "devices", {"devices": "no list"}) and engine.devices.devices == {}
    # A kind that no view holds changes nothing, and the caller learns it.
    assert not ha_views.apply_input(engine, "receivers", {"receivers": []}) and len(engine.states.async_all()) == 3

    # Each view kind is a kind of the contract, and each view class reads exactly the contract's keys.
    assert set(messages.VIEW_LISTS) <= set(messages.INPUT_KINDS)
    for view_class, keys in ((ha_views.AreaEntry, messages.AREA_KEYS), (ha_views.FloorEntry, messages.FLOOR_KEYS),
                             (ha_views.EntityState, messages.STATE_KEYS), (ha_views.DeviceEntry, messages.DEVICE_KEYS),
                             (ha_views.EntityEntry, messages.ENTITY_KEYS)):
        assert set(view_class.__slots__) == set(keys), f"{view_class.__name__} and the contract name other keys"


def test_a_config_entry_reaches_the_engine_with_the_contracts_few_facts_and_never_with_a_secret(engine) -> None:
    """A config entry of Home Assistant holds secrets. The bridge sends none of them. This case sends them all the
    same, as a fault on the other side would, and reads what the engine keeps."""
    sent = {"entries": [
        {"entry_id": "entry-app", "domain": "mobile_app", "title": "Example Phone",
         "data": {"model": "Example Model", "manufacturer": "Example Maker", "os_name": "Example OS", "webhook_id": "a webhook id",
                  "secret": "a secret", "cloudhook_url": "an address", "app_data": {"irk": "a key"}}},
        {"entry_id": "entry-key", "domain": "private_ble_device", "title": "Example Phone key", "data": {"irk": "a key"}},
        {"entry_id": "entry-other", "domain": "example_cloud", "title": "Example Cloud", "data": {"token": "a token"}},
        {"entry_id": "entry-bermuda", "domain": "bermuda", "title": "Bermuda", "data": {"devices": ["an address"]}},
        {"domain": "mobile_app", "title": "no entry id"},
        "no object",
    ]}
    assert ha_views.apply_input(engine, "config_entries", sent)
    apps = engine.config_entries.async_entries("mobile_app")
    assert [(e.entry_id, e.domain, e.title) for e in apps] == [("entry-app", "mobile_app", "Example Phone")]
    assert apps[0].data == {"model": "Example Model", "manufacturer": "Example Maker", "os_name": "Example OS"}
    keys = engine.config_entries.async_entries("private_ble_device")
    assert [e.entry_id for e in keys] == ["entry-key"] and keys[0].data == {}, "a phone key reached the engine through a config entry"
    assert engine.config_entries.async_entries("example_cloud") == [], "an entry of a domain that the contract does not name was kept"
    # The snapshot build reads which entries are Bermuda's, by their ids, and nothing of their data.
    bermuda = engine.config_entries.async_entries("bermuda")
    assert [(e.entry_id, e.data) for e in bermuda] == [("entry-bermuda", {})]
    assert sorted(e.entry_id for e in engine.config_entries.async_entries()) == ["entry-app", "entry-bermuda", "entry-key"]
    # Nothing of the sent secrets is anywhere in what the view holds.
    held = repr([(e.entry_id, e.domain, e.title, e.data) for e in engine.config_entries.async_entries()])
    for secret in ("a webhook id", "a secret", "an address", "a key", "a token"):
        assert secret not in held, f"{secret!r} is in the engine's view"
    assert set(ha_views.ConfigEntry.__slots__) == set(messages.CONFIG_ENTRY_KEYS)
    assert set(messages.CONFIG_ENTRY_DATA) == {"mobile_app", "private_ble_device", "bermuda", "esphome"}
    assert messages.CONFIG_ENTRY_DATA["private_ble_device"] == () and messages.CONFIG_ENTRY_DATA["bermuda"] == ()
    # An ESPHome entry holds a device's encryption key and its password. The engine gets the entry's id and title.
    assert messages.CONFIG_ENTRY_DATA["esphome"] == ()
    assert ha_views.apply_input(engine, "config_entries", {"entries": [
        {"entry_id": "entry-proxy", "domain": "esphome", "title": "Hall proxy",
         "data": {"host": "an address", "noise_psk": "a key", "password": "a secret"}}]})
    proxy = engine.config_entries.async_get_entry("entry-proxy")
    assert (proxy.domain, proxy.title, proxy.data) == ("esphome", "Hall proxy", {})
    assert engine.config_entries.async_get_entry("entry-app") is None, "a message is whole: the earlier entries are gone"
    # A message is whole.
    assert ha_views.apply_input(engine, "config_entries", {"entries": []}) and engine.config_entries.async_entries() == []


def test_the_legacy_readers_of_a_device_read_the_engines_view(engine) -> None:
    engine.devices.replace(DEVICES)
    devices = util.ha_devices(ha_views.device_registry.async_get(engine))
    assert [d.id for d in devices] == ["dev-receiver", "dev-lamp"]
    # A device with one config entry of its own gives that entry. A device with no such entry gives its set.
    assert util.ha_device_config_entries(devices[0]) == {"entry-esphome"}
    assert util.ha_device_config_entries(devices[1]) == {"entry-lights", "entry-other"}


def test_a_moved_rule_reads_the_engines_settings_areas_and_states_with_its_legacy_lines(engine) -> None:
    class Settings:
        data = {"away_timeout_m": 12}

    assert presence_rules.away_timeout_s(engine) == 300.0              # no settings yet: the default of 5 minutes
    engine.data[DOMAIN] = {DATA_SETTINGS: Settings()}
    engine.areas.replace([{"id": "hall", "name": "Hall"}, {"id": "den", "name": "Den"}])
    engine.states.replace(STATES)
    rooms = {presence_rules.place_name("Hall"), presence_rules.place_name("Den")}
    assert rooms <= presence_rules.known_rooms(engine)
    context = presence_rules.home_context(engine, objects=[])
    assert rooms <= context["rooms"] and context["zones"] == presence_rules.home_zones(engine.states.async_all("zone"))
    assert context["zones"], "the zone of the input message gave no zone"
    assert presence_rules.away_timeout_s(engine) == 720.0


def test_the_engine_runs_a_blocking_function_and_a_coroutine_under_the_legacy_names(engine) -> None:
    async def run() -> tuple[str, str, str]:
        thread = await engine.async_add_executor_job(lambda: threading.current_thread().name)

        async def named() -> str:
            return asyncio.current_task().get_name()

        return thread, await engine.async_create_task(named(), name="padspan test task"), threading.current_thread().name

    worker, task_name, loop_thread = asyncio.run(run())
    assert worker != loop_thread and task_name == "padspan test task"


def test_the_engine_keeps_a_background_task_until_it_ends(engine) -> None:
    async def run() -> tuple[int, str, int]:
        gate = asyncio.Event()

        async def work() -> str:
            await gate.wait()
            return asyncio.current_task().get_name()

        task = engine.async_create_background_task(work(), "padspan forest training")
        held = len(engine.background_tasks)
        gate.set()
        name = await task
        await asyncio.sleep(0)
        return held, name, len(engine.background_tasks)

    assert asyncio.run(run()) == (1, "padspan forest training", 0)
