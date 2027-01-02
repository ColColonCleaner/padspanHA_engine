# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the notification rules, the recipients and the automations are upgraded (upgrade_rules.py), with made-up store files."""

from __future__ import annotations

from typing import Any

import pytest

from test_upgrade_devices import ONE, PHONE_KEY, THREE, TWO, Home, registry


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def recipients(home: Home) -> list[tuple]:
    """Each recipient, with its marks: by default, alarms, house notifications, morning message."""
    return home.rows(
        "SELECT coalesce(home_assistant_entity_id, home_assistant_notify_action, email_address), receives_by_default,"
        " receives_alarms, receives_house_notifications, receives_morning_message"
        " FROM notification_recipient r LEFT JOIN entity e ON e.id = notify_entity_id ORDER BY r.id"
    )


def rules(home: Home) -> list[tuple]:
    return home.rows(
        "SELECT device_id, notifies_on_room_change, watches_every_room, notifies_on_arrival, notifies_on_departure"
        " FROM notification_rule ORDER BY device_id"
    )


# -- the recipients -------------------------------------------------------------------------------------------------------


def test_each_different_target_is_one_recipient(home) -> None:
    home.facts = {"notify_entities": frozenset({"notify.phone"})}
    alerts = {
        ONE: {"on_arrive": True, "notify_service": "notify.phone", "email": "someone@example.com"},
        TWO: {"on_arrive": True, "notify_service": "phone", "email": "SOMEONE@example.com"},
        THREE: {"on_arrive": True, "notify_service": " telegram_bot.send_message "},
    }
    assert home.upgrade(follow_alerts=alerts) == []
    assert recipients(home) == [
        ("notify.phone", 0, 1, 1, 0),
        ("someone@example.com", 0, 1, 1, 0),
        ("telegram_bot.send_message", 0, 1, 1, 0),
    ]
    assert home.rows("SELECT id FROM notification_recipient WHERE notify_entity_id IS NOT NULL") == [(1,)]
    assert home.rows("SELECT device_id, notification_recipient_id FROM notification_rule_recipient ORDER BY 1, 2") == [
        (1, 1),
        (1, 2),
        (2, 1),
        (2, 2),
        (3, 3),
    ]


@pytest.mark.parametrize(
    "target",
    ["script.send_message", "light.desk", "notify.send_message", "notify.", "made @up", "a@b@c", "a" * 250 + "@b.cd"],
)
def test_a_target_that_got_nothing_goes_to_the_list(home, target) -> None:
    notes = home.upgrade(devices=registry(Keys=[ONE]), follow_alerts={ONE: {"notify_service": target}})
    assert notes == [("target_not_readable", None if "@" in target else target, "Keys", None)]
    assert recipients(home) == []


def test_five_recipients_at_most_get_the_house_notifications(home) -> None:
    alerts = {f"02:00:00:5A:5A:1{number}": {"notify_service": f"phone_{number}"} for number in range(7)}
    home.upgrade(follow_alerts=alerts)
    assert [marks[1:4] for marks in recipients(home)] == [(0, 1, 1)] * 5 + [(0, 0, 0)] * 2


def test_no_recipient_gets_the_alarms_when_these_were_off(home) -> None:
    home.upgrade({"emergency_notify": False}, follow_alerts={ONE: {"notify_service": "phone"}})
    assert recipients(home) == [("notify.phone", 0, 0, 1, 0)]


@pytest.mark.parametrize(
    ("settings", "found"),
    [
        ({"yesterday_home_enabled": True, "yesterday_home_target": "phone"}, [("notify.phone", 0, 0, 0, 1)]),
        ({"yesterday_home_enabled": True}, [("notify.persistent_notification", 0, 0, 0, 1)]),
        ({"yesterday_home_enabled": False, "yesterday_home_target": "phone"}, [("notify.phone", 0, 0, 0, 0)]),
        ({"yesterday_home_enabled": False, "yesterday_home_target": ""}, []),
    ],
)
def test_the_morning_message_has_its_recipient(home, settings, found) -> None:
    assert home.upgrade(settings) == []
    assert recipients(home) == found


def test_a_target_of_the_morning_message_that_got_nothing_goes_to_the_list(home) -> None:
    notes = home.upgrade({"yesterday_home_enabled": True, "yesterday_home_target": "light.desk"})
    assert notes == [("target_not_readable", "light.desk", None, None)]


def test_the_automatic_target_gets_what_no_other_recipient_gets(home) -> None:
    home.facts = {"automatic_notify_target": "notify.picked"}
    home.upgrade({"yesterday_home_enabled": True}, follow_alerts={ONE: {"on_arrive": True}, TWO: {"on_arrive": True}})
    assert recipients(home) == [
        ("notify.picked", 1, 1, 1, 0),
        ("notify.persistent_notification", 0, 0, 0, 1),
    ]
    assert home.rows("SELECT * FROM notification_rule_recipient") == []


@pytest.mark.parametrize(
    ("alerts", "found"), [({}, []), ({ONE: {"notify_service": "phone"}}, [("notify.phone", 0, 1, 1, 0)])]
)
def test_the_automatic_target_is_no_recipient_when_nothing_needs_it(home, alerts, found) -> None:
    home.facts = {"automatic_notify_target": "notify.picked"}
    home.upgrade(follow_alerts=alerts)
    assert recipients(home) == found


# -- the notification rules -----------------------------------------------------------------------------------------------


def test_a_rule_keeps_its_switches_and_its_rooms(home) -> None:
    alerts = {
        ONE: {"on_room_change": True, "watch_rooms": ["Hall", "Old office", "Hall", ""]},
        TWO: {"on_arrive": True, "on_depart": False},
        THREE: {"on_depart": True, "watch_rooms": []},
        f"irk:{PHONE_KEY}": {"watch_rooms": ["Hall"]},
    }
    home.upgrade(follow_alerts=alerts)
    assert rules(home) == [(1, 1, 0, 0, 0), (2, 0, 1, 1, 0), (3, 0, 1, 0, 1), (4, 0, 0, 0, 0)]
    assert home.rows(
        "SELECT device_id, r.name, retired_ms IS NOT NULL FROM notification_rule_room n JOIN room r ON r.id = n.room_id ORDER BY 1, 2"
    ) == [(1, "Hall", 0), (1, "Old office", 1), (4, "Hall", 0)]


def test_a_rule_in_which_nobody_set_anything_is_none(home) -> None:
    nothing = {"on_arrive": False, "watch_rooms": [], "email": ""}
    home.upgrade(devices=registry(Keys=[ONE]), follow_alerts={ONE: nothing, TWO: nothing, THREE: None})
    assert rules(home) == []
    assert home.rows("SELECT name FROM device") == [("Keys",)]


@pytest.mark.parametrize(
    "part", [{"email": "someone@example.com"}, {"notify_service": "phone"}, {"watch_rooms": ["Hall"]}]
)
def test_a_rule_with_no_switch_stays_when_it_names_something(home, part) -> None:
    home.upgrade(follow_alerts={ONE: part})
    assert rules(home) == [(1, 0, int("watch_rooms" not in part), 0, 0)]


def test_a_device_has_one_rule(home) -> None:
    alerts = {
        ONE: {"on_arrive": True},
        TWO: {"on_depart": True, "notify_service": "phone"},
        "made up": {"on_arrive": 1},
    }
    notes = home.upgrade(devices=registry(Keys=[ONE, TWO]), follow_alerts=alerts)
    assert rules(home) == [(1, 0, 1, 1, 0)]
    assert recipients(home) == [("notify.phone", 0, 1, 1, 0)]
    assert notes == [
        ("device_key_not_readable", "made up", None, None),
        ("device_has_another_rule", TWO, "Keys", None),
    ]


def test_a_rule_with_an_old_address_of_a_phone_finds_the_phone(home) -> None:
    alerts = {ONE: {"on_arrive": True, "padspan_id": "ps_000000000001"}}
    home.upgrade(devices=registry(Phone=[f"irk:{PHONE_KEY}"]), follow_alerts=alerts)
    assert home.rows("SELECT d.name FROM notification_rule JOIN device d ON d.id = device_id") == [("Phone",)]
    assert home.rows("SELECT * FROM identifier_address") == []


def test_an_address_of_another_device_stays_there(home) -> None:
    alerts = {ONE: {"on_arrive": True, "padspan_id": "ps_000000000002"}}
    home.upgrade(devices=registry(Keys=[ONE], Phone=[TWO]), follow_alerts=alerts)
    assert rules(home) == [(1, 0, 1, 1, 0)]


@pytest.mark.parametrize("stores", [{"follow_alerts": {ONE: {"on_arrive": True}}}, {}])
def test_a_device_with_a_rule_is_known(home, stores) -> None:
    automation = {"trigger": "arrive", "action": "turn_on", "entity_id": "light.desk", "device_key": ONE}
    home.upgrade({"excluded_objects": [ONE], "padspan_automations": [] if stores else [automation]}, **stores)
    assert home.rows("SELECT tracking_choice FROM device") == [("ignored",)]
    assert home.rows("SELECT * FROM identifier_filter_rule") == []


# -- the presence automations ---------------------------------------------------------------------------------------------


def automation(**more: Any) -> dict[str, Any]:
    return {"id": "r1", "trigger": "arrive", "device_key": ONE, "action": "turn_on", "entity_id": "light.desk"} | more


def automations(home: Home) -> list[tuple]:
    return home.rows(
        "SELECT device_id, enabled, trigger_event, entity_action, home_assistant_entity_id, entity_domain"
        " FROM presence_automation a JOIN entity e ON e.id = a.entity_id ORDER BY a.id"
    )


def test_an_automation_goes_to_the_device_with_its_key_and_to_each_one_with_its_name(home) -> None:
    rows = [
        automation(),
        automation(trigger="depart", action="turn_off", device_key="", device_label="KEYS", enabled=False),
        automation(entity_id="scene.evening", device_label="Keys"),
    ]
    devices = registry(Keys=[TWO], keys=[THREE], Bag=[ONE])
    assert home.upgrade({"padspan_automations": rows}, devices=devices) == []
    assert automations(home) == [
        (3, 1, "arrival", "turn_on", "light.desk", "light"),
        (1, 0, "departure", "turn_off", "light.desk", "light"),
        (2, 0, "departure", "turn_off", "light.desk", "light"),
        (1, 1, "arrival", "turn_on", "scene.evening", "scene"),
        (2, 1, "arrival", "turn_on", "scene.evening", "scene"),
        (3, 1, "arrival", "turn_on", "scene.evening", "scene"),
    ]


@pytest.mark.parametrize(
    "more",
    [
        {"trigger": "made up"},
        {"action": "toggle"},
        {"entity_id": "lock.door"},
        {"entity_id": "light.made up"},
        {"entity_id": "scene.evening", "action": "turn_off"},
        {"device_key": "made up"},
        {"device_key": "", "device_label": "Nobody"},
    ],
)
def test_an_automation_that_can_never_run_goes_to_the_list(home, more) -> None:
    rule = automation(**more)
    notes = home.upgrade({"padspan_automations": [rule]}, devices=registry(Keys=[TWO]))
    assert notes == [("automation_can_never_run", "r1", more.get("device_label"), rule["entity_id"])]
    assert automations(home) == []


@pytest.mark.parametrize(
    ("first", "second", "kept"),
    [
        ({}, {"action": "turn_off"}, "turn_off"),
        ({}, {"action": "turn_off", "enabled": False}, "turn_on"),
        ({"enabled": False}, {"action": "turn_off", "enabled": False}, "turn_off"),
    ],
)
def test_two_automations_with_one_device_and_one_entity_become_one(home, first, second, kept) -> None:
    rows = [automation(id="first", **first), automation(id="second", **second)]
    notes = home.upgrade({"padspan_automations": rows})
    assert [row[3] for row in automations(home)] == [kept]
    assert notes == [("second_automation", "first" if kept == "turn_off" else "second", None, "light.desk")]


def test_an_automation_that_is_no_record_goes_to_the_list(home) -> None:
    assert home.upgrade({"padspan_automations": ["broken"]}) == [("automation_can_never_run", None, None, None)]
