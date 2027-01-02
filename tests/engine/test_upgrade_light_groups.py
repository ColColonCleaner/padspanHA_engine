# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the WLED lights, the light groups and their curves are upgraded (upgrade_light_groups.py), with made-up store files."""

from __future__ import annotations

import json
from typing import Any

import pytest

from test_upgrade_devices import NOW, Home

FIRST, SECOND, THIRD = (f"02:00:00:5A:5A:0{number}" for number in (1, 2, 3))
SYNC = {"send": {"en": True, "grp": 1}, "recv": {"grp": 1}}
AT = 1_700_000_000


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def bare(address: str) -> str:
    """An address as the old store of WLED lights has it."""
    return address.replace(":", "").lower()


# -- the WLED lights ------------------------------------------------------------------------------------------------------


def look(at: float | None, **state: Any) -> dict[str, Any]:
    return {
        "at": at,
        "state": {"bri": 9} | state,
        "setup": {"leds": 30},
        "fw": "16.0.1",
        "arch": "esp32",
        "warnings": ["w"],
    }


def test_a_wled_light_keeps_what_controls_it_and_its_states(home) -> None:
    records = {
        bare(FIRST): {
            "device_id": "one",
            "join": "padspan",
            "hold": False,
            "sync_off": "live",
            "prior_sync": {"cfg": SYNC, "live": {}, "at": AT},
            "look": look(AT + 5),
            "history": [look(AT, bri=3), None, {"at": 1}],
        },
        bare(SECOND): {"device_id": "two", "join": "wled", "look": look(None)},
        "made up": {"name": "Broken"},
        bare(THIRD): None,
    }
    notes = home.upgrade(wled_looks={"devices": records})
    assert notes == [("address_not_readable", "made up", "Broken", None)]
    assert home.rows("SELECT mac_address, wled_sync_controls, sets_state_again FROM light_wled ORDER BY id") == [
        (FIRST, 0, 0),
        (SECOND, 1, 1),
    ]
    assert home.rows("SELECT light_wled_id, light_keeps_configuration, created_ms FROM light_wled_original_sync") == [
        (1, 1, AT * 1000)
    ]
    assert json.loads(home.rows("SELECT sync_configuration FROM light_wled_original_sync")[0][0]) == SYNC
    states = home.rows(
        "SELECT light_wled_id, saved_ms, saved_state, led_setup FROM light_wled_saved_state ORDER BY 1, 2"
    )
    assert [(light, at, json.loads(state)) for light, at, state, _ in states] == [
        (1, AT * 1000, {"state": {"bri": 3}, "warnings": ["w"]}),
        (1, AT * 1000 + 5000, {"state": {"bri": 9}, "warnings": ["w"]}),
        (2, NOW, {"state": {"bri": 9}, "warnings": ["w"]}),
    ]
    assert json.loads(states[0][3]) == {"setup": {"leds": 30}, "version": "16.0.1", "chip": "esp32"}


# -- the groups of WLED lights --------------------------------------------------------------------------------------------


def wled_group(**more: Any) -> dict[str, Any]:
    return {"id": "t1", "name": "Strips", "mode": "mirror", "group": 3, "leader": "one", "followers": ["two"]} | more


def members(home: Home) -> list[tuple]:
    return home.rows(
        "SELECT light_group_id, coalesce(home_assistant_entity_id, mac_address), member_role, leads_wled_sync"
        " FROM light_group_member m LEFT JOIN entity e ON e.id = entity_id LEFT JOIN light_wled w ON w.id = light_wled_id ORDER BY m.id"
    )


def test_a_group_of_wled_lights_becomes_a_light_group(home) -> None:
    home.facts = {"wled_addresses": {"one": bare(FIRST)}}
    records = {bare(SECOND): {"device_id": "two", "join": "wled"}, bare(THIRD): {"device_id": "three"}}
    own = wled_group(id="t2", name="", mode="padspan", leader="three", followers=[])
    teams = [wled_group(prior={"one": SYNC, "two": SYNC}), own]
    assert home.upgrade({"wled_teams": teams}, wled_looks={"devices": records}) == []
    assert groups(home, "name, wled_sync_group, follows_day, off_action, light_day_curve_id") == [
        ("Strips", 3, 0, "lights_off", 1),
        ("WLED", None, 0, "lights_off", 1),
    ]
    assert members(home) == [
        (1, FIRST, "keeps_color", 1),
        (1, SECOND, "keeps_color", 0),
        (2, THIRD, "keeps_color", 0),
    ]
    assert home.rows(
        "SELECT mac_address, sync_configuration, o.created_ms FROM light_wled_original_sync o JOIN light_wled w ON w.id = light_wled_id ORDER BY w.id"
    ) == [(SECOND, json.dumps(SYNC), NOW), (FIRST, json.dumps(SYNC), NOW)]


def test_the_sync_from_before_padspan_counts_before_the_one_from_before_a_group(home) -> None:
    record = {"device_id": "one", "join": "padspan", "prior_sync": {"cfg": SYNC, "at": AT}}
    team = wled_group(mode="padspan", followers=[], prior={"one": {"send": {"grp": 7}}})
    home.upgrade({"wled_teams": [team]}, wled_looks={"devices": {bare(FIRST): record}})
    assert home.rows("SELECT sync_configuration FROM light_wled_original_sync") == [(json.dumps(SYNC),)]


def test_what_a_group_of_wled_lights_cannot_keep_goes_to_the_list(home) -> None:
    home.facts = {"wled_addresses": {"one": FIRST, "three": THIRD, "five": SECOND}}
    teams = [
        wled_group(incomplete=["two"]),
        wled_group(id="t2", leader="three", followers=["one"]),
        wled_group(id="t3", leader="four", followers=[]),
        wled_group(id="t4", group=9, leader="five", followers=[]),
    ]
    assert home.upgrade({"wled_teams": teams}) == [
        ("wled_light_not_found", "t1", "Strips", "two"),
        ("group_not_complete", "t1", "Strips", None),
        ("sync_group_not_free", "t2", "Strips", "3"),
        ("light_in_two_groups", "t2", "Strips", "one"),
        ("wled_light_not_found", "t3", "Strips", "four"),
        ("sync_group_not_free", "t4", "Strips", "9"),
    ]
    assert members(home) == [(1, FIRST, "keeps_color", 1), (2, THIRD, "keeps_color", 0), (3, SECOND, "keeps_color", 0)]
    assert groups(home, "wled_sync_group") == [(3,), (None,), (None,)]


# -- the groups of smart bulbs --------------------------------------------------------------------------------------------


def group(**more: Any) -> dict[str, Any]:
    """A group as the old version stored it, with each default."""
    wake = {"on": False, "time": "06:30", "days": [0, 1, 2, 3, 4], "minutes": 30, "brightness": 100, "kelvin": 4000}
    wake |= {"weekend_time": "", "skip": "", "back_after": 60, "day_times": [""] * 7}
    bedtime = {"on": False, "time": "22:30", "days": [0, 1, 2, 3, 4, 5, 6], "minutes": 30, "end": "off"}
    stored = {"id": "abcd", "name": "Lamps", "power": "", "bulbs": ["light.a"], "off": "bulbs", "adaptive": True}
    stored |= {"night": {"on": False, "from": "23:00", "to": "06:00"}, "resume": 0, "colour_only": [], "curve": {}}
    return stored | {"colour_brightness": False, "keep_colour": False, "wake": wake, "bedtime": bedtime} | more


def groups(home: Home, columns: str) -> list[tuple]:
    return home.rows(f"SELECT {columns} FROM light_group ORDER BY id")


def test_a_group_with_each_default_has_no_wake_up_and_no_bedtime(home) -> None:
    assert home.upgrade({"power_teams": [group()]}) == []
    columns = (
        "name, wall_control_id, off_action, color_only_follows_brightness, wled_sync_group, follows_day,"
        " hand_change_ends_after_s, hand_color_stays_for_day, night_light_start_minute_of_day, night_light_end_minute_of_day"
    )
    assert groups(home, columns) == [("Lamps", None, "lights_off", 0, None, 1, None, 0, None, None)]
    assert home.rows("SELECT * FROM light_group_wake_up") == home.rows("SELECT * FROM light_group_bedtime") == []


def test_a_group_keeps_each_choice_of_a_person(home) -> None:
    more = {"colour_brightness": True, "keep_colour": True, "adaptive": False, "resume": 45, "off": "power"}
    night = {"on": True, "from": "23:00", "to": "06:15"}
    teams = [group(power="switch.wall", night=night, **more), group(id="efgh", power="light.wall", bulbs=["light.b"])]
    home.upgrade({"power_teams": teams})
    columns = (
        "wall_control_domain, off_action, color_only_follows_brightness, follows_day, hand_change_ends_after_s,"
        " hand_color_stays_for_day, night_light_start_minute_of_day, night_light_end_minute_of_day"
    )
    assert groups(home, columns) == [
        ("switch", "wall_control_off", 1, 0, 2700, 1, 1380, 375),
        ("light", "lights_off", 0, 1, None, 0, None, None),
    ]


@pytest.mark.parametrize(
    ("more", "column", "value"),
    [
        ({"off": "power"}, "off_action", "lights_off"),
        ({"resume": 9999}, "hand_change_ends_after_s", 86400),
        ({"resume": 0.2}, "hand_change_ends_after_s", 60),
        ({"name": " "}, "name", "Lights"),
    ],
)
def test_a_choice_that_no_row_can_hold_becomes_the_nearest_one(home, more, column, value) -> None:
    home.upgrade({"power_teams": [group(**more)]})
    assert groups(home, column) == [(value,)]


def test_a_group_has_its_lights_and_the_ones_that_share_only_its_color(home) -> None:
    only = [{"light": "light.c", "power": "switch.plug"}, {"light": "light.d", "power": ""}]
    home.upgrade({"power_teams": [group(bulbs=["light.a", "light.b"], colour_only=only)]})
    assert [(name, role) for _, name, role, _ in members(home)] == [
        ("light.a", "full"),
        ("light.b", "full"),
        ("light.c", "color_only"),
        ("light.d", "color_only"),
    ]
    assert home.rows(
        "SELECT home_assistant_entity_id FROM light_group_member m JOIN entity e ON e.id = m.wall_control_id"
    ) == [("switch.plug",)]


@pytest.mark.parametrize(
    ("more", "note", "value"),
    [
        ({"bulbs": ["light.a", "lock.b"]}, "group_with_another_entity", "lock.b"),
        ({"power": "fan.b"}, "group_with_another_entity", "fan.b"),
        ({"power": "light.made up"}, "group_with_another_entity", "light.made up"),
        ({"colour_only": [{"light": "light.b", "power": "cover.c"}]}, "group_with_another_entity", "cover.c"),
        ({"bulbs": []}, "group_with_no_light", None),
    ],
)
def test_a_group_that_no_row_can_hold_goes_to_the_list(home, more, note, value) -> None:
    assert home.upgrade({"power_teams": [group(**more)]}) == [(note, "abcd", "Lamps", value)]
    assert groups(home, "id") == [] and home.rows("SELECT * FROM entity") == []


def test_a_switch_as_a_light_of_a_group_goes_to_the_list(home) -> None:
    notes = home.upgrade({"power_teams": [group(bulbs=["light.a", "switch.b"])]})
    assert notes == [("group_with_another_entity", "abcd", "Lamps", "switch.b")]


def test_a_light_is_in_one_group(home) -> None:
    notes = home.upgrade({"power_teams": [group(), group(id="efgh", bulbs=["light.a", "light.b"])]})
    assert notes == [("light_in_two_groups", "light.a", "Lamps", None)]
    assert [(number, name) for number, name, *_ in members(home)] == [(1, "light.a"), (2, "light.b")]


# -- the curves -----------------------------------------------------------------------------------------------------------


def curves(home: Home) -> list[tuple]:
    return home.rows(
        "SELECT name, day_brightness_fraction, night_brightness_fraction, midday_color_temperature_kelvin,"
        " sunrise_sunset_color_temperature_kelvin, dim_warm_brightness_fraction, dim_warm_color_temperature_kelvin"
        " FROM light_day_curve ORDER BY id"
    )


STANDARD = (None, 1, 0.25, 5000, 2200, 0.05, 2000)


def test_groups_with_equal_numbers_share_a_curve(home) -> None:
    own = {"min_brightness": 10, "max_brightness": 80, "max_kelvin": 4000, "min_kelvin": 2500, "sleep_kelvin": 1800}
    own |= {"sleep_brightness": 2}
    teams = [
        group(id=f"abc{number}", name=f"Group {number}", bulbs=[f"light.a{number}"], curve=curve)
        for number, curve in enumerate([own, {"min_brightness": 25, "sunset_offset": 0}, own | {"sunrise_time": ""}])
    ]
    home.upgrade({"power_teams": teams})
    assert curves(home) == [STANDARD, ("Group 0", 0.8, 0.1, 4000, 2500, 0.02, 1800)]
    assert groups(home, "light_day_curve_id") == [(2,), (1,), (2,)]


def test_the_numbers_of_a_curve_are_in_their_range_and_their_order(home) -> None:
    wrong = {"min_brightness": 90, "max_brightness": 50, "max_kelvin": 100, "min_kelvin": 99999, "sleep_kelvin": 3000}
    home.upgrade({"power_teams": [group(curve=wrong | {"sleep_brightness": 0})]})
    assert curves(home)[1:] == [("Lamps", 0.5, 0.5, 1500, 1500, 0.01, 1500)]


@pytest.mark.parametrize(
    ("stored", "rows"),
    [
        ({"sunrise_time": "06:30", "sunrise_offset": 5}, [("sunrise", 390, 0, None, None)]),
        ({"sunset_offset": -20}, [("sunset", None, -1200, None, None)]),
        ({"sunset_offset": 999}, [("sunset", None, 10800, None, None)]),
        ({"min_sunrise_time": "06:00", "max_sunrise_time": "08:00"}, [("sunrise", None, 0, 360, 480)]),
        ({"min_sunset_time": "19:00"}, [("sunset", None, 0, 1140, None)]),
        ({"max_sunset_time": "19:00"}, [("sunset", None, 0, None, 1140)]),
        ({"min_sunset_time": "20:00", "max_sunset_time": "19:00"}, [("sunset", 1140, 0, None, None)]),
        ({"sunrise_time": "made up"}, []),
        ({"sunrise_time": "25:00"}, []),
    ],
)
def test_a_curve_keeps_when_its_day_starts_and_ends(home, stored, rows) -> None:
    home.upgrade({"power_teams": [group(curve=stored)]})
    assert (
        home.rows(
            "SELECT sun_event, fixed_minute_of_day, offset_s, earliest_minute_of_day, latest_minute_of_day FROM light_day_curve_sun_event"
        )
        == rows
    )
    assert len(curves(home)) == 1 + len(rows)


@pytest.mark.parametrize("settings", [{"power_teams": []}, {}])
def test_a_home_with_no_group_has_no_curve(home, settings) -> None:
    home.upgrade(settings)
    assert curves(home) == []


# -- the wake-up and the bedtime ------------------------------------------------------------------------------------------


def wake_ups(home: Home) -> list[tuple]:
    return home.rows(
        "SELECT enabled, fade_s, brightness_fraction, color_temperature_kelvin, light_stays_s, skipped_day_start_ms FROM light_group_wake_up"
    )


def test_a_wake_up_has_a_time_for_each_of_its_days(home) -> None:
    home.facts = {"time_zone": "America/Chicago"}
    times = ["", "07:00", "", "", "", "09:15", ""]
    wake = {"on": True, "time": "06:00", "days": [6, 0, 1, 5], "minutes": 45, "brightness": 60, "kelvin": 3000}
    home.upgrade({"power_teams": [group(wake=wake | {"back_after": 0, "day_times": times, "skip": "2026-12-31"})]})
    assert wake_ups(home) == [(1, 2700, 0.6, 3000, None, 1_798_696_800_000)]
    assert home.rows("SELECT weekday, minute_of_day FROM light_group_wake_up_weekday ORDER BY 1") == [
        (0, 360),
        (1, 420),
        (5, 555),
        (6, 360),
    ]


@pytest.mark.parametrize(
    "more",
    [
        {"on": True},
        {"time": "06:31"},
        {"days": [0]},
        {"minutes": 31},
        {"brightness": 99},
        {"kelvin": 3999},
        {"back_after": 61},
    ],
)
def test_a_wake_up_that_is_off_stays_when_a_person_changed_it(home, more) -> None:
    home.upgrade({"power_teams": [group(wake=more)]})
    assert [row[0] for row in wake_ups(home)] == [int("on" in more)]


def test_an_old_time_for_the_weekend_counts_for_both_of_its_days(home) -> None:
    home.upgrade({"power_teams": [group(wake={"days": [4, 5, 6], "weekend_time": "10:00"})]})
    assert home.rows("SELECT weekday, minute_of_day FROM light_group_wake_up_weekday ORDER BY 1") == [
        (4, 390),
        (5, 600),
        (6, 600),
    ]


def test_the_numbers_of_a_wake_up_are_in_their_range(home) -> None:
    home.upgrade({"power_teams": [group(wake={"minutes": 0, "brightness": 300, "kelvin": 1, "back_after": 9999})]})
    assert wake_ups(home) == [(0, 60, 1, 1500, 43200, None)]


def test_a_bedtime_keeps_its_days_and_what_it_does(home) -> None:
    home.upgrade(
        {"power_teams": [group(bedtime={"on": True, "time": "23:00", "days": [2], "minutes": 999, "end": "sleep"})]}
    )
    assert home.rows("SELECT enabled, fade_s, turns_off FROM light_group_bedtime") == [(1, 7200, 0)]
    assert home.rows("SELECT weekday, minute_of_day FROM light_group_bedtime_weekday") == [(2, 1380)]


@pytest.mark.parametrize("more", [{"on": True}, {"time": "22:31"}, {"days": []}, {"minutes": 31}, {"end": "sleep"}])
def test_a_bedtime_that_is_off_stays_when_a_person_changed_it(home, more) -> None:
    home.upgrade({"power_teams": [group(bedtime=more)]})
    assert home.rows("SELECT enabled FROM light_group_bedtime") == [(int("on" in more),)]


def test_a_time_that_nothing_can_read_becomes_the_usual_one(home) -> None:
    wake = {"on": True, "time": "6 am", "days": [0]}
    notes = home.upgrade({"power_teams": [group(wake=wake, bedtime={"on": True, "time": 22, "days": [0]})]})
    assert notes == [("time_not_readable", None, "Lamps", "6 am"), ("time_not_readable", None, "Lamps", "22")]
    assert home.rows("SELECT minute_of_day FROM light_group_wake_up_weekday") == [(390,)]
    assert home.rows("SELECT minute_of_day FROM light_group_bedtime_weekday") == [(1350,)]
