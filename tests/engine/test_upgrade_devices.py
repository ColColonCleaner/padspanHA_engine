# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the devices and their marks are upgraded (upgrade_devices.py), with made-up store files."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from padspan_engine import upgrade
from padspan_engine.storage.connection import connect
from padspan_engine.upgrade_device_keys import DeviceKey, identity_of, parse
from padspan_engine.upgrade_run import Facts
from test_upgrade import store

NOW = 1_800_000_000_000
ONE, TWO, THREE, FOUR = (f"02:00:00:5A:5A:0{number}" for number in (1, 2, 3, 4))
UUID = "0000000a-0000-4000-8000-00000000000b"
IBEACON = f"ibeacon:{UUID}:1:2"
PHONE_KEY = "00112233445566778899aabbccddeeff"


class Home:
    """A made-up home with two rooms. Each keyword of `upgrade` is a store, and `settings` has the lists."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.data = folder / "padspan_ha"
        # More facts from the bridge, by their names in `Facts`.
        self.facts: dict[str, Any] = {}
        self.floors: tuple[str, ...] = ("Ground",)

    def upgrade(self, settings: dict[str, Any] | None = None, **stores: dict[str, Any]) -> list[tuple]:
        """Runs the upgrade. Gives the notes: the type, the key, the name and the old value."""
        store(self.folder, "settings", settings or {})
        for name, data in stores.items():
            store(self.folder, name, data)
        areas = tuple({"area_id": name.lower(), "name": name, "floor_id": "ground"} for name in ("Hall", "Kitchen"))
        floors = [{"floor_id": name.lower(), "name": name, "level": level} for level, name in enumerate(self.floors)]
        facts = Facts(tuple(floors), areas, **self.facts)
        notes = upgrade.run_upgrade(self.folder, self.data, NOW, facts=facts)
        return [
            (note.note_type, note.key, note.name, note.old_value)
            for note in notes.found
            if note.record_type not in ("configuration_key", "room")
        ]

    def rows(self, query: str) -> list[tuple]:
        with closing(connect(self.data / "padspan.db", read_only=True)) as db:
            return db.execute(query).fetchall()

    def marked(self, column: str) -> list[str | None]:
        """The name of each device with a mark."""
        return [name for (name,) in self.rows(f"SELECT name FROM device WHERE {column} ORDER BY id")]


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def registry(**devices: Any) -> dict[str, Any]:
    """The old device store, with a name and the keys for each device."""
    return {
        "devices": {
            f"ps_{number:012x}": {
                "created_at": "2026-01-02T03:04:05+00:00",
                "label": name,
                "identities": [{"kind": "mac", "value": key} for key in keys],
                "merged_from": [],
            }
            for number, (name, keys) in enumerate(devices.items(), 1)
        }
    }


# -- the keys -------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "kind", "value"),
    [
        (ONE, "address", ONE),
        (ONE.lower(), "address", ONE),
        (f"ble:{ONE}", "address", ONE),
        (f"BLE:{ONE}", "address", ONE),
        ("ble:apple:1005:9-26", "espresense", "apple:1005:9-26"),
        (IBEACON.upper(), "ibeacon", f"{UUID}:1:2"),
        (f"ibeacon:{UUID}:01:2", "ibeacon", f"{UUID}:1:2"),
        (f"{IBEACON}:{ONE}", "address", ONE),
        (f"{IBEACON}:changing", "changing", f"{UUID}:1:2"),
        (f"irk:{PHONE_KEY}", "irk", PHONE_KEY),
        (f"IRK:{bytes.fromhex(PHONE_KEY)[::-1].hex().upper()}", "irk", PHONE_KEY),
        ("entity:device_tracker.keys", "entity", "device_tracker.keys"),
        ("DEVICE_TRACKER.KEYS", "entity", "device_tracker.keys"),
        ("PS_00000000000A", "registry", "ps_00000000000a"),
    ],
)
def test_each_form_of_a_key_gives_one_key(text, kind, value) -> None:
    assert parse(text) == DeviceKey(kind, value)


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "Keys",
        "ble:",
        "irk:12",
        f"ibeacon:{UUID}:1",
        f"ibeacon:{UUID}:70000:1",
        f"ibeacon:{UUID}:1:70000",
        f"{IBEACON}:made up",
        "entity:x",
    ],
)
def test_another_text_is_no_key(text) -> None:
    assert parse(text) is None


def test_a_key_of_one_sender_holds_the_identity_too() -> None:
    assert identity_of(f"IBEACON:{UUID.upper()}:01:02:{ONE}") == f"{UUID}:1:2"
    assert identity_of(f"ibeacon:{UUID}:1:70000:{ONE}") is None
    assert identity_of(ONE) is None


# -- which keys are one device --------------------------------------------------------------------------------------------


def test_a_registered_device_keeps_its_name_its_time_and_its_keys(home) -> None:
    assert home.upgrade(devices=registry(Keys=[f"ble:{ONE}", TWO])) == []
    assert home.rows("SELECT name, created_ms FROM device") == [("Keys", 1_767_323_045_000)]
    assert home.rows("SELECT address, device_id FROM identifier_address ORDER BY id") == [(ONE, 1), (TWO, 1)]


def test_a_name_that_nobody_gave_is_none(home) -> None:
    names = {"iBeacon 0a1b2c3d": [ONE], "02-00-00-5a-5a-09": [TWO], " ": [THREE]}
    home.upgrade(devices=registry(**names))
    assert home.rows("SELECT name FROM device") == [(None,), (None,), (None,)]


def test_a_label_names_a_device_that_the_registry_does_not_have(home) -> None:
    label = {"label": "Bag", "tagged_at": "2026-01-02T03:04:06+00:00"}
    objects = {ONE: label, TWO: label | {"label": "Other"}, THREE: label | {"label": THREE}, FOUR: label}
    home.upgrade(devices=registry(**{"Keys": [TWO], " ": [FOUR]}), objects=objects)
    assert home.rows("SELECT name, created_ms FROM device ORDER BY id") == [
        ("Keys", 1_767_323_045_000),
        ("Bag", 1_767_323_045_000),
        ("Bag", 1_767_323_046_000),
    ]


def test_a_key_of_two_registered_devices_stays_with_the_first(home) -> None:
    notes = home.upgrade(devices=registry(Keys=[ONE], Bag=[ONE], Coat=["made up", TWO], Hat=[None], **{" ": []}))
    assert home.rows("SELECT name FROM device ORDER BY id") == [("Keys",), ("Coat",)]
    assert notes == [
        ("device_with_no_key", "ps_000000000002", "Bag", None),
        ("device_key_not_readable", "made up", "Coat", None),
        ("device_key_not_readable", "ps_000000000004", "Hat", None),
        ("device_with_no_key", "ps_000000000004", "Hat", None),
    ]


def test_a_mark_finds_a_device_by_the_old_id_of_a_merged_one(home) -> None:
    devices = registry(Keys=[ONE])
    devices["devices"]["ps_000000000001"]["merged_from"] = ["ps_0000000000aa"]
    home.upgrade({"followed_addrs": ["PS_0000000000AA"]}, devices=devices)
    assert home.marked("tracking_choice = 'followed'") == ["Keys"]


def test_what_a_person_made_on_a_shared_identity_goes_to_its_heir(home) -> None:
    record = {"why": "time", "since": 1_700_000_000, "macs": {ONE: 1, TWO: 2}, "heir": TWO, "lasted": ONE}
    home.upgrade(
        {"followed_addrs": [IBEACON.upper()], "distance_stationary_devices": [f"{IBEACON}:changing"]},
        devices=registry(First=[f"{IBEACON}:{ONE}"]),
        shared_beacons={"ids": {IBEACON: record}},
    )
    assert home.rows("SELECT name, tracking_choice, stationary FROM device ORDER BY id") == [
        ("First", None, 1),
        (None, "followed", 0),
    ]


def test_an_identity_that_another_device_has_stays_there(home) -> None:
    record = {"macs": {ONE: 1}, "heir": ONE}
    home.upgrade(
        {"followed_addrs": [IBEACON]}, devices=registry(Keys=[IBEACON]), shared_beacons={"ids": {IBEACON: record}}
    )
    assert home.rows("SELECT name, tracking_choice FROM device ORDER BY id") == [("Keys", "followed"), (None, None)]


def test_an_address_that_the_home_only_heard_has_no_device(home) -> None:
    heard = {"_first_seen": 1_700_000_000, "_last_seen_ts": 1_700_000_100}
    keys = (f"ble:{ONE}", "ble:name:made-up", IBEACON, "entity:device_tracker.keys")
    home.upgrade(object_history=dict.fromkeys(keys, heard))
    assert home.rows("SELECT count(*) FROM device") == [(2,)]
    assert home.rows("SELECT address, espresense_id, device_id FROM identifier_address ORDER BY id") == [
        (ONE, None, None),
        (None, "name:made-up", None),
    ]
    assert home.rows(
        "SELECT home_assistant_entity_id, device_id FROM identifier_entity JOIN entity e ON e.id = entity_id"
    ) == [("device_tracker.keys", 2)]


# -- the marks ------------------------------------------------------------------------------------------------------------


def test_each_list_sets_its_mark(home) -> None:
    devices = registry(Keys=[ONE], Plug=[TWO], Lamp=[THREE], Tag=[IBEACON])
    notes = home.upgrade(
        {
            "followed_addrs": [ONE],
            "distance_stationary_devices": [f"ble:{TWO}"],
            "beacon_tune_disabled": [ONE],
            "beacon_group_overrides": {TWO: "solo:made-up", THREE: "made-up-model"},
        },
        devices=devices,
        fabric={"beacon_positions_m": {f"ble:{THREE}": {"x_m": 1, "y_m": 2}}},
        guests={"tags": {"ps_000000000004": {"label": "Tag", "key": "gone"}}},
    )
    assert notes == []
    assert home.marked("tracking_choice = 'followed'") == ["Keys"]
    assert home.marked("stationary") == ["Plug", "Lamp"]
    assert home.marked("alone_in_beacon_report") == ["Keys", "Plug"]
    assert home.marked("guest_tag") == ["Tag"]


def test_a_mark_creates_a_device_that_no_store_had(home) -> None:
    notes = home.upgrade({"followed_addrs": [ONE, "made up", "ps_0000000000bb"]})
    assert notes == [("device_key_not_readable", key, None, None) for key in ("made up", "ps_0000000000bb")]
    assert home.rows("SELECT name, tracking_choice FROM device") == [(None, "followed")]


def test_a_guest_tag_with_a_new_id_is_found_by_its_key(home) -> None:
    tags = {"ps_0000000000ff": {"label": "Tag", "key": "gone", "keys": [ONE]}, "ps_0000000000fe": {"key": TWO}}
    notes = home.upgrade(devices=registry(Tag=[ONE]), guests={"tags": tags | {"ps_0000000000fd": {}}})
    assert notes == [("device_key_not_readable", "ps_0000000000fd", None, None)]
    assert home.rows("SELECT name, guest_tag FROM device") == [("Tag", 1), (None, 1)]


def test_the_lights_do_not_follow_the_devices_that_a_person_named(home) -> None:
    notes = home.upgrade(
        {
            "lights_follow_people": {
                "keys": False,
                "bag": True,
                "tag": True,
                "gone": False,
                "car": False,
                "m" * 80: False,
            }
        },
        devices=registry(Keys=[ONE], Bag=[TWO], Tag=[THREE], Car=[FOUR], **{"M" * 90: [IBEACON]}),
        guests={"tags": {"ps_000000000003": {}, "ps_000000000004": {}}},
    )
    assert home.marked("switches_room_lights = 0") == ["Keys", "Car", "M" * 90]
    assert notes == [
        ("lights_do_not_follow_a_guest_tag", "tag", "tag", None),
        ("lights_choice_for_no_device", "gone", "gone", None),
    ]


# -- the persons ----------------------------------------------------------------------------------------------------------


def carriers(home: Home) -> list[tuple]:
    return home.rows(
        "SELECT d.name, home_assistant_entity_id FROM device d LEFT JOIN person p ON p.id = d.person_id"
        " LEFT JOIN entity e ON e.id = p.entity_id ORDER BY d.id"
    )


def test_a_device_goes_to_the_first_person_who_has_it_in_a_list(home) -> None:
    notes = home.upgrade(
        {
            "atlas_3d_carries": {"person.a": [ONE, TWO, ONE], "person.b": [ONE, THREE], "light.made_up": [ONE]},
            "distance_stationary_devices": [TWO, THREE],
        },
        devices=registry(Keys=[ONE], Phone=[TWO], Tag=[THREE]),
        guests={"tags": {"ps_000000000003": {}}},
    )
    assert carriers(home) == [("Keys", "person.a"), ("Phone", "person.a"), ("Tag", None)]
    assert home.marked("stationary") == []
    assert notes == [
        ("device_has_another_person", ONE, "Keys", "person.b"),
        ("guest_tag_has_no_person", THREE, "Tag", "person.b"),
        ("entity_id_not_readable", "light.made_up", None, None),
        ("carried_device_is_not_stationary", TWO, "Phone", None),
        ("carried_device_is_not_stationary", THREE, "Tag", None),
    ]


def test_a_device_with_the_name_of_a_person_goes_to_a_person_with_no_list(home) -> None:
    home.facts = {"persons": {"person.a": "Ann", "person.b": "Ben"}}
    home.upgrade(
        {"atlas_3d_carries": {"person.b": [THREE, FOUR]}},
        devices=registry(ann=[ONE], Ben=[TWO], Phone=[THREE], Ann=[FOUR], ANN=[IBEACON], aNN=[f"irk:{PHONE_KEY}"]),
        guests={"tags": {"ps_000000000005": {}}},
    )
    assert carriers(home) == [
        ("ann", "person.a"),
        ("Ben", None),
        ("Phone", "person.b"),
        ("Ann", "person.b"),
        ("ANN", None),
        ("aNN", "person.a"),
    ]


def test_no_note_holds_the_key_of_a_phone(home) -> None:
    other = f"irk:{PHONE_KEY[:-1]}0"
    home.upgrade(
        {
            "atlas_3d_carries": {"person.a": [f"irk:{PHONE_KEY}"], "person.b": [f"irk:{PHONE_KEY}"]},
            "distance_stationary_devices": [f"irk:{PHONE_KEY}"],
            "room_tag_map": {"Hall": [f"irk:{PHONE_KEY}", "irk:12345"], "Kitchen": [f"irk:{PHONE_KEY}"]},
            "excluded_objects": [other, "irk:67890"],
        },
        devices=registry(Broken=["irk:abcdef"]),
    )
    notes = str(home.rows("SELECT * FROM upgrade_note"))
    assert all(digits not in notes for digits in (PHONE_KEY, other[4:], "12345", "67890", "abcdef"))
    assert notes.count("'irk'") == 6


# -- the expected rooms ---------------------------------------------------------------------------------------------------


def test_a_device_belongs_in_the_room_of_the_action(home) -> None:
    notes = home.upgrade(
        {
            "room_tag_map": {
                "Hall": [ONE, TWO, THREE, "device_tracker.bag"],
                "Kitchen": [ONE],
                "Old office": [IBEACON],
            },
            "distance_stationary_devices": [TWO],
        },
        devices=registry(Keys=[ONE], Plug=[TWO], Lamp=[THREE]),
        fabric={"beacon_positions_m": {THREE: {}}},
    )
    assert home.rows(
        "SELECT d.name, r.name FROM device d LEFT JOIN room r ON r.id = expected_room_id ORDER BY d.id"
    ) == [
        ("Keys", "Hall"),
        ("Plug", "Hall"),
        ("Lamp", None),
        (None, "Hall"),
        (None, "Old office"),
    ]
    assert notes == [("device_has_another_room", ONE, "Keys", "Kitchen")]


def test_a_carried_device_with_an_old_place_keeps_its_room(home) -> None:
    home.upgrade(
        {"atlas_3d_carries": {"person.a": [ONE]}, "room_tag_map": {"Hall": [ONE]}},
        fabric={"beacon_positions_m": {ONE: {}}},
    )
    assert home.rows("SELECT r.name FROM device d JOIN room r ON r.id = expected_room_id") == [("Hall",)]


# -- the beacon of a scanner ----------------------------------------------------------------------------------------------


def test_a_scanner_gets_the_device_that_is_its_own_beacon(home) -> None:
    beacon = "ibeacon:fde3b150-2f64-43ba-aee9-867f75ee4a6f:{}:{}"
    first, shared = beacon.format(0x0100 + 0x5A, 0x5A01), beacon.format(0x0100 + 0x5A, 0x5A02)
    home.upgrade(
        {"scanner_offsets": {ONE: 1, TWO: 1, "03:00:00:5A:5A:02": 1, "tasmota_a": 1}},
        devices=registry(First=[first], Shared=[shared]),
        fabric={"beacon_positions_m": {first: {"kind": "receiver_beacon"}}},
    )
    assert home.rows(
        "SELECT feed_source_id, d.name, stationary FROM scanner s JOIN device d ON d.id = s.device_id"
    ) == [(ONE, "First", 0)]


def test_a_room_with_no_name_is_a_retired_one(home) -> None:
    home.upgrade({"room_tag_map": {"": [ONE]}}, devices=registry(Keys=[ONE]))
    query = "SELECT r.name, r.retired_ms IS NULL FROM device d JOIN room r ON r.id = d.expected_room_id"
    assert home.rows(query) == [("?", 0)]
