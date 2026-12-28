# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's settings store on the engine's database, and the split of the legacy defaults by owner.

The legacy tests of the store moved with it (test_settings_store.py), and they give the class a stand-in for its
store. These cases use the real database: the two settings tables, a second store that loads what the first saved,
a new install, and the keys that the engine never holds. The last cases compare the two parts of the defaults with
the legacy dict of the starting commit, so the split lost no key and changed no value.
"""
from __future__ import annotations

import ast
import io
import json
from pathlib import Path

import pytest

from padspan_engine import codec, process, settings_store as ss
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.contract.frames import Frame, Kind
from padspan_engine.storage import db, stored
from padspan_engine.storage.tables_generated import BRIDGE_SETTINGS, CHOICE_SETTINGS
from tests.legacy_worktree import WORKTREE, needs_legacy_worktree

REPO = Path(__file__).resolve().parents[2]
LEGACY_FILE = REPO / "custom_components" / "padspan_ha" / "settings_store.py"
TABLE = REPO / "tools" / "conversion" / "tables" / "settings.json"


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    (tmp_path / "config" / ".storage").mkdir(parents=True)
    yield Engine(database=connection, data_dir=tmp_path / "data", config_dir=tmp_path / "config")
    stored.Store.waiting.clear()
    connection.close()


def _rows(engine: Engine, table: str) -> dict:
    return {key: json.loads(value) for key, value in engine.database.execute(f"SELECT key, value FROM {table}")}


def _defaults(path: Path, name: str) -> dict[str, str]:
    """Each key of a dict of defaults in a source file, with its value as source text."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == name:
            return {key.value: ast.unparse(value) for key, value in zip(node.value.keys, node.value.values)}
    raise AssertionError(f"{path.name} holds no {name}")


async def test_a_save_goes_into_the_two_tables_by_kind_and_a_second_store_loads_it(engine) -> None:
    store = ss.SettingsStore(engine)
    engine.config_dir = None            # an install from before: no rule of a new install runs
    await store.async_load()
    await store.async_set(kalman_q=4.5, followed_addrs=["AA:BB"], room_speed_v1_applied=True)
    choices, state = _rows(engine, "settings_choices"), _rows(engine, "settings_state")
    assert choices["kalman_q"] == 4.5 and choices["followed_addrs"] == ["AA:BB"] and "kalman_q" not in state
    assert state["room_speed_v1_applied"] is True and "room_speed_v1_applied" not in choices
    assert set(choices) <= CHOICE_SETTINGS and not set(state) & CHOICE_SETTINGS
    again = ss.SettingsStore(engine)
    assert (await again.async_load())["kalman_q"] == 4.5
    assert again.data == store.data and again.get("followed_addrs") == ["AA:BB"]


async def test_a_bridge_key_and_a_licence_key_never_reach_the_database(engine) -> None:
    store = ss.SettingsStore(engine)
    await store.async_load()
    await store.async_set(lights_panel_enabled=True, forensics_license_key="made-up", some_licence_note="x", kalman_r=9.0)
    held = {**_rows(engine, "settings_choices"), **_rows(engine, "settings_state")}
    assert held["kalman_r"] == 9.0
    assert not {"lights_panel_enabled", "forensics_license_key", "some_licence_note"} & set(held)
    assert not set(held) & BRIDGE_SETTINGS
    again = await ss.SettingsStore(engine).async_load()
    assert "forensics_license_key" not in again and "lights_panel_enabled" not in again


async def test_a_new_install_gets_its_first_values_once_and_the_next_start_is_an_install_from_before(engine) -> None:
    first = await ss.SettingsStore(engine).async_load()
    assert first["iphone_irk_guide"] is True and first["enhanced_security"] is True
    assert first["onboarding"]["live_first"] == "pending" and first["purpose_ask"] == "due"
    # The load saved, so the tables hold the store, and the next load reads it back.
    assert _rows(engine, "settings_choices")["enhanced_security"] is True
    second = await ss.SettingsStore(engine).async_load()
    assert second["onboarding"] == first["onboarding"] and second["purpose_ask"] == "due"


async def test_an_upgraded_install_keeps_what_it_has_and_the_engines_load_runs_no_rule_of_the_bridge(engine) -> None:
    """The importer wrote the legacy file's engine keys into the tables, and the legacy file stays in .storage."""
    (engine.config_dir / ".storage" / "padspan_ha.settings").write_text("{}", encoding="utf-8")
    await stored.Store(engine.database, "padspan_ha.settings").async_save(
        {"data_mode": "live", "followed_addrs": ["aa:bb", "AA:BB", " cc:dd "], "kalman_q": 0.125, "ble_reseed_interval_s": 30})
    data = await ss.SettingsStore(engine).async_load()
    assert data["iphone_irk_guide"] is False and data["enhanced_security"] is False and data["onboarding"] == {}
    assert data["followed_addrs"] == ["AA:BB", "CC:DD"]
    # The older defaults move to the new ones once.
    assert data["kalman_q"] == ss.DEFAULT_SETTINGS["kalman_q"] and data["ble_reseed_interval_s"] == ss.DEFAULT_SETTINGS["ble_reseed_interval_s"]
    assert data["room_speed_v1_applied"] is True
    # Three rules of the legacy load are the bridge's (BridgeSettingsLoad in the legacy settings_store.py), and
    # each key that they write is a key of the bridge.
    assert not {"first_seen_ts", "vacation_mode_tracked_since", "lights_panel_enabled", "atlas_default_v1_applied"} & set(data)
    # The Live Aboard default is the engine's rule. The load does not run it: the rule waits for the bridge's answer
    # on the licence key (tests/engine/test_live_aboard_default.py).
    assert data["atlas_3d_enabled"] is False and "atlas_3d_default_v1_applied" not in data


def test_the_engines_defaults_are_the_engines_keys_and_the_legacy_file_keeps_the_bridges() -> None:
    owners = {row["key"]: row["owner"] for row in json.loads(TABLE.read_text(encoding="utf-8"))["settings"]}
    bridge = _defaults(LEGACY_FILE, "BRIDGE_DEFAULT_SETTINGS")
    assert len(ss.DEFAULT_SETTINGS) == 169 and len(bridge) == 107 and not set(bridge) & set(ss.DEFAULT_SETTINGS)
    assert {owners[key] for key in ss.DEFAULT_SETTINGS} == {"engine"} and {owners[key] for key in bridge} == {"bridge"}
    assert not set(ss.DEFAULT_SETTINGS) & BRIDGE_SETTINGS


@needs_legacy_worktree
def test_the_split_lost_no_default_and_changed_no_value() -> None:
    legacy = _defaults(WORKTREE / "custom_components" / "padspan_ha" / "settings_store.py", "DEFAULT_SETTINGS")
    now = {**_defaults(Path(ss.__file__), "DEFAULT_SETTINGS"), **_defaults(LEGACY_FILE, "BRIDGE_DEFAULT_SETTINGS")}
    assert len(legacy) == 276 and set(now) == set(legacy)
    assert {key: text for key, text in now.items() if legacy[key] != text} == {}


def test_the_process_gives_the_engine_home_assistants_config_folder_at_init(tmp_path) -> None:
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    try:
        engine_process = process.EngineProcess(lambda: b"", io.BytesIO(), database=connection, data_dir=tmp_path / "data")
        assert engine_process.engine.config_dir is None
        init = messages.Init(config_dir=str(tmp_path / "config"), data_dir=str(tmp_path / "data"), contract_version=1)
        assert engine_process._handle(Frame(Kind.INIT, 0, 0, codec.dumps(messages.to_dict(init)))) is True
        assert engine_process.engine.config_dir == tmp_path / "config"
    finally:
        connection.close()
