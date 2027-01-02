# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the choices for an entity are upgraded (upgrade_entities.py), with made-up store files."""

from __future__ import annotations

from typing import Any

import pytest

from test_upgrade_devices import Home


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def entities(home: Home, column: str) -> list[tuple]:
    return home.rows(f"SELECT home_assistant_entity_id, {column} FROM entity ORDER BY id")


# -- the choices ----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("list_name", "entity_id", "column", "value"),
    [
        ("lights_hidden", "light.desk", "marker_hidden", 1),
        ("atlas_included_entities", "fan.desk", "house_listing", "included"),
        ("atlas_excluded_entities", "fan.desk", "house_listing", "excluded"),
        ("door_opener_ids", "script.gate", "is_opener", 1),
        ("leak_count_anyway", "binary_sensor.wet", "leak_sensor_listing", "included"),
        ("leak_not_sensors", "binary_sensor.wet", "leak_sensor_listing", "excluded"),
        ("energy_always_on", "sensor.fridge", "always_on_power", 1),
        ("vacation_mode_anchors", "light.porch", "vacation_evening_light", 1),
    ],
)
def test_each_list_sets_its_column(home, list_name, entity_id, column, value) -> None:
    assert home.upgrade({list_name: [entity_id]}) == []
    assert entities(home, column) == [(entity_id, value)]


def test_an_entity_in_two_lists_is_excluded(home) -> None:
    both, wet = ["light.desk"], ["binary_sensor.wet"]
    lists = {"atlas_excluded_entities": both, "atlas_included_entities": both}
    home.upgrade(lists | {"leak_not_sensors": wet, "leak_count_anyway": wet, "lights_hidden": both})
    assert home.rows("SELECT house_listing, leak_sensor_listing, marker_hidden FROM entity ORDER BY id") == [
        ("excluded", None, 1),
        (None, "excluded", 0),
    ]


@pytest.mark.parametrize(
    "list_name", ["door_opener_ids", "leak_not_sensors", "energy_always_on", "vacation_mode_anchors"]
)
def test_an_entity_of_another_domain_goes_to_the_list(home, list_name) -> None:
    notes = home.upgrade({list_name: ["lock.door"], "lights_hidden": ["made up"]})
    assert notes == [
        ("entity_id_not_readable", "made up", None, None),
        ("entity_has_another_domain", "lock.door", None, None),
    ]
    assert home.rows("SELECT * FROM entity") == []


def test_a_light_keeps_the_type_that_a_person_set(home) -> None:
    types = {"light.a": "wled", "light.b": "partition", "light.c": "plain", "light.d": "fan"}
    notes = home.upgrade({"light_type_overrides": types | {"light.e": "made up", "switch.f": "plain"}})
    assert entities(home, "light_type") == list(types.items())
    assert notes == [
        ("light_type_not_known", "light.e", None, "made up"),
        ("entity_has_another_domain", "switch.f", None, None),
    ]


def test_each_job_gets_its_entity(home) -> None:
    jobs = {
        "atlas_weather_rain_entity": "binary_sensor.rain",
        "atlas_weather_condition_entity": "weather.home",
        "atlas_weather_warning_entity": "sensor.warning",
        "tell_tts_entity": "tts.voice",
        "atlas_3d_ai_task_entity": "ai_task.one",
        "atlas_3d_ai_task_backup_entity": "ai_task.two",
    }
    assert home.upgrade(jobs) == []
    assert home.rows(
        "SELECT house_job, home_assistant_entity_id FROM entity_house_job j JOIN entity e ON e.id = j.entity_id ORDER BY e.id"
    ) == [
        ("rain_sensor", "binary_sensor.rain"),
        ("weather", "weather.home"),
        ("weather_warning", "sensor.warning"),
        ("text_to_speech", "tts.voice"),
        ("ai_task", "ai_task.one"),
        ("second_ai_task", "ai_task.two"),
    ]


def test_an_entity_that_cannot_do_its_job_goes_to_the_list(home) -> None:
    notes = home.upgrade({"tell_tts_entity": "light.desk", "atlas_weather_condition_entity": ""})
    assert notes == [("entity_has_another_domain", "light.desk", None, None)]
    assert home.rows("SELECT * FROM entity_house_job") == []


# -- the media players ----------------------------------------------------------------------------------------------------


def test_a_player_keeps_its_room_its_position_and_its_limit(home) -> None:
    hall, kitchen = ["media_player.a", "media_player.b"], ["media_player.a", "light.desk"]
    notes = home.upgrade(
        {
            "room_audio_matches": {"hall": hall, "kitchen": kitchen, "gone": ["media_player.c"]},
            "room_audio_limits": {"media_player.b": 0.5, "media_player.d": 0.01, "media_player.e": "made up"},
        }
    )
    assert home.rows(
        "SELECT home_assistant_entity_id, r.name, room_chosen, list_position, volume_limit_fraction FROM entity_media_player p"
        " JOIN entity e ON e.id = p.entity_id LEFT JOIN room r ON r.id = p.room_id ORDER BY e.id"
    ) == [
        ("media_player.a", "Hall", 1, 0, None),
        ("media_player.b", "Hall", 1, 1, 0.5),
        ("media_player.d", None, 0, None, 0.1),
    ]
    assert notes == [
        ("players_of_no_room", "gone", None, '["media_player.c"]'),
        ("entity_has_another_domain", "light.desk", None, None),
    ]


def test_a_source_keeps_its_name_its_position_and_its_mark(home) -> None:
    choices = {"names": {"TV": "Film", "Radio": ""}, "hidden": ["AUX", "TV"], "order": ["Disc", "TV", "Disc", ""]}
    notes = home.upgrade({"room_audio_sources": {"media_player.a": choices, "light.desk": choices}})
    assert home.rows(
        "SELECT source_name, name, list_position, hidden FROM entity_media_player_source ORDER BY source_name"
    ) == [("AUX", None, None, 1), ("Disc", None, 0, 0), ("TV", "Film", 1, 1)]
    assert notes == [("entity_has_another_domain", "light.desk", None, None)]


# -- the relay wizard -----------------------------------------------------------------------------------------------------


def relay(entity_id: str | None, **more: Any) -> dict[str, Any]:
    return {"id": "made_up", "kind": "momentary_lock", "name": "Gate", "entity_id": entity_id} | more


def test_a_relay_keeps_each_part_that_the_wizard_created(home) -> None:
    made = {"scripts": ["s1", "s2", "s1"], "automations": ["a1"], "helper_id": "h1", "template_entry_id": "t1"}
    assert home.upgrade({"door_composites": [relay("lock.gate", generated=made), relay("script.door")]}) == []
    assert home.rows(
        "SELECT r.id, home_assistant_entity_id, relay_type FROM relay r JOIN entity e ON e.id = r.entity_id"
    ) == [(1, "lock.gate", "momentary_lock"), (2, "script.door", "momentary_lock")]
    assert home.rows("SELECT relay_id, part_type, home_assistant_id FROM relay_part ORDER BY 2, 3") == [
        (1, "automation", "a1"),
        (1, "helper", "h1"),
        (1, "script", "s1"),
        (1, "script", "s2"),
        (1, "template_entry", "t1"),
    ]


def test_a_relay_that_no_row_can_hold_goes_to_the_list(home) -> None:
    records = [relay("lock.gate"), relay("lock.gate"), relay(None), relay("lock.other", kind="made up"), "broken"]
    notes = home.upgrade({"door_composites": records})
    assert notes == [
        ("second_relay_of_an_entity", "made_up", "Gate", "lock.gate"),
        ("relay_not_readable", "made_up", "Gate", None),
        ("relay_not_readable", "made_up", "Gate", "lock.other"),
        ("relay_not_readable", None, None, None),
    ]
    assert home.rows("SELECT count(*) FROM relay") == [(1,)]
