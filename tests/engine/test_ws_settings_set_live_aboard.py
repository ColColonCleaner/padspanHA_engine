# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's command settings_set (ws_settings.py) for the settings of Live Aboard, the AI Task, the look and the
usage report, on the real stores of the engine's start.

The cases came from the legacy files tests/test_ai_backup.py, tests/test_ai_wizard.py, tests/test_gfx_four.py,
tests/test_house3d_store.py, tests/test_live_aboard_atmosphere.py, tests/test_live_aboard_director.py,
tests/test_live_aboard_one_look.py, tests/test_live_aboard_panel.py, tests/test_live_aboard_settings.py,
tests/test_live_aboard_studio.py, tests/test_live_aboard_tracked.py, tests/test_auto_look.py,
tests/test_atlas_weather.py and tests/test_units_feet.py. A legacy case sent its message as an administrator or as a
member, and the engine checks no access rule, so a port sends the engine's keys alone with no user. The legacy house
started from a short settings record with no default, and the engine's house starts from the defaults. Where a legacy
assertion reads a key that the short record did not hold, the port takes that key out of the store first. The answer
of the legacy command held the settings that the bridge reads, and the engine answers with `written` and `before`, so
each assertion on the legacy answer stays with the legacy case.
"""
from __future__ import annotations

import pytest

from padspan_engine import ai_wizard
from padspan_engine import ws_settings as W
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.settings_store import DEFAULT_SETTINGS

from tests.engine.ws_fabric_commands import P, call, house, opened, saves  # noqa: F401

SET = P + "settings_set"


def settings(engine) -> dict:
    return engine.data[DOMAIN][DATA_SETTINGS].data


def no_tasks(monkeypatch, engine) -> list[str]:
    """The name of each task that the command hands the engine, in order. Each task is closed and never runs: the
    move of Live Aboard's heights is not the subject of these cases."""
    started: list[str] = []

    def _task(coro, *args, **kw):
        started.append(coro.__name__)
        coro.close()

    monkeypatch.setattr(engine, "async_create_task", _task)
    return started


# ── the switches of several legacy files ─────────────────────────────────────

@pytest.mark.parametrize(("key", "default"), [
    ("atlas_3d_weather", True), ("atlas_3d_showcase", False), ("atlas_3d_tags", False), ("theme_follow_sun", False),
    ("units_feet", False)])
async def test_a_switch_starts_at_its_default_and_is_saved_as_true_or_false(house, key, default) -> None:
    """Ported. tests/test_live_aboard_atmosphere.py test_the_two_settings_and_their_defaults (rain and snow, and the
    Showcase look), tests/test_live_aboard_tracked.py test_the_tags_layer_is_its_own_switch_off_by_default,
    tests/test_auto_look.py test_follow_the_sun_is_off_by_default_and_saves and tests/test_units_feet.py
    test_off_by_default_saved_and_reported_only_when_on. The schema, the report and the panel files stay with the
    legacy cases. A number shows that the command makes the bool itself."""
    assert DEFAULT_SETTINGS[key] is default and settings(house)[key] is default
    for sent, kept in ((1, True), (0, False), (True, True), (False, False)):
        out = await call(house, SET, **{key: sent})
        assert out["written"] == {key: kept} and out["written"][key] is kept and settings(house)[key] is kept


# ── tests/test_ai_backup.py ──────────────────────────────────────────────────

async def test_the_backup_is_saved_and_the_main_one_is_never_its_own_backup(house) -> None:
    """Ported. tests/test_ai_backup.py test_an_admin_saves_the_backup_and_the_main_cant_be_its_own_backup."""
    out = await call(house, SET, atlas_3d_ai_task_entity="ai_task.den_vision",
                     atlas_3d_ai_task_backup_entity="ai_task.hall_vision")
    assert "error" not in out and settings(house)["atlas_3d_ai_task_backup_entity"] == "ai_task.hall_vision"
    await call(house, SET, atlas_3d_ai_task_backup_entity="ai_task.den_vision")
    assert settings(house)["atlas_3d_ai_task_backup_entity"] == "", "the main one is no backup"
    await call(house, SET, atlas_3d_ai_task_backup_entity="ai_task.hall_vision")
    await call(house, SET, atlas_3d_ai_task_entity="ai_task.hall_vision")
    assert settings(house)["atlas_3d_ai_task_entity"] == "ai_task.hall_vision"
    assert settings(house)["atlas_3d_ai_task_backup_entity"] == ""


async def test_changing_the_main_one_leaves_an_unset_backup_unwritten(house) -> None:
    """Ported. tests/test_ai_backup.py test_changing_the_main_leaves_an_unset_backup_unwritten. The legacy house held
    no backup key, so the store loses its default first."""
    settings(house).pop("atlas_3d_ai_task_backup_entity")
    out = await call(house, SET, atlas_3d_ai_task_entity="ai_task.den_vision")
    assert settings(house)["atlas_3d_ai_task_entity"] == "ai_task.den_vision"
    assert "atlas_3d_ai_task_backup_entity" not in settings(house)
    assert out["written"] == {"atlas_3d_ai_task_entity": "ai_task.den_vision"}


# ── tests/test_ai_wizard.py ──────────────────────────────────────────────────

def test_the_wizard_setting_is_empty_by_default() -> None:
    """Ported. tests/test_ai_wizard.py test_the_setting_is_empty_by_default_and_the_wire_takes_it, the default. The
    schema stays with the bridge."""
    assert DEFAULT_SETTINGS["ai_map_wizard"] == {}


async def test_the_wizard_keeps_only_its_own_keys(house) -> None:
    """Ported. tests/test_ai_wizard.py test_only_an_administrator_writes_it_and_only_its_own_keys_stay, the save and
    the rule of clean_wizard. The refusal of a member stays with the bridge."""
    out = await call(house, SET, ai_map_wizard={
        "dismissed": True, "snooze_until": 456.25, "snoozes": 3, "finished_day": "2026-12-01",
        "started": {"at": "rooms_check", "map_id": "plan_2", "extra": "y"}, "name": "Den office", "undone": "no"})
    assert "error" not in out
    assert settings(house)["ai_map_wizard"] == {"dismissed": True, "snooze_until": 456.25, "snoozes": 3,
                                                "finished_day": "2026-12-01",
                                                "started": {"at": "rooms_check", "map_id": "plan_2"}}
    assert ai_wizard.clean_wizard({"finished_day": "1 Dec", "started": {"at": "Den"}}) == {"started": {"at": "intro"}}


# ── tests/test_gfx_four.py ───────────────────────────────────────────────────

async def test_stronger_contrast_is_off_by_default_and_saves_both_ways(house) -> None:
    """Ported. tests/test_gfx_four.py test_stronger_contrast_is_each_houses_own_to_turn_on, the default and the save.
    The legacy answer's settings and the text of the panel files stay with the legacy case."""
    assert DEFAULT_SETTINGS["atlas_3d_contrast"] is False
    for want in (True, False):
        out = await call(house, SET, atlas_3d_contrast=want)
        assert "error" not in out and settings(house)["atlas_3d_contrast"] is want
        assert out["written"]["atlas_3d_contrast"] is want


# ── tests/test_house3d_store.py ──────────────────────────────────────────────

@pytest.mark.parametrize(("key", "value"), [("atlas_3d_enabled", True), ("atlas_3d_quality", "low")])
async def test_a_switch_and_the_quality_of_live_aboard_are_saved(house, monkeypatch, key, value) -> None:
    """Ported. tests/test_house3d_store.py test_only_an_admin_lets_data_leave_the_house, the two values that a member
    may save. The access rule of each of the four values stays with the bridge."""
    no_tasks(monkeypatch, house)
    out = await call(house, SET, **{key: value})
    assert "error" not in out and settings(house).get(key) == value


async def test_the_library_and_the_photo_settings_are_saved(house) -> None:
    """Ported. tests/test_house3d_store.py test_an_admin_can_save_the_library_and_photo_settings."""
    out = await call(house, SET, atlas_3d_library=True, atlas_3d_ai_task_entity="ai_task.den_local")
    assert "error" not in out
    assert settings(house)["atlas_3d_library"] is True
    assert settings(house)["atlas_3d_ai_task_entity"] == "ai_task.den_local"


async def test_the_usage_report_turned_on_beside_the_answer_is_saved(house) -> None:
    """Ported. tests/test_house3d_store.py test_opting_into_the_usage_report_still_mints_the_id_and_starts_clean, the
    saved switch. The install id and the new windows of the report are acts of the bridge and stay with the legacy
    case."""
    settings(house)["telemetry_enabled"] = False
    out = await call(house, SET, telemetry_enabled=True, telemetry_asked=True)
    assert settings(house)["telemetry_enabled"] is True
    assert out["written"] == {"telemetry_enabled": True, "telemetry_asked": True}


# ── tests/test_live_aboard_atmosphere.py ─────────────────────────────────────

async def test_rain_and_snow_switches_on_its_own(house) -> None:
    """Ported. tests/test_live_aboard_atmosphere.py test_the_settings_round_trip, the third message. The schema
    refuses the first message (0 and 1 are no bool), so the store holds the state that the message meant. The
    legacy answer and settings_get stay with the legacy case."""
    settings(house).update(atlas_3d_weather=False, atlas_3d_showcase=True)
    out = await call(house, SET, atlas_3d_weather=True)
    assert "error" not in out
    assert settings(house)["atlas_3d_weather"] is True and settings(house)["atlas_3d_showcase"] is True, \
        "each switches on its own"


# ── tests/test_live_aboard_director.py ───────────────────────────────────────

_PICK = [{"entity": "event.den_doorbell", "camera": "camera.den_porch"},
         {"entity": "binary_sensor.hall_door", "camera": ""}]
_PEOPLE = [{"key": "person.made_up_one", "rooms": ["Den", "Hall"]}, {"key": "beacon:5a5a0001", "rooms": []}]


def test_the_director_is_off_by_default() -> None:
    """Ported. tests/test_live_aboard_director.py test_the_setting_is_off_by_default_and_in_the_schema, the default.
    The schema stays with the bridge."""
    assert DEFAULT_SETTINGS["atlas_3d_director"] == []


async def test_the_director_saves_and_nothing_wipes_it(house) -> None:
    """Ported. tests/test_live_aboard_director.py test_it_saves_through_settings_set_and_a_bad_payload_wipes_nothing,
    with each value that the schema takes. The schema refuses a text and a dict, so those two have no engine form."""
    out = await call(house, SET, atlas_3d_director=_PICK)
    assert "error" not in out and settings(house)["atlas_3d_director"] == _PICK
    await call(house, SET, atlas_3d_director=None)
    assert settings(house)["atlas_3d_director"] == _PICK, "None wiped what was saved"
    await call(house, SET, atlas_3d_director=[])
    assert settings(house)["atlas_3d_director"] == [], "an empty list is off"


def test_the_directors_people_are_off_by_default() -> None:
    """Ported. tests/test_live_aboard_director.py test_people_are_off_by_default_and_in_the_schema, the default. The
    schema stays with the bridge."""
    assert DEFAULT_SETTINGS["atlas_3d_director_people"] == []


async def test_the_directors_people_save_and_nothing_wipes_them(house) -> None:
    """Ported. tests/test_live_aboard_director.py test_people_save_through_settings_set_and_a_bad_payload_wipes_nothing,
    with each value that the schema takes. The schema refuses a text and a dict, so those two have no engine form."""
    out = await call(house, SET, atlas_3d_director_people=_PEOPLE)
    assert "error" not in out and settings(house)["atlas_3d_director_people"] == _PEOPLE
    await call(house, SET, atlas_3d_director_people=None)
    assert settings(house)["atlas_3d_director_people"] == _PEOPLE, "None wiped what was saved"
    await call(house, SET, atlas_3d_director_people=[])
    assert settings(house)["atlas_3d_director_people"] == [], "an empty list is off"


# ── tests/test_live_aboard_one_look.py and tests/test_live_aboard_studio.py ───

def test_the_look_is_the_atlas_s_by_default() -> None:
    """Ported. tests/test_live_aboard_one_look.py test_the_look_is_the_atlas_s_by_default, the defaults. The schema
    stays with the bridge."""
    assert DEFAULT_SETTINGS["atlas_3d_look"] == "atlas"
    assert DEFAULT_SETTINGS["atlas_3d_showcase"] is False, "the older switch is still known"


async def test_the_look_is_cleaned_and_anything_else_is_the_atlas_s(house) -> None:
    """Ported. tests/test_live_aboard_one_look.py test_the_look_round_trips_for_any_user, the saved values. The access
    rule, the legacy answer and settings_get stay with the legacy case."""
    out = await call(house, SET, atlas_3d_look="Own")
    assert "error" not in out and settings(house)["atlas_3d_look"] == "own"
    await call(house, SET, atlas_3d_look="nonsense")
    assert settings(house)["atlas_3d_look"] == "atlas", "anything else is the Atlas's look"


async def test_the_studio_look_is_saved_cleaned(house) -> None:
    """Ported. tests/test_live_aboard_studio.py test_studio_round_trips_for_any_user, the saved value. The access rule
    and the legacy answer stay with the legacy case."""
    out = await call(house, SET, atlas_3d_look="Studio")
    assert "error" not in out and settings(house)["atlas_3d_look"] == "studio"


# ── tests/test_live_aboard_panel.py ──────────────────────────────────────────

_PICKS = {"person.made_up_one": ["irk:5a5a5a5a01", "entity:device_tracker.made_up_phone"],
          "person.made_up_two": ["ibeacon:00000000-0000-4000-8000-0000005a5a01:7:8"]}


def test_the_return_time_and_who_carries_what_have_their_defaults() -> None:
    """Ported. tests/test_live_aboard_panel.py test_the_two_settings_have_their_defaults_and_are_in_the_schema, the
    defaults. The schema stays with the bridge."""
    assert DEFAULT_SETTINGS["atlas_3d_home_idle_s"] == 60
    assert DEFAULT_SETTINGS["atlas_3d_carries"] == {}


async def test_carries_saves_and_nothing_wipes_it(house) -> None:
    """Ported. tests/test_live_aboard_panel.py test_carries_saves_through_settings_set_and_a_bad_payload_wipes_nothing,
    with each value that the schema takes. The schema refuses a text and a list, so those two have no engine form.
    The legacy answer stays with the legacy case."""
    out = await call(house, SET, atlas_3d_carries={**_PICKS, "light.den": ["k"]}, atlas_3d_home_idle_s=300)
    assert "error" not in out
    assert settings(house)["atlas_3d_carries"] == _PICKS and settings(house)["atlas_3d_home_idle_s"] == 300
    await call(house, SET, atlas_3d_carries=None)
    assert settings(house)["atlas_3d_carries"] == _PICKS, "None wiped what was saved"
    await call(house, SET, atlas_3d_carries={})
    assert settings(house)["atlas_3d_carries"] == {}, "an empty pick is kept: today's matching for everyone"


@pytest.mark.parametrize("raw", ["inf", "-inf", "1e400", float("inf"), float("-inf"), "nan"])
async def test_a_return_time_that_is_no_number_is_refused_and_never_raises(house, monkeypatch, raw) -> None:
    """Ported. tests/test_live_aboard_panel.py test_a_return_time_that_is_no_number_is_refused_and_never_raises. The
    legacy house held no return time and had Quiet mode on, so the store holds the same."""
    assert W._atlas_3d_idle(raw) == 60
    settings(house).pop("atlas_3d_home_idle_s")
    settings(house)["quiet_mode"] = True
    written = saves(monkeypatch)
    out = await call(house, SET, atlas_3d_home_idle_s=raw, quiet_mode=False)
    assert out == {"error": "invalid", "message": "atlas_3d_home_idle_s must be a finite number"}
    assert written == []
    assert "atlas_3d_home_idle_s" not in settings(house) and settings(house)["quiet_mode"] is True


@pytest.mark.parametrize(("key", "value"), [("atlas_3d_carries", {"person.made_up_one": ["irk:5a5a5a5a01"]}),
                                            ("atlas_3d_people", True), ("atlas_3d_tags", True)])
async def test_who_shows_and_what_they_carry_are_saved(house, key, value) -> None:
    """Ported. tests/test_live_aboard_panel.py test_only_an_administrator_changes_who_shows_and_what_they_carry, the
    save of the second message. The refusal of a member stays with the bridge."""
    out = await call(house, SET, **{key: value})
    assert "error" not in out and settings(house)[key] == value


# ── tests/test_live_aboard_settings.py ───────────────────────────────────────

def test_live_aboard_is_off_and_its_quality_automatic_by_default() -> None:
    """Ported. tests/test_live_aboard_settings.py test_the_two_settings_and_their_defaults, the defaults. The schema
    stays with the bridge."""
    assert DEFAULT_SETTINGS["atlas_3d_enabled"] is False, "normally off"
    assert DEFAULT_SETTINGS["atlas_3d_quality"] == "auto"


async def test_live_aboard_and_its_quality_round_trip(house, monkeypatch) -> None:
    """Ported. tests/test_live_aboard_settings.py test_the_settings_round_trip, the engine's keys alone. North
    (fabric_bearing_deg) is the bridge's key, and the access rule, the legacy answer and settings_get stay with the
    legacy case."""
    no_tasks(monkeypatch, house)
    out = await call(house, SET, atlas_3d_enabled=True, atlas_3d_quality="LOW")
    assert "error" not in out
    assert settings(house)["atlas_3d_enabled"] is True and settings(house)["atlas_3d_quality"] == "low"
    await call(house, SET, atlas_3d_quality="ultra", atlas_3d_enabled=False)
    assert settings(house)["atlas_3d_quality"] == "auto", "anything else is Auto"
    assert settings(house)["atlas_3d_enabled"] is False


# ── tests/test_live_aboard_tracked.py ────────────────────────────────────────

async def test_the_tags_switch_goes_off_on_its_own(house) -> None:
    """Ported. tests/test_live_aboard_tracked.py test_the_tags_setting_round_trips_on_its_own, the third message. The
    schema refuses the first message (1 is no bool), so the store holds the state that the message meant. The
    legacy answer and settings_get stay with the legacy case."""
    settings(house).update(atlas_3d_tags=True, atlas_3d_people=False)
    out = await call(house, SET, atlas_3d_tags=False)
    assert "error" not in out
    assert settings(house)["atlas_3d_tags"] is False and not settings(house).get("atlas_3d_people")


# ── tests/test_atlas_weather.py ──────────────────────────────────────────────

async def test_the_weather_settings_are_saved_clean(house) -> None:
    """Ported. tests/test_atlas_weather.py test_the_wire_accepts_all_five, the saved values: the switch is a bool,
    each entity is of a domain that its setting can use or it is empty, and the strength stays between 0.5 and 1.5.
    The rain entity is a setting of the bridge, so the command refuses it. The schema stays with the bridge."""
    out = await call(house, SET, atlas_weather_rain_entity="binary_sensor.den_rain")
    assert out == {"error": "invalid", "message": "atlas_weather_rain_entity is a setting of the bridge"}
    good = {"atlas_weather_condition_entity": "weather.home", "atlas_weather_warning_entity": "sensor.hall_warning"}
    out = await call(house, SET, atlas_weather_enabled=0, atlas_weather_strength=1.25, **good)
    assert out["written"] == {"atlas_weather_enabled": False, "atlas_weather_strength": 1.25, **good}
    assert out["written"]["atlas_weather_enabled"] is False and settings(house)["atlas_weather_enabled"] is False
    out = await call(house, SET, atlas_weather_enabled=1, atlas_weather_strength=9.0,
                     atlas_weather_condition_entity="sensor.den_rain", atlas_weather_warning_entity="light.hall")
    assert out["written"] == {"atlas_weather_enabled": True, "atlas_weather_strength": 1.5, **dict.fromkeys(good, "")}
    assert all(settings(house)[key] == "" for key in good)
    for sent, kept in ((0.1, 0.5), ("strong", 1.0)):
        assert (await call(house, SET, atlas_weather_strength=sent))["written"] == {"atlas_weather_strength": kept}
