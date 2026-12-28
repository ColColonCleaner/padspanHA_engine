# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""What the engine's command settings_set (ws_settings.py) refuses, and what a refused message leaves: nothing.

The cases come from tests/test_settings_refusals.py. A legacy case sent each message through the schema of the legacy
handler first, in the stand-in house of tests/golden_settings.py. The bridge keeps that schema, and it sends the
engine the engine's keys alone, each value in the form that the schema gives. So each case here sends that form, on
the real stores of the engine's start. The keys of the bridge, the refusals of the schema and the acts of the bridge
stay in the legacy file.

`watch` notes each step outside the settings store in its order, with the words of the legacy cases: a label, a
cleared object state, a count of the usage report, the save, and the drop of the snapshot cache.
"""
from __future__ import annotations

import ast
import copy
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from padspan_engine import commands, report
from padspan_engine import ws_settings as W
from padspan_engine.const import DATA_OBJECTS, DATA_SETTINGS, DOMAIN
from padspan_engine.settings_store import RETIRED_SETTINGS, SettingsStore
from padspan_engine.storage.importer import belongs_to_the_bridge

from tests.engine.ws_fabric_commands import P, call, house, opened  # noqa: F401

SET = P + "settings_set"
REPO = Path(__file__).resolve().parents[2]
LEGACY = REPO / "custom_components" / "padspan_ha" / "ws_settings.py"
ENGINE_FILE = REPO / "custom_components" / "padspan_ha" / "engine" / "padspan_engine" / "ws_settings.py"
PHONE, TAG = "02:00:00:5A:5A:01", "02:00:00:5A:5A:02"
SAVED, DROPPED = "settings saved to disk", "snapshot cache dropped"
# Showcase off and never used, with the classic look: the start of a first Showcase.
SHOWCASE_OFF = {"lights_showcase": False, "lights_showcase_seen": False, "lights_showcase_theme": "classic"}


def settings(engine):
    return engine.data[DOMAIN][DATA_SETTINGS]


def watch(engine, monkeypatch) -> list[str]:
    """Each step outside the settings store from now on, in order. The Bluetooth feed sees the phone PHONE with the
    name "Den tag" and the tag TAG with no name, and the objects store holds no label."""
    effects: list[str] = []
    st = settings(engine)
    real_save = st.store.async_save
    real_drop = W._invalidate_snapshot_cache

    async def _save(data):
        effects.append(SAVED)
        await real_save(data)

    def _drop(eng):
        effects.append(DROPPED)
        real_drop(eng)

    async def _label(key, label):
        effects.append(f"object labelled: {key} = {label!r}")

    live = SimpleNamespace(get_snapshot=lambda **kw: {"advertisements": [
        {"address": PHONE, "name": "Den tag"}, {"address": TAG, "name": ""}]})
    monkeypatch.setattr(st.store, "async_save", _save)
    monkeypatch.setattr(W, "_invalidate_snapshot_cache", _drop)
    monkeypatch.setattr(W, "get_bluetooth_live", lambda _engine: live)
    monkeypatch.setattr(report, "bump", lambda _engine, event, *a, **kw: effects.append(f"report counter: {event}"))
    monkeypatch.setitem(engine.data[DOMAIN], "presence_coordinator", SimpleNamespace(
        clear_object_state=lambda key: effects.append(f"object state cleared: {key}")))
    monkeypatch.setitem(engine.data[DOMAIN], DATA_OBJECTS, SimpleNamespace(get=lambda key: None, async_set=_label))
    return effects


def legacy_schema() -> dict[str, str]:
    """Each key of the schema of the legacy handler ws_settings_set, with its validator as text. The bridge keeps this
    schema, so it decides the form in which each value reaches the engine."""
    tree = ast.parse(LEGACY.read_text(encoding="utf-8"))
    handler = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "ws_settings_set")
    deco = next(d for d in handler.decorator_list
                if isinstance(d, ast.Call) and ast.unparse(d.func).endswith("websocket_command"))
    fields = deco.args[0]
    return {k.args[0].value: ast.unparse(v) for k, v in zip(fields.keys, fields.values) if isinstance(k, ast.Call)}


SCHEMA = legacy_schema()
# How the schema hands the text "nan", "inf" or "-inf" of a number key to the handler: as a float, as the text
# itself, or not at all (the schema refuses it, and Home Assistant answers with an error).
_AS_FLOAT = ("vol.Coerce(float)", "vol.Any(vol.Coerce(float), None)")
_AS_TEXT = ("vol.Any(int, float, str, None)",)
_REFUSES_TEXT = ("vol.Coerce(int)", "vol.Any(int, None)", "vol.All(vol.Any(float, int, None)")


def handed(validator: str, text: str) -> Any:
    """The value that the handler gets for a number key's text, or None when the schema refuses the text."""
    if validator in _AS_FLOAT:
        return float(text)
    if validator in _AS_TEXT:
        return text
    if validator.startswith(_REFUSES_TEXT):
        return None
    raise AssertionError(f"a number validator of no known form: {validator}")


ENGINE_NUMBER_KEYS = {k: v for k, v in SCHEMA.items()
                      if not belongs_to_the_bridge(k) and ("int" in v or "float" in v)}
NUMBER_CASES = [(k, text) for k in sorted(ENGINE_NUMBER_KEYS) for text in ("nan", "inf", "-inf")
                if handed(ENGINE_NUMBER_KEYS[k], text) is not None]
# The schema's forms of a list and of a dict, and the list and dict keys of the engine.
_LIST_FORMS = ("_LIST", "list", "vol.Any(_LIST, None)")
_DICT_FORMS = ("_MAP", "vol.Any(dict, None)", "vol.Any(_MAP, None)")
ENGINE_LIST_AND_DICT_KEYS = {k: v for k, v in SCHEMA.items()
                             if v in _LIST_FORMS + _DICT_FORMS and not belongs_to_the_bridge(k)}
_ODD = [[{"k": 2}], {"k": [2]}, None, 7, [["k"]], [None], [7], {"k": {"m": 2}}, {"k": None}, {"k": 7}, {"k": "word"}]


def taken(validator: str, value: Any) -> bool:
    """Whether the schema takes the value for a list or dict key."""
    if value is None:
        return validator.endswith("None)")
    if isinstance(value, list):
        return validator in _LIST_FORMS
    if isinstance(value, dict):
        return validator in _DICT_FORMS
    return False


# ── A: a number that is not finite ───────────────────────────────────────────

def test_the_engines_number_keys_are_the_ones_this_file_expects() -> None:
    """New. The legacy schema reads more than 30 engine keys as numbers, the engine's tuple _NUMBER_KEYS among them,
    and the text "nan" reaches the handler for most of them."""
    assert len(ENGINE_NUMBER_KEYS) > 30 and set(W._NUMBER_KEYS) <= set(ENGINE_NUMBER_KEYS)
    assert {"room_change_delay_s", "kalman_q", "atlas_3d_home_idle_s", "occupancy_dwell_min"} <= {k for k, _ in NUMBER_CASES}
    assert not any(belongs_to_the_bridge(k) for k in ENGINE_NUMBER_KEYS)


@pytest.mark.parametrize(("key", "text"), NUMBER_CASES)
async def test_a_number_that_is_not_finite_is_refused_and_nothing_is_stored(house, monkeypatch, key, text) -> None:
    """Ported in part. tests/test_settings_refusals.py, test_a_number_that_is_not_finite_is_refused_and_nothing_is_stored,
    for each engine key. The schema's vol.Coerce(float) hands the text over as a float, and vol.Any(int, float, str,
    None) hands it over as text. A key whose schema refuses the text has no engine form."""
    value = handed(ENGINE_NUMBER_KEYS[key], text)
    held = copy.deepcopy(settings(house).data.get(key))
    effects = watch(house, monkeypatch)
    out = await call(house, SET, **{key: value})
    assert out.get("error") in ("invalid", "invalid_format"), (key, text, out)
    assert effects == [] and settings(house).data.get(key) == held


async def test_one_number_that_is_not_finite_refuses_the_whole_message(house, monkeypatch) -> None:
    """Ported. tests/test_settings_refusals.py, test_one_number_that_is_not_finite_refuses_the_whole_message. The
    schema's vol.Coerce(float) hands the text "nan" of kalman_q over as float("nan")."""
    settings(house).data["quiet_mode"] = False
    effects = watch(house, monkeypatch)
    out = await call(house, SET, quiet_mode=True, kalman_q=float("nan"))
    assert "error" in out and effects == [] and settings(house).data["quiet_mode"] is False


@pytest.mark.parametrize("value", ["nan", "inf", "-inf"])
async def test_a_receivers_signal_adjustment_that_is_not_finite_is_refused(house, monkeypatch, value) -> None:
    """Ported. tests/test_settings_refusals.py, test_a_receivers_signal_adjustment_that_is_not_finite_is_refused."""
    effects = watch(house, monkeypatch)
    out = await call(house, SET, scanner_offsets={"Hall": 3, "Den": value})
    assert out.get("error") == "invalid" and effects == [], out


# ── B: the wrong kind of thing in a list or dict ─────────────────────────────

@pytest.mark.parametrize("inside", [{"y": 2}, ["devices"], None, 5])
async def test_extra_tabs_that_are_not_names_are_refused_with_an_error(house, monkeypatch, inside) -> None:
    """Ported. tests/test_settings_refusals.py, test_extra_tabs_that_are_not_names_are_refused_with_an_error."""
    effects = watch(house, monkeypatch)
    out = await call(house, SET, advanced_extra_tabs=["devices", inside])
    assert out.get("error") == "invalid_format" and effects == [], out


@pytest.mark.parametrize("value", [None, "faint", "", [2], {"dB": 4}])
async def test_a_receivers_signal_adjustment_that_is_no_number_is_refused_with_an_error(house, monkeypatch, value) -> None:
    """Ported. tests/test_settings_refusals.py, test_a_receivers_signal_adjustment_that_is_no_number_is_refused_with_an_error."""
    settings(house).data["scanner_offsets"] = {"Hall": 1.0}
    effects = watch(house, monkeypatch)
    out = await call(house, SET, scanner_offsets={"Hall": 3, "Den": value})
    assert out.get("error") == "invalid" and effects == [], out
    assert settings(house).data["scanner_offsets"] == {"Hall": 1.0}


@pytest.mark.parametrize("key", sorted(ENGINE_LIST_AND_DICT_KEYS))
async def test_no_list_or_dict_key_leaves_the_caller_without_an_answer(house, monkeypatch, key) -> None:
    """Ported in part. tests/test_settings_refusals.py, test_no_list_or_dict_key_leaves_the_caller_without_an_answer,
    for each engine key, with each value that the schema takes for the key. The command answers, or it refuses in
    words and changes nothing. It never fails with an error of its own code."""
    effects = watch(house, monkeypatch)
    sent = 0
    for value in _ODD:
        if not taken(ENGINE_LIST_AND_DICT_KEYS[key], value):
            continue
        sent += 1
        effects.clear()
        held = copy.deepcopy(settings(house).data.get(key))
        out = await call(house, SET, **{key: copy.deepcopy(value)})
        assert out.get("error") != commands.FAILED, (key, value, out)
        if "error" in out:
            assert effects == [] and settings(house).data.get(key) == held, (key, value, out)
        else:
            assert "written" in out, (key, value, out)
    assert sent >= 4


# ── C: a refused message changes nothing ─────────────────────────────────────

# (what the first key sets going before the save, the first key, the settings it starts from)
_ACTS: list[tuple[list[str], dict[str, Any], dict[str, Any]]] = [
    ([f"object state cleared: {TAG}", f"object labelled: {PHONE} = 'Den tag'"],
     {"followed_addrs": [PHONE]}, {"followed_addrs": [TAG]}),
    (["report counter: plan_build_setting:on"], {"ai_plan_build_enabled": True}, {"ai_plan_build_enabled": False}),
    (["report counter: showcase_on", "report counter: showcase_forest_default"], {"lights_showcase": True}, SHOWCASE_OFF),
]
_ACT_IDS = ["a follow", "build from plans", "showcase"]
# The first keys of the engine, with the settings each starts from.
_FIRSTS: list[tuple[dict[str, Any], dict[str, Any]]] = [
    ({"followed_addrs": [PHONE]}, {"followed_addrs": [TAG]}),
    ({"telemetry_enabled": True}, {"telemetry_enabled": False}),
    ({"telemetry_enabled": False}, {"telemetry_enabled": True}),
    ({"ai_plan_build_enabled": True}, {"ai_plan_build_enabled": False}),
    ({"lights_showcase": True}, SHOWCASE_OFF),
]
_FIRST_IDS = ["a follow", "the usage report on", "the usage report off", "build from plans", "showcase"]
_REFUSED = [{"guest_retention_days": 5}, {"kalman_q": float("nan")}, {"advanced_extra_tabs": [{"y": 2}]},
            {"scanner_offsets": {"Hall": None}}]


@pytest.mark.parametrize(("does", "first", "start"), _ACTS, ids=_ACT_IDS)
async def test_alone_the_key_is_accepted_and_acts_before_the_save(house, monkeypatch, does, first, start) -> None:
    """Ported in part. tests/test_settings_refusals.py, test_alone_the_key_is_accepted_and_acts_before_the_save, for
    the three keys whose acts are the engine's. The acts of the usage report and the credit warning stay with the
    bridge. The home is in a forest country. The legacy stand-in's home was a forest home by its coordinates."""
    house.home.update(country="DE")
    settings(house).data.update(copy.deepcopy(start))
    effects = watch(house, monkeypatch)
    out = await call(house, SET, **copy.deepcopy(first))
    assert "error" not in out and "written" in out, out
    assert effects[:len(does)] == does and effects[len(does)] == SAVED, effects


@pytest.mark.parametrize(("first", "start"), _FIRSTS, ids=_FIRST_IDS)
@pytest.mark.parametrize("refused", _REFUSED, ids=[next(iter(r)) for r in _REFUSED])
async def test_with_a_refused_key_beside_it_nothing_is_done(house, monkeypatch, first, start, refused) -> None:
    """Ported in part. tests/test_settings_refusals.py, test_with_a_refused_key_beside_it_nothing_is_done, for each
    pair of engine keys. The schema's vol.Coerce(float) hands the text "nan" of kalman_q over as float("nan")."""
    house.home.update(country="DE")
    settings(house).data.update(copy.deepcopy(start))
    held = {key: copy.deepcopy(settings(house).data.get(key)) for key in first}
    effects = watch(house, monkeypatch)
    out = await call(house, SET, **copy.deepcopy(first), **copy.deepcopy(refused))
    assert "error" in out, "the second key should have been refused"
    assert effects == [], f"refused with {out}, yet it had already: {effects}"
    for key in first:
        assert settings(house).data.get(key) == held[key]


async def test_an_accepted_message_acts_in_the_order_of_its_keys_then_saves(house, monkeypatch) -> None:
    """Ported in part. tests/test_settings_refusals.py, test_an_accepted_message_acts_in_the_order_of_its_keys_then_saves.
    The three acts of the usage report that the legacy case saw first are acts of the bridge, and they stay in the
    legacy case."""
    house.home.update(country="DE")
    settings(house).data.update(followed_addrs=[TAG], ai_plan_build_enabled=False, telemetry_enabled=False, **SHOWCASE_OFF)
    effects = watch(house, monkeypatch)
    out = await call(house, SET, lights_showcase=True, ai_plan_build_enabled=True, followed_addrs=[PHONE],
                     telemetry_enabled=True)
    assert "error" not in out, out
    assert effects == [
        f"object state cleared: {TAG}", f"object labelled: {PHONE} = 'Den tag'",
        "report counter: plan_build_setting:on",
        "report counter: showcase_on", "report counter: showcase_forest_default",
        SAVED, DROPPED]


# ── D: lists and maps of names keep names only ───────────────────────────────

_MIXED = ["  map_a  ", "  ", "", 7, None, ["k"], {"m": 2}, "map_b"]


@pytest.mark.parametrize("key", ["hidden_map_ids", "lights_hidden", "beacon_tune_disabled", "distance_stationary_devices"])
async def test_a_list_of_names_keeps_the_names_only(house, key) -> None:
    """Ported. tests/test_settings_refusals.py, test_a_list_of_names_keeps_the_names_only."""
    out = await call(house, SET, **{key: copy.deepcopy(_MIXED)})
    assert out["written"] == {key: ["map_a", "map_b"]}


async def test_followed_objects_are_names_only_in_capitals(house, monkeypatch) -> None:
    """Ported. tests/test_settings_refusals.py, test_followed_objects_are_names_only_in_capitals."""
    settings(house).data["followed_addrs"] = []
    watch(house, monkeypatch)
    out = await call(house, SET, followed_addrs=[" 02:00:00:5a:5a:01 ", "  ", "", 7, None, ["k"], "device_tracker.den_phone"])
    assert out["written"] == {"followed_addrs": [PHONE, "DEVICE_TRACKER.DEN_PHONE"]}


@pytest.mark.parametrize("key", ["espresense_room_map", "beacon_group_overrides"])
async def test_a_map_of_names_keeps_the_names_only(house, key) -> None:
    """Ported. tests/test_settings_refusals.py, test_a_map_of_names_keeps_the_names_only."""
    out = await call(house, SET, **{key: {"den": "Den", "none": None, "list": [2], "number": 7, "dict": {"m": 2},
                                          "blank": "  ", "": "no name", " porch ": " Porch "}})
    assert out["written"] == {key: {"den": "Den", "porch": "Porch"}}


async def test_what_the_panel_sends_for_these_keys_is_kept_as_sent(house) -> None:
    """Ported. tests/test_settings_refusals.py, test_what_the_panel_sends_for_these_keys_is_kept_as_sent. The ids and
    keys that the panel sends for these keys, all text, are kept as sent."""
    sends = {"beacon_tune_disabled": ["0200005A5A04", "ibeacon:5a5a5a5a:3:4"],
             "beacon_group_overrides": {"0200005A5A04": "solo:0200005A5A04"},
             "distance_stationary_devices": [PHONE, "IRK:5a5a5a5a5a"],
             "hidden_map_ids": ["map_a", "map_b"],
             "lights_hidden": ["light.den", "switch.hall_fan"],
             "advanced_extra_tabs": ["devices", "bluetooth", "presence", "monitor", "qa", "sandbox"]}
    out = await call(house, SET, **copy.deepcopy(sends))
    assert out["written"] == sends


async def test_the_command_checks_every_value_for_one_before_it_reads_any_key(house, monkeypatch) -> None:
    """Ported. tests/test_settings_refusals.py, test_the_command_checks_every_value_for_one_before_it_reads_any_key. A
    number that cannot be stored, inside any value, refuses the whole message, and the good key beside it is not
    saved. The schema's vol.Coerce(float) hands wall_screen_in 11 over as 11.0."""
    held = settings(house).data.get("wall_screen_in")
    effects = watch(house, monkeypatch)
    out = await call(house, SET, wall_screen_in=11.0, lights_hidden=["light.den", float("nan")])
    assert out.get("error") == "invalid" and "lights_hidden" in out["message"], out
    assert effects == [] and settings(house).data.get("wall_screen_in") == held


# ── E: a setting with a few fixed choices takes those only ────────────────────

_CHOICES = {"data_mode": (("live", "sample"), "sample"), "positioning_algorithm": (("knn", "rf"), "rf")}


@pytest.mark.parametrize("key", sorted(_CHOICES))
async def test_each_choice_is_taken_whatever_its_capitals(house, key) -> None:
    """Ported in part. tests/test_settings_refusals.py, test_each_choice_is_taken_whatever_its_capitals, for the two
    engine keys. license_tier_override is a key of the bridge."""
    choices, start = _CHOICES[key]
    for choice in choices:
        settings(house).data[key] = start
        out = await call(house, SET, **{key: f" {choice.upper()} "})
        assert "error" not in out and settings(house).data[key] == choice, (key, choice, out)


@pytest.mark.parametrize("key", sorted(_CHOICES))
@pytest.mark.parametrize("typed", ["not a choice", "zz_absent", "y" * 300, "live house", "Knn!"])
async def test_an_unknown_choice_is_refused_in_words_and_the_old_one_stays(house, monkeypatch, key, typed) -> None:
    """Ported in part. tests/test_settings_refusals.py, test_an_unknown_choice_is_refused_in_words_and_the_old_one_stays,
    for the two engine keys. license_tier_override is a key of the bridge."""
    _choices, start = _CHOICES[key]
    settings(house).data[key] = start
    effects = watch(house, monkeypatch)
    out = await call(house, SET, **{key: typed})
    assert out.get("error") == "invalid_format" and effects == [], out
    assert '"' in out["message"] and "Python" not in out["message"]
    assert settings(house).data[key] == start


@pytest.mark.parametrize("key", sorted(_CHOICES))
async def test_no_choice_at_all_is_refused_too(house, monkeypatch, key) -> None:
    """Ported. tests/test_settings_refusals.py, test_no_choice_at_all_is_refused_too."""
    _choices, start = _CHOICES[key]
    settings(house).data[key] = start
    effects = watch(house, monkeypatch)
    out = await call(house, SET, **{key: "  "})
    assert "error" in out and effects == [] and settings(house).data[key] == start


async def test_an_unknown_style_falls_back_to_classic_as_documented(house) -> None:
    """Ported. tests/test_settings_refusals.py, test_an_unknown_style_falls_back_to_classic_as_documented."""
    for typed, stored in (("2025", "2025"), (" Classic ", "classic"), ("not a style", "classic"), ("", "classic")):
        settings(house).data["ui_skin"] = "2025"
        out = await call(house, SET, ui_skin=typed)
        assert "error" not in out and settings(house).data["ui_skin"] == stored, typed


@pytest.mark.parametrize(("key", "value"), [("auto_offset_mode", "partial"), ("signal_loss_linger_s", 45)])
async def test_settings_nothing_reads_are_refused_and_a_stored_one_is_kept(house, key, value) -> None:
    """Ported in part. tests/test_settings_refusals.py, test_settings_nothing_reads_are_refused_and_a_stored_one_is_kept.
    The engine's file reads neither key from a message, a save of another key keeps a stored value, and a second
    store on the same database loads it. The refusal by the schema stays with the bridge."""
    assert f'"{key}" in msg' not in ENGINE_FILE.read_text(encoding="utf-8")
    assert key not in RETIRED_SETTINGS
    settings(house).data[key] = value
    out = await call(house, SET, light_theme=True)
    assert "error" not in out and settings(house).data[key] == value
    second = SettingsStore(house)
    await second.async_load()
    assert second.data[key] == value and second.data["light_theme"] is True


@pytest.mark.parametrize(("key", "sent", "kept"), [
    ("occupancy_multiplier", 2.5, 2.5), ("occupancy_multiplier", 99.0, 10.0), ("occupancy_multiplier", 0.0, 0.5),
    ("occupancy_dwell_min", 5.0, 5.0), ("occupancy_dwell_min", 600.0, 60.0), ("occupancy_dwell_min", -3.0, 0.0),
])
async def test_the_occupancy_pair_is_taken_within_its_range(house, key, sent, kept) -> None:
    """Ported. tests/test_settings_refusals.py, test_the_occupancy_pair_is_taken_within_its_range. The schema's
    vol.Coerce(float) hands the whole numbers 99, 0, 5, 600 and -3 over as floats."""
    out = await call(house, SET, **{key: sent})
    assert "error" not in out and settings(house).data[key] == kept, out
