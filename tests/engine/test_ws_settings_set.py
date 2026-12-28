# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's command settings_set (ws_settings.py) on the real stores of the engine's start.

test_ws_settings_set_oracle.py replays the legacy record. The cases here hold what the record does not: the store on
SQLite, the refusal of a key of the bridge, the answer's `before`, the field `addon_after`, the forest default with
the input `home`, each act after the save, the usage counts, and the place of each definition in the two files.
"""
from __future__ import annotations

import ast
from pathlib import Path

from padspan_engine import commands, guest_tags, ignored_strip, inputs
from padspan_engine import ws_settings as W
from padspan_engine.const import DATA_CALIBRATION, DATA_OBJECTS, DATA_SETTINGS, DOMAIN
from padspan_engine.settings_store import SettingsStore
from padspan_engine.storage.importer import belongs_to_the_bridge
from padspan_engine.ws_common import _DATA_SNAPSHOT_CACHE

from tests.engine.ws_fabric_commands import P, call, counting, house, make_house, opened, saves, tier  # noqa: F401

SET = P + "settings_set"
REPO = Path(__file__).resolve().parents[2]
LEGACY = REPO / "custom_components" / "padspan_ha" / "ws_settings.py"
LEGACY_COMMON = REPO / "custom_components" / "padspan_ha" / "ws_common.py"
ENGINE_FILE = REPO / "custom_components" / "padspan_ha" / "engine" / "padspan_engine" / "ws_settings.py"
# Each definition of the legacy ws_settings.py that moved into the engine's file.
MOVED = {
    "ATLAS_3D_IDLE_CHOICES", "CARRIES_MAX_EACH", "CARRIES_MAX_PEOPLE", "DIRECTOR_DOMAINS", "DIRECTOR_MAX",
    "DIRECTOR_PEOPLE_MAX", "DIRECTOR_ROOMS_MAX", "_ATLAS_3D_LOOK", "_ATLAS_3D_QUALITY", "_AUTOMORPH_STYLES",
    "_CARRIES_KEY", "_CARRIES_PERSON", "_DIRECTOR_EID", "_DIRECTOR_ROOM", "_FOREST_COUNTRIES", "_MEDIA_PLAYER_RE",
    "_SHOWCASE_THEMES", "_WEATHER_ENTITY_DOMAINS", "_WEATHER_ENTITY_ID", "_WHP_COLOR_ATTRS", "_WHP_COLOR_MODES",
    "_WHP_ENTITY_ID", "_WHP_MAX_ENTITIES", "_WHP_MAX_PRESETS", "_atlas_3d_ai_task", "_atlas_3d_ai_task_backup",
    "_atlas_3d_carries", "_atlas_3d_director", "_atlas_3d_director_people", "_atlas_3d_idle", "_atlas_3d_look",
    "_atlas_3d_quality", "_clamped", "_normalize_automorph_style", "_normalize_showcase_theme", "_not_finite",
    "_sanitize_light_shapes", "_sanitize_showcase_presets", "_sanitize_whole_house_entity",
    "_sanitize_whole_house_presets", "_source_names", "_text_map", "_texts", "_unstorable_number", "_weather_entity",
    "_weather_strength", "_whp_number", "clean_room_audio_limits", "clean_room_audio_sources"}
# The names with an engine form beside the legacy form, by the design of the step.
TWO_FORMS = {"_addon_after", "_forested_home", "_NUMBER_KEYS"}


def settings(engine):
    return engine.data[DOMAIN][DATA_SETTINGS]


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _defined(tree: ast.Module) -> set[str]:
    found: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            found.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            found |= {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    return found


def _imported_from(tree: ast.Module, module: str) -> set[str]:
    return {alias.name for node in tree.body if isinstance(node, ast.ImportFrom) and node.module == module
            for alias in node.names}


async def test_the_command_is_served_and_a_second_store_loads_what_it_saved(house) -> None:
    """New. The engine serves the command, and a second settings store on the same database reads the saved values."""
    assert SET in commands.COMMANDS and SET not in commands.READS
    out = await call(house, SET, cpu_mode="Single", kalman_q=0.3, hidden_map_ids=[" map_1 ", 5])
    assert out["written"] == {"cpu_mode": "single", "kalman_q": 0.3, "hidden_map_ids": ["map_1"]}
    second = SettingsStore(house)
    await second.async_load()
    assert (second.data["cpu_mode"], second.data["kalman_q"], second.data["hidden_map_ids"]) == ("single", 0.3, ["map_1"])


async def test_a_key_of_the_bridge_or_a_licence_key_is_refused_and_nothing_runs(house, monkeypatch) -> None:
    """New. A key of the bridge and a licence key are each refused before any branch: nothing is saved, no step runs
    and the snapshot cache stays."""
    written = saves(monkeypatch)
    counts = counting(house)
    house.data[DOMAIN][_DATA_SNAPSHOT_CACHE] = {"a": "cached"}
    for key, value in (("vacation_mode_enabled", True), ("forensics_license_key", "made-up")):
        assert belongs_to_the_bridge(key)
        out = await call(house, SET, lights_showcase=True, **{key: value})
        assert out == {"error": "invalid", "message": f"{key} is a setting of the bridge"}
    assert written == [] and counts == {} and settings(house).data["lights_showcase"] is False
    assert house.data[DOMAIN][_DATA_SNAPSHOT_CACHE] == {"a": "cached"}


async def test_a_refused_message_changes_nothing(house, monkeypatch) -> None:
    """New. A Follow beside a refused guest retention saves nothing, clears no object state and counts nothing."""
    cleared: list[str] = []
    house.data[DOMAIN]["presence_coordinator"].clear_object_state = cleared.append
    settings(house).data["followed_addrs"] = ["02:00:00:5A:5A:01"]
    written = saves(monkeypatch)
    counts = counting(house)
    out = await call(house, SET, follow_remove=["02:00:00:5A:5A:01"], lights_showcase=True, guest_retention_days=5)
    assert out == {"error": "invalid_format", "message": "Keep finished stays for 0, 7, 30 or 90 days"}
    assert written == [] and cleared == [] and counts == {}
    assert settings(house).data["followed_addrs"] == ["02:00:00:5A:5A:01"]


async def test_before_holds_each_stored_value_from_before_the_save(house) -> None:
    """New. `before` holds the stored value of each saved key, also of a key that a branch writes beside its own,
    and None for a key that the store did not hold. Each value is a copy, never the store's own object."""
    st = settings(house)
    st.data["onboarding"] = {"live_first": "pending"}
    st.data["excluded_since"] = held = {"Den": {"since": 5}}
    st.data.pop("excluded_scanners", None)
    out = await call(house, SET, data_mode="live", excluded_scanners=["Hall"])
    assert out["before"]["excluded_since"] is not held
    assert out["written"]["onboarding"] == {"live_first": "chosen"} and set(out["written"]["excluded_since"]) == {"Hall"}
    assert out["before"] == {"data_mode": "sample", "onboarding": {"live_first": "pending"}, "excluded_scanners": None,
                             "excluded_since": {"Den": {"since": 5}}}
    out["before"]["onboarding"]["live_first"] = "changed"
    assert st.data["onboarding"] == {"live_first": "chosen"}


async def test_with_no_settings_store_the_answer_is_two_empty_dicts(house) -> None:
    """New. With no settings store the command saves nothing and answers two empty dicts."""
    house.data[DOMAIN].pop(DATA_SETTINGS)
    assert await call(house, SET, cpu_mode="single") == {"written": {}, "before": {}}


async def test_addon_after_decides_both_ways_and_is_never_saved(house) -> None:
    """New. With the field `addon_after`, locate_self_key and forensics_enabled follow it in both directions. Without
    it they follow the input `features`. The field is never saved."""
    tier(house, "free")
    out = await call(house, SET, locate_self_key="02:00:00:5A:5A:01", forensics_enabled=True,
                     addon_after={"insights": True, "forensics": True})
    assert out["written"] == {"locate_self_key": "02:00:00:5A:5A:01", "forensics_enabled": True}
    assert "addon_after" not in settings(house).data
    tier(house, "pro")
    out = await call(house, SET, locate_self_key="02:00:00:5A:5A:01", forensics_enabled=True,
                     addon_after={"insights": False, "forensics": False})
    assert out["written"] == {"locate_self_key": "", "forensics_enabled": False}
    out = await call(house, SET, locate_self_key="02:00:00:5A:5A:02", forensics_enabled=True)
    assert out["written"] == {"locate_self_key": "02:00:00:5A:5A:02", "forensics_enabled": True}
    tier(house, "free")
    out = await call(house, SET, locate_self_key="02:00:00:5A:5A:02", forensics_enabled=True)
    assert out["written"] == {"locate_self_key": "", "forensics_enabled": False}
    assert "addon_after" not in settings(house).data


async def test_the_forest_default_reads_the_country_or_the_coast_from_the_input_home(house) -> None:
    """New. Showcase's first look is West Coast Forest in a forest country or on the coast's latitude and longitude,
    and the classic look with neither. The input `home` takes the key `country`."""
    for home, look in (({"country": "DE"}, "west_coast_forest"), ({"latitude": 47.6, "longitude": -122.3}, "west_coast_forest"),
                       ({"country": "US", "latitude": 30.0, "longitude": -90.0}, "classic"), ({}, "classic")):
        house.home.clear()
        assert inputs.apply(house, "home", home)
        assert all(house.home[k] == v for k, v in home.items())
        settings(house).data.update(lights_showcase=False, lights_showcase_seen=False, lights_showcase_theme="classic")
        out = await call(house, SET, lights_showcase=True)
        assert settings(house).data["lights_showcase_theme"] == look, home
        assert ("lights_showcase_theme" in out["written"]) is (look != "classic")


async def test_each_act_after_the_save_runs_for_its_key_alone(house, monkeypatch) -> None:
    """New. The heights' move, the strip of the ignored devices, the guests' refresh, the forest's two calls and the
    drop of the snapshot cache each run after the save for their key, and none of the first five runs without it."""
    acts: list[str] = []
    st = settings(house)
    real_set = st.async_set

    async def _set(**kw):
        acts.append("saved")
        return await real_set(**kw)

    async def _strip(engine, keys):
        acts.append(f"strip {keys}")
        return {}

    def _task(coro, *args, **kw):
        acts.append("task " + coro.__name__)
        coro.close()

    cal = house.data[DOMAIN][DATA_CALIBRATION]
    monkeypatch.setattr(st, "async_set", _set)
    monkeypatch.setattr(ignored_strip, "async_strip_ignored", _strip)
    monkeypatch.setattr(guest_tags, "refresh", lambda engine: acts.append("guests"))
    monkeypatch.setattr(house, "async_create_task", _task)
    monkeypatch.setattr(cal, "rf_points_changed", lambda: acts.append("rf points"))
    monkeypatch.setattr(cal, "rf_train_if_used", lambda: acts.append("rf train"))
    monkeypatch.setattr(W, "_invalidate_snapshot_cache", lambda engine: acts.append("cache"))
    await call(house, SET, quiet_mode=True)
    assert acts == ["saved", "cache"]
    for msg, act in (({"atlas_3d_enabled": True}, "task async_move_heights"), ({"excluded_objects": ["Den key"]}, "strip ['Den key']"),
                     ({"guest_tags_enabled": True}, "guests"), ({"excluded_scanners": ["Hall"]}, "rf points"),
                     ({"positioning_algorithm": "rf"}, "rf train")):
        acts.clear()
        await call(house, SET, **msg)
        assert acts == ["saved", act, "cache"], msg
    acts.clear()
    await call(house, SET, atlas_3d_enabled=False, positioning_algorithm="knn")
    assert acts == ["saved", "cache"]


async def test_the_three_usage_counts_are_counted_while_the_report_is_on(house) -> None:
    """New. Build from plans switched, Showcase turned on, and the forest's first look each count once while
    telemetry_enabled is on (tests/engine/ws_fabric_commands.py, counting)."""
    house.home.update(country="DE")
    counts = counting(house)
    await call(house, SET, ai_plan_build_enabled=True, lights_showcase=True)
    assert counts == {"plan_build_setting:on": 1, "showcase_on": 1, "showcase_forest_default": 1}
    await call(house, SET, ai_plan_build_enabled=False, lights_showcase=True)
    assert counts == {"plan_build_setting:on": 1, "showcase_on": 1, "showcase_forest_default": 1, "plan_build_setting:off": 1}
    settings(house).data["telemetry_enabled"] = False
    await call(house, SET, ai_plan_build_enabled=True)
    assert counts["plan_build_setting:on"] == 1


async def test_a_follow_saved_by_another_screen_while_the_step_waits_is_kept(house, monkeypatch) -> None:
    """New. The Follow's own step waits for the label of the key that it adds. A list that another screen saves in
    that wait stays in the saved list, because the Follow is merged again after the steps."""
    st = settings(house)
    st.data["followed_addrs"] = []
    labelled: list[str] = []

    async def _label(key, label):
        labelled.append(key)
        st.data["followed_addrs"] = ["02:00:00:5A:5A:09"]

    monkeypatch.setitem(house.data[DOMAIN], DATA_OBJECTS, type("Objects", (), {
        "get": staticmethod(lambda key: None), "async_set": staticmethod(_label)})())
    out = await call(house, SET, follow_add=["02:00:00:5a:5a:01"])
    assert labelled == ["02:00:00:5A:5A:01"]
    assert out["written"]["followed_addrs"] == ["02:00:00:5A:5A:09", "02:00:00:5A:5A:01"]
    assert st.data["followed_addrs"] == ["02:00:00:5A:5A:09", "02:00:00:5A:5A:01"]


async def test_a_receivers_adjustment_that_is_not_finite_is_refused(house) -> None:
    """New. Each value of scanner_offsets is a finite number of dB. A text that reads as an infinite number is
    refused with the sentence of the branch, and nothing is saved."""
    for bad in ("inf", "nan", "loud"):
        out = await call(house, SET, scanner_offsets={"Hall": bad})
        assert out == {"error": "invalid", "message": "Each receiver's signal adjustment must be a number of dB."}, bad
    out = await call(house, SET, scanner_offsets={"Hall": "-3.5", "Den": 2})
    assert out["written"] == {"scanner_offsets": {"Hall": -3.5, "Den": 2.0}}


async def test_a_door_opener_is_a_cover_a_switch_a_button_or_a_script(house) -> None:
    """New. door_opener_ids keeps the four domains alone, each once and sorted."""
    out = await call(house, SET, door_opener_ids=["switch.den", "light.den", "cover.hall", "switch.den", "lock.hall",
                                                  "button.den", "script.open_hall", 7])
    assert out["written"] == {"door_opener_ids": ["button.den", "cover.hall", "script.open_hall", "switch.den"]}


def test_the_number_keys_are_the_legacy_tuple_without_the_bridges_keys() -> None:
    """New. The engine's _NUMBER_KEYS holds each engine key of the legacy tuple, in the legacy order."""
    legacy = next(node.value for node in _tree(LEGACY).body if isinstance(node, ast.Assign)
                  and any(isinstance(t, ast.Name) and t.id == "_NUMBER_KEYS" for t in node.targets))
    keys = ast.literal_eval(legacy)
    assert W._NUMBER_KEYS == tuple(k for k in keys if not belongs_to_the_bridge(k))
    assert len(W._NUMBER_KEYS) < len(keys)


def test_the_legacy_handler_keeps_its_own_body_and_does_not_forward() -> None:
    """New. The legacy ws_settings_set keeps each branch and its save until the bridge's phase: it calls no forward."""
    handler = next(node for node in _tree(LEGACY).body if isinstance(node, ast.AsyncFunctionDef) and node.name == "ws_settings_set")
    called = {n.func.id for n in ast.walk(handler) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    text = ast.unparse(handler)
    assert "forward" not in called
    assert "await st.async_set(**payload)" in text and "require_admin_if_enhanced" in called
    assert "payload['lights_showcase_theme'] = 'west_coast_forest'" in text


def test_each_moved_definition_is_imported_by_the_legacy_file_from_the_engines_file() -> None:
    """New. Each moved definition is in the engine's file alone, and the legacy file imports it from there. The two
    names with an engine form keep a form in each file."""
    legacy, engine = _tree(LEGACY), _tree(ENGINE_FILE)
    assert MOVED <= _defined(engine) and not MOVED & _defined(legacy)
    assert _imported_from(legacy, "engine.padspan_engine.ws_settings") == MOVED
    assert TWO_FORMS <= _defined(engine) & _defined(legacy)
    common = _tree(LEGACY_COMMON)
    assert "SETTINGS_LIST_MAX" in _imported_from(common, "engine.padspan_engine.ws_common")
    assert "SETTINGS_LIST_MAX" not in _defined(common)
