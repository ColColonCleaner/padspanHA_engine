# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the lights of each room and the scenes are upgraded (upgrade_lights.py), with made-up store files."""

from __future__ import annotations

from typing import Any

import pytest

from test_upgrade_devices import NOW, Home


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


# -- the lights of a room -------------------------------------------------------------------------------------------------


def rule(**more: Any) -> dict[str, Any]:
    """A rule as the old version stored it."""
    stored = {"lights": ["light.hall"], "off_delay_s": 120, "dark": "", "lux_entity": "", "lux_below": 50.0}
    return stored | {"quiet": "", "sensors": []} | more


def room_rules(home: Home) -> list[tuple]:
    return home.rows(
        "SELECT r.name, off_delay_s, turns_on_when, home_assistant_entity_id, illuminance_limit_lux,"
        " quiet_hours_start_minute_of_day, quiet_hours_end_minute_of_day FROM light_room_rule l"
        " JOIN room r ON r.id = l.room_id LEFT JOIN entity e ON e.id = illuminance_sensor_id ORDER BY r.name"
    )


def test_a_room_keeps_its_lights_and_when_they_turn_on(home) -> None:
    rules = {
        "Hall": rule(dark="lux", lux_entity="sensor.lux", lux_below=20, off_delay_s=300),
        "Kitchen": rule(dark="sun", lux_entity="sensor.lux", quiet="22:30-06:00"),
        "Old office": rule(off_delay_s=None),
    }
    assert home.upgrade({"lights_follow_rooms": rules}) == []
    assert room_rules(home) == [
        ("Hall", 300, "below_illuminance_limit", "sensor.lux", 20, None, None),
        ("Kitchen", 120, "after_sunset", None, None, 1350, 360),
        ("Old office", 120, "always", None, None, None, None),
    ]
    assert home.rows("SELECT name FROM room WHERE retired_ms IS NOT NULL") == [("Old office",)]


def test_a_rule_lists_each_entity_once(home) -> None:
    lights, sensors = ["light.a", "switch.b", "light.a", "lock.c"], ["binary_sensor.d"]
    notes = home.upgrade({"lights_follow_rooms": {"Hall": rule(lights=lights, sensors=sensors)}})
    assert home.rows(
        "SELECT home_assistant_entity_id, entity_domain FROM light_room_rule_entity l JOIN entity e ON e.id = entity_id ORDER BY 1"
    ) == [("binary_sensor.d", "binary_sensor"), ("light.a", "light"), ("switch.b", "switch")]
    assert notes == [("entity_id_not_readable", "lock.c", "Hall", None)]


def test_a_number_outside_its_range_becomes_the_end_of_the_range(home) -> None:
    rules = {
        "Hall": rule(off_delay_s=0, dark="lux", lux_entity="sensor.lux", lux_below=0),
        "Kitchen": rule(off_delay_s=9999),
    }
    notes = home.upgrade({"lights_follow_rooms": rules})
    assert [(row[1], row[4]) for row in room_rules(home)] == [(30, 1), (3600, None)]
    assert notes == [
        ("number_outside_range", "Hall", "Hall", "0.0"),
        ("number_outside_range", "Hall", "Hall", "0"),
        ("number_outside_range", "Kitchen", "Kitchen", "9999"),
    ]


def test_a_rule_with_no_light_sensor_turns_the_lights_on_at_each_time(home) -> None:
    home.upgrade({"lights_follow_rooms": {"Hall": rule(dark="lux", lux_entity="")}})
    assert room_rules(home) == [("Hall", 120, "always", None, None, None, None)]


# -- the scenes -----------------------------------------------------------------------------------------------------------


def scene(entities: dict[str, Any], **more: Any) -> dict[str, Any]:
    return {"name": "Evening", "created_at": 1_700_000_000.5, "entities": entities} | more


def test_a_scene_keeps_its_name_its_position_and_its_time(home) -> None:
    off = {"light.a": {"state": "off", "brightness": 3}, "fan.b": {"state": "off", "percentage": 3}}
    assert home.upgrade({"whole_house_presets": [scene(off), scene(off, name=" Late ", created_at=0)]}) == []
    assert home.rows("SELECT name, list_position, created_ms FROM scene ORDER BY id") == [
        ("Evening", 0, 1_700_000_000_500),
        ("Late", 1, NOW),
    ]
    assert home.rows("SELECT is_on, brightness_fraction, color_mode FROM scene_light") == [(0, None, None)] * 2
    assert home.rows("SELECT is_on, speed_fraction FROM scene_fan") == [(0, None)] * 2


ALL_COLORS = {
    "color_temp_kelvin": 2700,
    "hs_color": [30, 50],
    "xy_color": [0.25, 0.5],
    "rgb_color": [255, 16, 0],
    "rgbw_color": [255, 16, 0, 51],
    "rgbww_color": [255, 16, 0, 51, 255],
}


@pytest.mark.parametrize(
    ("mode", "columns", "values"),
    [
        ("color_temp", "color_temperature_kelvin", (2700,)),
        ("hs", "hue_degrees, saturation_fraction", (30, 0.5)),
        ("xy", "chromaticity_x, chromaticity_y", (0.25, 0.5)),
        ("rgb", "rgb_color", ("#ff1000",)),
        ("rgbw", "rgb_color, white_fraction", ("#ff1000", 0.2)),
        ("rgbww", "rgb_color, cold_white_fraction, warm_white_fraction", ("#ff1000", 0.2, 1)),
        ("onoff", "rgb_color", (None,)),
        ("brightness", "hue_degrees", (None,)),
        ("white", "color_temperature_kelvin", (None,)),
    ],
)
def test_a_light_keeps_its_color_in_the_form_of_its_mode(home, mode, columns, values) -> None:
    state = ALL_COLORS | {"state": "on", "brightness": 51, "color_mode": mode, "effect": "Rain"}
    assert home.upgrade({"whole_house_presets": [scene({"light.a": state})]}) == []
    assert home.rows(f"SELECT color_mode, {columns} FROM scene_light") == [(mode, *values)]
    assert home.rows("SELECT is_on, brightness_fraction, effect FROM scene_light") == [(1, 0.2, "Rain")]


@pytest.mark.parametrize(
    "state",
    [
        {"color_mode": "hs", "rgb_color": [1, 2, 3]},
        {"color_mode": "hs", "hs_color": [1]},
        {"color_mode": "hs", "hs_color": [1, "made up"]},
        {"color_mode": "color_temp"},
        {"color_mode": "made up"},
        {},
    ],
)
def test_a_light_with_no_color_for_its_mode_keeps_only_its_brightness(home, state) -> None:
    home.upgrade({"whole_house_presets": [scene({"light.a": {"state": "on", "brightness": 255} | state})]})
    assert home.rows("SELECT brightness_fraction, color_mode, effect FROM scene_light") == [(1, None, None)]


def test_a_color_outside_its_range_becomes_the_end_of_the_range(home) -> None:
    lights = {
        "light.a": {"state": "on", "color_mode": "color_temp", "color_temp_kelvin": 99999, "brightness": 999},
        "light.b": {"state": "on", "color_mode": "rgb", "rgb_color": [300, -1, 15.6]},
        "light.c": {"state": "on", "color_mode": "hs", "hs_color": [400, -3]},
    }
    home.upgrade({"whole_house_presets": [scene(lights)]})
    assert home.rows(
        "SELECT brightness_fraction, color_temperature_kelvin, rgb_color, hue_degrees, saturation_fraction FROM scene_light ORDER BY entity_id"
    ) == [(1, 12000, None, None, None), (None, None, "#ff0010", None, None), (None, None, None, 360, 0)]


def test_a_fan_keeps_its_speed_its_mode_and_its_direction(home) -> None:
    fans = {
        "fan.a": {"state": "on", "percentage": 25, "preset_mode": "auto", "oscillating": False, "direction": "reverse"},
        "fan.b": {"state": "on", "oscillating": "made up", "direction": "made up"},
    }
    home.upgrade({"whole_house_presets": [scene(fans)]})
    assert home.rows(
        "SELECT is_on, speed_fraction, preset_mode, oscillating, direction FROM scene_fan ORDER BY entity_id"
    ) == [(1, 0.25, "auto", 0, "reverse"), (1, None, None, None, None)]


def test_what_a_scene_cannot_hold_goes_to_the_list(home) -> None:
    states = {"lock.a": {"state": "on"}, "light.b": {"state": "unavailable"}, "light.c": None}
    notes = home.upgrade(
        {"whole_house_presets": [scene(states), scene({"light.d": {"state": "on"}}, name=""), "broken"]}
    )
    assert notes == [
        ("state_not_readable", "lock.a", "Evening", None),
        ("state_not_readable", "light.b", "Evening", None),
        ("state_not_readable", "light.c", "Evening", None),
        ("scene_with_nothing_in_it", "0", "Evening", None),
        ("scene_with_nothing_in_it", "1", None, None),
        ("scene_with_nothing_in_it", "2", None, None),
    ]
    assert home.rows("SELECT * FROM scene") == []
