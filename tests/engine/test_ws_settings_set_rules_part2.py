# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The legacy rules of single engine keys of settings_set (ws_settings.py), ported from the legacy test files: the
second part of tests/engine/test_ws_settings_set_rules.py.

A legacy case that read the text of the legacy ws_settings.py for a rule of an engine key's branch reads the
engine's file here. The legacy case stays too, because the legacy handler keeps its body until a later phase.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from padspan_engine import ws_settings as W
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.settings_store import DEFAULT_SETTINGS
from padspan_engine.storage.importer import belongs_to_the_bridge

from tests.engine.ws_fabric_commands import P, call, house, opened  # noqa: F401

SET = P + "settings_set"
ENGINE_FILE = Path(W.__file__)


def settings(engine):
    return engine.data[DOMAIN][DATA_SETTINGS]


def engine_text() -> str:
    return ENGINE_FILE.read_text(encoding="utf-8").replace("\r\n", "\n")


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


def test_the_card_and_the_server_carry_the_new_wall_settings() -> None:
    """Ported. tests/test_wall_mode.py, test_the_card_and_the_server_carry_the_new_wall_settings. The schema's
    lines and the panel files stay with the legacy case."""
    text = engine_text()
    assert '_clamped(msg["wall_floor_cycle_s"], 10, 600, 0, zero_ok=True)' in text
    assert '"wall_pixel_shift", "wall_fully",' in text, "in the bool allowlist"
    assert DEFAULT_SETTINGS["wall_floor_cycle_s"] == 0 and DEFAULT_SETTINGS["wall_fully"] is False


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
    it. The engine's file never names license_is_trial, and the command refuses it as a key of the bridge. The reads
    of settings_store.py and licence.py stay with the legacy case."""
    assert "license_is_trial" not in engine_text()
    assert belongs_to_the_bridge("license_is_trial")
    out = await call(house, SET, license_is_trial=True)
    assert out == {"error": "invalid", "message": "license_is_trial is a setting of the bridge"}


def test_the_research_switch_is_off_by_default_and_a_bool() -> None:
    """Ported. tests/test_plan_ai.py, test_the_switch_is_off_by_default_in_the_schema_bool_coerced_and_an_administrators.
    The schema, the administrator's group and the usage report stay with the legacy case."""
    assert DEFAULT_SETTINGS["ai_plans_enabled"] is False
    assert '"ai_stairs_enabled", "ai_plans_enabled",' in engine_text()


def test_build_from_plans_is_off_by_default_and_a_bool() -> None:
    """Ported. tests/test_plan_build.py, test_the_setting_is_off_in_the_schema_an_administrators_and_a_bool. The
    schema, the administrator's group and the usage report stay with the legacy case."""
    text = engine_text()
    assert DEFAULT_SETTINGS["ai_plan_build_enabled"] is False
    bools = text[text.index('for key in ("ha_entity_tracker_enabled"'):][:2000]
    assert '"ai_plan_build_enabled"' in bools


def test_the_build_from_plans_switch_has_its_count_call_site() -> None:
    """Ported. tests/test_plan_build.py, test_the_family_is_closed_each_name_has_a_call_site_and_a_plain_name. The
    engine's file holds the call site of the count plan_build_setting. The other modules, the list of names and
    views/installbase.js stay with the legacy case."""
    assert 'f"plan_build_setting:{' in engine_text()


@pytest.mark.parametrize("flag", ["addon_sale_card_done", "boxing_day_card_done", "lifetime_card_done",
                                  "launch_card_done", "c4local_offer_done"])
def test_each_shown_once_flag_is_kept_as_a_bool(flag: str) -> None:
    """Ported. tests/test_addon_insights.py, test_the_sale_cards_flag_is_kept_settable_and_survives_a_restore_a_reset_and_bright,
    tests/test_boxing_day.py, test_the_flag_is_kept_settable_and_survives_a_restore,
    tests/test_launch_price_card.py, test_the_flag_is_kept_settable_and_survives_a_restore, and tests/test_c4local.py,
    test_no_thanks_is_the_installs_kept_settable_and_through_a_restore. The schema, the list of
    keys that anyone may write and the restore stay with the legacy cases."""
    assert DEFAULT_SETTINGS[flag] is False
    assert f'payload["{flag}"] = bool(msg.get("{flag}"))' in engine_text()


async def test_no_thanks_is_saved(house) -> None:
    """Ported. tests/test_c4local.py, test_no_thanks_is_the_installs_kept_settable_and_through_a_restore. The
    schema, the list of keys that anyone may write and the restore stay with the legacy case."""
    out = await call(house, SET, c4local_offer_done=True)
    assert "error" not in out and settings(house).data["c4local_offer_done"] is True


def test_the_room_audio_settings_are_kept_clean() -> None:
    """Ported. tests/test_room_controls.py, test_the_settings_are_an_administrators_and_kept_clean. The schema, the
    administrator's check, room_audio_matches and its cleaning stay with the legacy case."""
    for key, want in (("room_audio_ha_speakers", False), ("room_audio_matched", False), ("room_audio_speakers", False),
                      ("room_audio_sources", {}), ("room_audio_limits", {})):
        assert DEFAULT_SETTINGS[key] == want, key
    got_s = W.clean_room_audio_sources({
        "media_player.den_amp": {"names": {"HDMI": " Den TV ", "AUX": "AUX", "y": 3}, "hidden": ["Radio", "Radio", 1],
                                 "order": ["HDMI", "Phone"]},
        "media_player.blank": {"names": {}, "hidden": []}, "switch.den": {"hidden": ["HDMI"]}, "media_player.z": "junk"})
    assert got_s == {"media_player.den_amp": {"names": {"HDMI": "Den TV"}, "hidden": ["Radio"], "order": ["HDMI", "Phone"]}}
    got_l = W.clean_room_audio_limits({"media_player.p": 0.333, "media_player.q": 1, "media_player.r": 0.02,
                                       "media_player.s": True, "media_player.t": "0.4", "switch.u": 0.5})
    assert got_l == {"media_player.p": 0.33, "media_player.q": 1.0}
    text = engine_text()
    block = text[text.index('if "room_audio_matches" in msg or "room_audio_ha_speakers" in msg or "room_audio_matched" in msg'):][:1200]
    assert 'or "room_audio_sources" in msg or "room_audio_limits" in msg:' in block
    assert 'or "room_audio_speakers" in msg' in block
    assert block.index("clean_room_audio_sources(") < block.index("clean_room_audio_limits(")


def test_sub_zones_are_off_by_default_and_a_bool() -> None:
    """Ported. tests/test_subzones.py, test_off_by_default_everywhere. The schema stays with the legacy case."""
    assert DEFAULT_SETTINGS["subzones_enabled"] is False
    assert '"subzones_enabled"' in engine_text().split("for key in (", 1)[1]


def test_the_tips_state_is_merged_into_what_is_kept() -> None:
    """Ported. tests/test_tips.py, test_the_state_only_grows, the line of the command. The cases of tips.merge_state
    are in tests/engine/test_tips.py."""
    assert '_merge_tips(st.data.get("tips_state"), msg["tips_state"])' in engine_text()


def test_the_seen_version_the_free_house_card_and_the_tips_have_their_defaults() -> None:
    """Ported. tests/test_whats_new_card.py, test_the_seen_version_is_stored_and_settable, tests/test_free_basics_dec1.py,
    test_the_free_house_cards_flag_is_kept_settable_and_survives_a_restore, and tests/test_tips.py,
    test_the_settings_and_their_defaults: the default of each engine key. An empty seen version marks an install that
    the panel has never seen. The schema, the list of keys that anyone may write, the restore and the panel's text stay
    with the legacy cases."""
    assert DEFAULT_SETTINGS["whatsnew_seen_version"] == ""
    assert DEFAULT_SETTINGS["house3d_free_card_done"] is False
    assert DEFAULT_SETTINGS["tips_enabled"] is True
    assert DEFAULT_SETTINGS["tips_state"] == {}
    assert 'payload["house3d_free_card_done"] = bool(msg.get("house3d_free_card_done"))' in engine_text()
