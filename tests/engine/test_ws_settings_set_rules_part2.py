# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The legacy rules of single engine keys of settings_set (ws_settings.py), ported from the legacy test files: the
second part of tests/engine/test_ws_settings_set_rules.py.

A legacy case that read the text of the legacy ws_settings.py for a rule of an engine key's branch runs the engine's
command here. The legacy case stays too, because the legacy handler keeps its body until a later phase.
"""
from __future__ import annotations

import time

import pytest

from padspan_engine import ws_settings as W
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.settings_store import DEFAULT_SETTINGS
from padspan_engine.storage.importer import belongs_to_the_bridge

from tests.engine.ws_fabric_commands import P, call, house, opened  # noqa: F401

SET = P + "settings_set"


def settings(engine):
    return engine.data[DOMAIN][DATA_SETTINGS]


async def test_only_a_version_shaped_string_is_stored(house) -> None:
    """Ported. tests/test_whats_new_card.py, test_only_a_version_shaped_string_is_stored."""
    out = await call(house, SET, whatsnew_seen_version="1.4.27")
    assert "error" not in out and out["written"]["whatsnew_seen_version"] == "1.4.27"
    for probe in ("<b>", "1.4", "1.4.27 && echo", ""):
        out = await call(house, SET, whatsnew_seen_version=probe)
        assert out["written"].get("whatsnew_seen_version") in (None, ""), (probe, out)


async def test_the_answer_is_a_setting_the_wire_accepts(house) -> None:
    """Ported. tests/test_telemetry.py, test_the_answer_is_a_setting_the_wire_accepts. The check that the schema
    takes the key stays with the bridge."""
    for answer in (True, False):
        out = await call(house, SET, telemetry_asked=answer)
        assert "error" not in out and out["written"]["telemetry_asked"] is answer, out


async def test_the_server_keeps_the_card_s_smallest_screen(house) -> None:
    """Ported. tests/test_wall_mode.py, test_the_server_keeps_the_card_s_smallest_screen. The schema's
    vol.Coerce(float) gives each size as a float. The text of views/wall_card.js stays with the legacy case."""
    for sent, kept in ((11.0, 11), (4.0, 10), (500.0, 120)):
        out = await call(house, SET, wall_screen_in=sent)
        assert out["written"]["wall_screen_in"] == kept, sent


async def test_the_time_between_floors_stays_in_its_range_or_off_and_the_wall_switches_are_bools(house) -> None:
    """Ported. tests/test_wall_mode.py, test_the_card_and_the_server_carry_the_new_wall_settings. The schema's
    lines and the panel files stay with the legacy case."""
    assert DEFAULT_SETTINGS["wall_floor_cycle_s"] == 0 and DEFAULT_SETTINGS["wall_fully"] is False
    for sent, kept in ((30.0, 30), (4.0, 10), (5000.0, 600), (0.0, 0)):
        out = await call(house, SET, wall_floor_cycle_s=sent)
        assert out["written"] == {"wall_floor_cycle_s": kept} and settings(house).data["wall_floor_cycle_s"] == kept, sent
    for key in ("wall_pixel_shift", "wall_fully"):
        for sent, kept in ((1, True), (0, False)):
            out = await call(house, SET, **{key: sent})
            assert out["written"] == {key: kept} and settings(house).data[key] is kept, key


async def test_a_scene_turn_off_rule_is_refused(house) -> None:
    """Ported. tests/test_round3_small_fixes.py, test_a_scene_turn_off_rule_is_refused. The text of
    views/settings.js stays with the legacy case."""
    rules = [{"id": "r1", "trigger": "arrive", "device_key": "02:00:00:5A:5A:03", "device_label": "Den key",
              "action": "turn_off", "entity_id": "scene.evening"},
             {"id": "r2", "trigger": "arrive", "device_key": "02:00:00:5A:5A:03", "device_label": "Den key",
              "action": "turn_on", "entity_id": "scene.evening"}]
    await call(house, SET, padspan_automations=rules)
    assert [r["id"] for r in settings(house).data["padspan_automations"]] == ["r2"]


async def test_settings_set_never_writes_the_trial_flag(house) -> None:
    """New. The legacy case tests/test_trial_start.py, test_trial_key_defaults_to_false_and_is_not_the_gate, reads
    that no settings code writes the flag. The bridge's schema holds no such key, so no message of the bridge carries
    it. The command refuses it as a key of the bridge, and the whole message changes no setting. The reads of
    settings_store.py and licence.py stay with the legacy case."""
    assert belongs_to_the_bridge("license_is_trial")
    before = dict(settings(house).data)
    out = await call(house, SET, light_theme=True, license_is_trial=True)
    assert out == {"error": "invalid", "message": "license_is_trial is a setting of the bridge"}
    assert settings(house).data == before


@pytest.mark.parametrize("key", ["ai_plans_enabled", "ai_plan_build_enabled", "subzones_enabled"])
async def test_a_switch_is_off_by_default_and_is_saved_as_true_or_false(house, key: str) -> None:
    """Ported. tests/test_plan_ai.py, test_the_switch_is_off_by_default_in_the_schema_bool_coerced_and_an_administrators,
    tests/test_plan_build.py, test_the_setting_is_off_in_the_schema_an_administrators_and_a_bool, and
    tests/test_subzones.py, test_off_by_default_everywhere. The schema, the administrator's group and the usage report
    stay with the legacy cases. A number shows that the command makes the bool itself."""
    assert DEFAULT_SETTINGS[key] is False and settings(house).data[key] is False
    for sent, kept in ((1, True), (0, False), (True, True), (False, False)):
        out = await call(house, SET, **{key: sent})
        assert out["written"] == {key: kept} and out["written"][key] is kept and settings(house).data[key] is kept


@pytest.mark.parametrize("flag", ["addon_sale_card_done", "boxing_day_card_done", "lifetime_card_done",
                                  "launch_card_done", "c4local_offer_done", "house3d_free_card_done"])
async def test_each_shown_once_flag_is_saved_as_true_or_false(house, flag: str) -> None:
    """Ported. tests/test_addon_insights.py, test_the_sale_cards_flag_is_kept_settable_and_survives_a_restore_a_reset_and_bright,
    tests/test_boxing_day.py, test_the_flag_is_kept_settable_and_survives_a_restore,
    tests/test_launch_price_card.py, test_the_flag_is_kept_settable_and_survives_a_restore, tests/test_c4local.py,
    test_no_thanks_is_the_installs_kept_settable_and_through_a_restore, and tests/test_free_basics_dec1.py,
    test_the_free_house_cards_flag_is_kept_settable_and_survives_a_restore. The schema, the list of
    keys that anyone may write and the restore stay with the legacy cases."""
    assert DEFAULT_SETTINGS[flag] is False and settings(house).data[flag] is False
    for sent, kept in ((1, True), (0, False)):
        out = await call(house, SET, **{flag: sent})
        assert out["written"] == {flag: kept} and out["written"][flag] is kept and settings(house).data[flag] is kept


async def test_no_thanks_is_saved(house) -> None:
    """Ported. tests/test_c4local.py, test_no_thanks_is_the_installs_kept_settable_and_through_a_restore. The
    schema, the list of keys that anyone may write and the restore stay with the legacy case."""
    out = await call(house, SET, c4local_offer_done=True)
    assert "error" not in out and settings(house).data["c4local_offer_done"] is True


async def test_the_room_audio_settings_are_kept_clean(house) -> None:
    """Ported. tests/test_room_controls.py, test_the_settings_are_an_administrators_and_kept_clean. The command cleans
    the sources and the limits before the save, and it takes the speakers' switch alone or with them. The schema, the
    administrator's check, room_audio_matches and its cleaning stay with the legacy case."""
    for key, want in (("room_audio_ha_speakers", False), ("room_audio_matched", False), ("room_audio_speakers", False),
                      ("room_audio_sources", {}), ("room_audio_limits", {})):
        assert DEFAULT_SETTINGS[key] == want, key
    raw_s = {"media_player.den_amp": {"names": {"HDMI": " Den TV ", "AUX": "AUX", "y": 3}, "hidden": ["Radio", "Radio", 1],
                                      "order": ["HDMI", "Phone"]},
             "media_player.blank": {"names": {}, "hidden": []}, "switch.den": {"hidden": ["HDMI"]}, "media_player.z": "junk"}
    clean_s = {"media_player.den_amp": {"names": {"HDMI": "Den TV"}, "hidden": ["Radio"], "order": ["HDMI", "Phone"]}}
    assert W.clean_room_audio_sources(raw_s) == clean_s
    raw_l = {"media_player.p": 0.333, "media_player.q": 1, "media_player.r": 0.02, "media_player.s": True,
             "media_player.t": "0.4", "switch.u": 0.5, "media_player.v": 1.2}
    clean_l = {"media_player.p": 0.33, "media_player.q": 1.0}
    assert W.clean_room_audio_limits(raw_l) == clean_l
    for sent, kept in (({"room_audio_sources": raw_s}, {"room_audio_sources": clean_s}),
                       ({"room_audio_limits": raw_l}, {"room_audio_limits": clean_l}),
                       ({"room_audio_speakers": 1}, {"room_audio_speakers": True}),
                       ({"room_audio_sources": {}, "room_audio_limits": {}, "room_audio_speakers": 0},
                        {"room_audio_sources": {}, "room_audio_limits": {}, "room_audio_speakers": False})):
        out = await call(house, SET, **sent)
        assert out["written"] == kept and {k: settings(house).data[k] for k in kept} == kept, sent


async def test_a_new_tips_state_is_added_to_the_kept_one_and_never_replaces_it(house) -> None:
    """Ported. tests/test_tips.py, test_the_state_only_grows, through the command. The cases of tips.merge_state
    are in tests/engine/test_tips.py."""
    seen = int(time.time()) - 5000
    await call(house, SET, tips_state={"seen": {"audio": seen}, "dismissed": ["edgecut"], "last_shown": seen})
    first = {"seen": {"audio": seen}, "dismissed": ["edgecut"], "used": [], "last_shown": seen}
    assert settings(house).data["tips_state"] == first
    assert (await call(house, SET, tips_state={}))["written"] == {"tips_state": first}, "an empty state takes nothing away"
    out = await call(house, SET, tips_state={"seen": {"audio": seen + 100, "themes": seen + 200}, "used": ["themes"]})
    assert out["written"]["tips_state"] == {"seen": {"audio": seen, "themes": seen + 200}, "dismissed": ["edgecut"],
                                            "used": ["themes"], "last_shown": seen + 200}
    assert settings(house).data["tips_state"] == out["written"]["tips_state"]


async def test_a_new_house_has_seen_no_version_and_no_tip_and_has_its_tips_on(house) -> None:
    """Ported. tests/test_whats_new_card.py, test_the_seen_version_is_stored_and_settable, and tests/test_tips.py,
    test_the_settings_and_their_defaults: the value of each engine key after the engine's first start. An empty seen
    version marks an install that the panel has never seen. The schema, the list of keys that anyone may write, the
    restore and the panel's text stay with the legacy cases."""
    held = settings(house).data
    assert held["whatsnew_seen_version"] == "" and held["tips_enabled"] is True and held["tips_state"] == {}
