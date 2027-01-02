# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The old keys for the bridge and for the automations (upgrade_old_keys.py), with made-up store files."""

from __future__ import annotations

import pytest

from test_upgrade_devices import IBEACON, ONE, PHONE_KEY, TWO, Home, registry
from test_upgrade_light_groups import group

OTHER_ORDER = bytes.fromhex(PHONE_KEY)[::-1].hex()


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def automation_keys(home: Home, key_type: str) -> dict[str, int]:
    query = f"SELECT pre_engine_key, device_id FROM upgrade_automation_key WHERE key_type = '{key_type}'"
    return dict(home.rows(query))


def bridge_keys(home: Home, thing_type: str) -> dict[str, int]:
    query = f"SELECT pre_engine_key, {thing_type}_id FROM upgrade_bridge_key WHERE thing_type = '{thing_type}'"
    return dict(home.rows(query))


def test_a_device_has_each_key_in_each_form(home) -> None:
    devices = registry(
        Keys=[ONE],
        Phone=[f"irk:{PHONE_KEY}"],
        Bag=[IBEACON],
        Watch=["entity:device_tracker.watch"],
        Node=["ble:node:1"],
    )
    devices["devices"]["ps_000000000001"]["merged_from"] = ["ps_0000000000aa"]
    home.upgrade(devices=devices)
    events = {
        f"ble:{ONE}": 1,
        f"irk:{PHONE_KEY}": 2,
        f"irk:{OTHER_ORDER}": 2,
        IBEACON: 3,
        "entity:device_tracker.watch": 4,
        "ble:node:1": 5,
    }
    attributes = {f"ps_{number:012x}": number for number in range(1, 6)} | {"ps_0000000000aa": 1}
    assert automation_keys(home, "event") == events
    assert automation_keys(home, "attribute") == attributes
    assert bridge_keys(home, "device") == events | attributes | {ONE: 1, "device_tracker.watch": 4}


def test_the_senders_of_a_shared_identity_have_their_own_keys(home) -> None:
    """The sender that took the old device over has the key with the identity alone."""
    record = {"macs": {ONE: 1, TWO: 2, "no address": 3}, "heir": TWO, "lasted": ONE}
    home.upgrade(shared_beacons={"ids": {IBEACON: record, "bad": None}})
    assert automation_keys(home, "event") == {
        f"ble:{ONE}": 1,
        f"ble:{TWO}": 2,
        IBEACON: 2,
        f"{IBEACON}:changing": 1,
        f"{IBEACON}:{ONE}": 1,
        f"{IBEACON}:{TWO}": 2,
    }


def test_each_other_thing_has_its_old_key(home) -> None:
    zone = {"name": "Desk", "floor_id": "ground", "type": "poly", "points_m": [[0, 0], [1, 0], [1, 1]]}
    home.upgrade(
        {"scanner_offsets": {TWO: 3}, "power_teams": [group(id="team_1")]},
        subzones={"zones": {"sz_1": zone}},
        vacuum={"robot": {"entity": "vacuum.robo"}, "fleet": [{"id": "1"}, {"id": "2", "name": "Upstairs"}]},
        **{"vacuum.2": {"robot": {"entity": "vacuum.other"}}},
    )
    assert bridge_keys(home, "scanner") == {TWO: 1}
    assert bridge_keys(home, "subzone") == {"sz_1": 1}
    assert bridge_keys(home, "vacuum") == {"1": 1, "2": 2}
    assert bridge_keys(home, "light_group") == {"team_1": 1}


def test_a_home_with_no_things_has_no_old_keys(home) -> None:
    home.upgrade()
    assert home.rows(
        "SELECT (SELECT count(*) FROM upgrade_bridge_key) + (SELECT count(*) FROM upgrade_automation_key)"
    ) == [(0,)]


def test_a_thing_with_an_empty_key_has_no_key_for_the_bridge(home) -> None:
    zone = {"name": "Desk", "floor_id": "ground", "type": "poly", "points_m": [[0, 0], [1, 0], [1, 1]]}
    notes = home.upgrade({"scanner_offsets": {"": 3, TWO: 3}}, subzones={"zones": {"": zone}})
    assert notes == [("scanner_without_key", None, None, None)]
    assert bridge_keys(home, "scanner") == {TWO: 1}
    assert bridge_keys(home, "subzone") == {}
    assert home.rows("SELECT name FROM subzone") == [("Desk",)]
