# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A Home Assistant area renamed renames its PadSpan room, in the engine (area_rename.py).

The first five cases came from the legacy file tests/test_area_rename.py, with its stand-ins for the stores. The
safety backup is the engine's request to the bridge, and the Follow alerts are the engine's alert rules, which the
bridge sent. The rename in the alert settings is a request to the bridge too. The other cases are new, and each
docstring says so: the request for the alert settings, the command that only the bridge sends, and a rename on the
real fabric store and the real model store.

Held with the bridge, in the legacy file: the listener of Home Assistant's event, which keeps the names by area id.
tests/engine/test_area_rename.py holds the cases of each store's own rename.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from padspan_engine import alert_rules, commands
from padspan_engine import area_rename as AR
from padspan_engine import quiet_errors as Q
from padspan_engine.const import (ALERTS_STORE_KEY, CALIBRATION_STORE_KEY, DATA_ADAPTIVE, DATA_ALERTS, DATA_CALIBRATION,
                                  DATA_FABRIC, DATA_MAPS, DATA_MODEL, DATA_SETTINGS, DOMAIN, FABRIC_STORE_KEY,
                                  MAPS_STORE_KEY, MODEL_STORE_KEY, SETTINGS_STORE_KEY)
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.fabric_store import FabricStore
from padspan_engine.model_store import ModelStore
from padspan_engine.storage import db, stored

BACKUP_ID = "bk1"


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _fabric():
    return {"floors": {"ground": {"rooms": {"Den": {"type": "poly", "revision": 3}, "Hall": {}}}},
            "beacon_positions_m": {"b1": {"room": "Den", "x_m": 1}, "b2": {"room": "Hall"}}}


def _store(data):
    return SimpleNamespace(data=data, store=SimpleNamespace(async_save=AsyncMock()))


def _rule(key, rooms):
    return {"key": key, "on_room_change": True, "on_arrive": False, "on_depart": False, "watch_rooms": list(rooms),
            "padspan_id": None, "has_target": True}


def _house(database, tmp_path):
    """The legacy file's house: a stand-in for each store, the settings with the room's tags, and the holder under the
    key `coordinator`. The alert rules are the engine's, from one input message. The bridge answers each request."""
    engine = Engine(database=database, data_dir=tmp_path / "data")
    settings = SimpleNamespace(data={"room_tag_map": {"Den": ["tag.a"]}})

    async def _set(**kw):
        settings.data = {**settings.data, **kw}
    settings.async_set = AsyncMock(side_effect=_set)
    cal = _store({"points": [{"room": "Den"}]})
    cal.rf_points_changed = MagicMock()
    dom = engine.data.setdefault(DOMAIN, {})
    dom.update({
        DATA_FABRIC: _store(_fabric()),
        DATA_MODEL: _store({"room_meta": {"Den": {}}, "scanners": {"s1": {"room": "Den"}}}),
        DATA_MAPS: _store({"maps": [{"room_bounds": {"Den": [0, 0, 1, 1]}}]}),
        DATA_CALIBRATION: cal,
        DATA_ADAPTIVE: _store({"room_fingerprints": {"Hall": {}}}),
        DATA_SETTINGS: settings,
        "coordinator": SimpleNamespace(room_tag_map={"Den": ["tag.a"]}),
    })
    alert_rules.take_input(engine, {"rules": [_rule("AA", ["Den"])]})
    engine.bridge.handler = _answers()
    return engine, dom


def _answers(backup=BACKUP_ID, alerts_ok=True):
    def _handler(kind, data):
        if kind == "auto_backup":
            return messages.Result(ok=bool(backup), result=backup)
        if kind == AR.ALERTS_REQUEST:
            return messages.Result(ok=alerts_ok, result=1 if alerts_ok else None, error="" if alerts_ok else "the store is read-only")
        raise AssertionError(f"a request that the rename does not make: {kind}")
    return _handler


def _asked(engine, kind):
    return [request.data for request in engine.bridge.asked if request.type == kind]


# ── The whole rename, from the legacy file ──────────────────────────────────

async def test_one_backup_then_one_save_per_store_and_one_log_line(database, tmp_path, caplog) -> None:
    engine, dom = _house(database, tmp_path)
    with caplog.at_level(logging.INFO, logger="padspan_engine.area_rename"):
        done = await AR.async_rename_room(engine, "Den", "Study")
    assert done == {"fabric": 2, "model": 2, "maps": 1, "calibration": 1, "alerts": 1, "settings": 1}
    backups = _asked(engine, "auto_backup")
    assert len(backups) == 1 and (backups[0]["slot"], backups[0]["slot_keep"]) == ("area_rename", 3)
    assert engine.bridge.asked[0].type == "auto_backup", "the backup comes before each save"
    for key in (DATA_FABRIC, DATA_MODEL, DATA_MAPS, DATA_CALIBRATION):
        assert dom[key].store.async_save.await_count == 1, key
    assert _asked(engine, AR.ALERTS_REQUEST) == [{"old": "Den", "new": "Study"}]
    dom[DATA_ADAPTIVE].store.async_save.assert_not_awaited()      # nothing of Den's there
    assert dom[DATA_SETTINGS].async_set.await_count == 1 and dom[DATA_SETTINGS].data["room_tag_map"] == {"Study": ["tag.a"]}
    assert dom["coordinator"].room_tag_map == {"Study": ["tag.a"]}
    dom[DATA_CALIBRATION].rf_points_changed.assert_called_once()
    lines = [r.getMessage() for r in caplog.records if "is now" in r.getMessage()]
    assert lines == ["Home Assistant area renamed: PadSpan room 'Den' is now 'Study' "
                     "(fabric 2, model 2, maps 1, calibration 1, alerts 1, settings 1; backup bk1)"]


async def test_an_area_padspan_never_used_changes_nothing(database, tmp_path) -> None:
    engine, dom = _house(database, tmp_path)
    assert await AR.async_rename_room(engine, "Garage", "Workshop") == {}
    assert engine.bridge.asked == [] and dom[DATA_FABRIC].store.async_save.await_count == 0


async def test_a_name_padspan_already_has_is_not_merged(database, tmp_path, caplog) -> None:
    engine, dom = _house(database, tmp_path)
    assert await AR.async_rename_room(engine, "Den", "Hall") is None
    assert engine.bridge.asked == [] and "already has a room called 'Hall'" in caplog.text
    assert "Den" in dom[DATA_FABRIC].data["floors"]["ground"]["rooms"]


async def test_no_backup_no_rename(database, tmp_path, caplog) -> None:
    engine, dom = _house(database, tmp_path)
    engine.bridge.handler = _answers(backup=None)
    assert await AR.async_rename_room(engine, "Den", "Study") is None
    assert dom[DATA_MODEL].store.async_save.await_count == 0 and "backup could not be made" in caplog.text
    assert _asked(engine, AR.ALERTS_REQUEST) == [] and dom[DATA_SETTINGS].async_set.await_count == 0
    assert "Den" in dom[DATA_FABRIC].data["floors"]["ground"]["rooms"]


async def test_a_store_not_loaded_yet_is_skipped(database, tmp_path) -> None:
    engine, dom = _house(database, tmp_path)
    del dom[DATA_CALIBRATION], dom[DATA_ALERTS], dom[DATA_ADAPTIVE]
    done = await AR.async_rename_room(engine, "Den", "Study")
    assert set(done) == {"fabric", "model", "maps", "settings"}
    assert _asked(engine, AR.ALERTS_REQUEST) == [], "no rules from the bridge yet, so no request for the alert settings"


# ── The backup's stores and the alert settings (new) ────────────────────────

async def test_the_backup_names_each_loaded_store_by_its_legacy_name(database, tmp_path) -> None:
    """New. The bridge's backup takes the stores by their legacy names, and the alert settings' store is one of them
    while the engine holds the rules."""
    engine, dom = _house(database, tmp_path)
    await AR.async_rename_room(engine, "Den", "Study")
    keys = _asked(engine, "auto_backup")[0]["store_keys"]
    assert keys[:5] == [FABRIC_STORE_KEY, MODEL_STORE_KEY, MAPS_STORE_KEY, CALIBRATION_STORE_KEY, ALERTS_STORE_KEY]
    assert keys[-1] == SETTINGS_STORE_KEY
    engine, dom = _house(database, tmp_path)
    del dom[DATA_ALERTS]
    await AR.async_rename_room(engine, "Den", "Study")
    assert ALERTS_STORE_KEY not in _asked(engine, "auto_backup")[0]["store_keys"]


async def test_the_engines_rules_take_the_new_name_and_an_alert_of_another_room_asks_nothing(database, tmp_path) -> None:
    """New. The engine's rules hold the new name at once, before the bridge sends them again. A rename of a room that
    no alert watches sends no request for the alert settings."""
    engine, dom = _house(database, tmp_path)
    alert_rules.take_input(engine, {"rules": [_rule("AA", ["Den", "Hall"]), _rule("BB", ["Hall"])]})
    await AR.async_rename_room(engine, "Den", "Study")
    rules = dom[DATA_ALERTS]
    assert rules.get_config("AA")["watch_rooms"] == ["Study", "Hall"] and rules.get_config("BB")["watch_rooms"] == ["Hall"]
    engine, dom = _house(database, tmp_path)
    alert_rules.take_input(engine, {"rules": [_rule("BB", ["Hall"])]})
    done = await AR.async_rename_room(engine, "Den", "Study")
    assert "alerts" not in done and _asked(engine, AR.ALERTS_REQUEST) == []


async def test_a_room_that_only_an_alert_names_is_renamed(database, tmp_path) -> None:
    """New. The legacy rule: a room that a Follow alert names counts as used, with no shape and no calibration point."""
    engine, dom = _house(database, tmp_path)
    alert_rules.take_input(engine, {"rules": [_rule("AA", ["Porch"])]})
    assert await AR.async_rename_room(engine, "Porch", "Deck") == {"alerts": 1}
    assert _asked(engine, AR.ALERTS_REQUEST) == [{"old": "Porch", "new": "Deck"}]
    assert len(_asked(engine, "auto_backup")) == 1


async def test_alert_settings_that_the_bridge_does_not_rename_stop_the_rename_there(database, tmp_path) -> None:
    """New. An answer that is not ok raises, as a store's save that fails raises: the stores before the alerts hold
    the new name, and the settings after them are not written."""
    engine, dom = _house(database, tmp_path)
    engine.bridge.handler = _answers(alerts_ok=False)
    with pytest.raises(RuntimeError, match="did not rename the room Den in the alert settings: the store is read-only"):
        await AR.async_rename_room(engine, "Den", "Study")
    assert dom[DATA_CALIBRATION].store.async_save.await_count == 1
    assert dom[DATA_SETTINGS].async_set.await_count == 0 and dom[DATA_SETTINGS].data["room_tag_map"] == {"Den": ["tag.a"]}


async def test_a_fault_after_the_saves_is_counted_and_the_rename_stands(database, tmp_path) -> None:
    """New. The retrain after a rename of calibration points can fail. The rename is saved, and the fault is counted
    at its site."""
    engine, dom = _house(database, tmp_path)
    dom[DATA_CALIBRATION].rf_points_changed.side_effect = ValueError("no forest")
    before = Q.COUNTS["area_rename:after"]
    done = await AR.async_rename_room(engine, "Den", "Study")
    assert done["calibration"] == 1 and Q.COUNTS["area_rename:after"] == before + 1


# ── The command that only the bridge sends (new) ────────────────────────────

async def test_the_command_renames_the_room_and_says_what_changed(database, tmp_path) -> None:
    """New. The bridge's listener sends the old name and the new name, and the reply holds the count by store."""
    engine, dom = _house(database, tmp_path)
    reply = await commands.run(engine, AR.RENAMED, {"old": "Den", "new": "Study"})
    assert reply.ok and reply.result == {"done": True, "changed": {"fabric": 2, "model": 2, "maps": 1, "calibration": 1,
                                                                  "alerts": 1, "settings": 1}}
    assert "Study" in dom[DATA_FABRIC].data["floors"]["ground"]["rooms"]


async def test_the_command_says_when_the_room_keeps_its_name(database, tmp_path) -> None:
    """New. `done` is false when the new name is a room already and when no backup was made. An area that PadSpan
    never used is done, with nothing changed."""
    engine, dom = _house(database, tmp_path)
    reply = await commands.run(engine, AR.RENAMED, {"old": "Den", "new": "Hall"})
    assert reply.ok and reply.result == {"done": False, "changed": {}}
    engine.bridge.handler = _answers(backup=None)
    reply = await commands.run(engine, AR.RENAMED, {"old": "Den", "new": "Study"})
    assert reply.ok and reply.result == {"done": False, "changed": {}}
    reply = await commands.run(engine, AR.RENAMED, {"old": "Garage", "new": "Workshop"})
    assert reply.ok and reply.result == {"done": True, "changed": {}}


@pytest.mark.parametrize("data", [{"new": "Study"}, {"old": "Den"}, {"old": 7, "new": "Study"}, {"old": "", "new": "Study"},
                                  {"old": "Den", "new": ""}, {"old": "Den", "new": "Den"}])
async def test_the_command_refuses_names_that_are_no_rename(database, tmp_path, data) -> None:
    """New. The engine checks the fields again: a name that is absent, no text or empty, and two equal names."""
    engine, dom = _house(database, tmp_path)
    reply = await commands.run(engine, AR.RENAMED, data)
    assert not reply.ok and reply.code == commands.INVALID
    assert engine.bridge.asked == [] and "Den" in dom[DATA_FABRIC].data["floors"]["ground"]["rooms"]


def test_the_command_is_the_bridges_and_no_legacy_command() -> None:
    """New. The name is in the table of the commands that the conversion adds, with the bridge as the sender. The
    legacy listener sends it with the bridge's own send, and no websocket handler holds the name. The listener's file
    holds no rename of a store, and the engine's file holds no listener."""
    root = Path(__file__).resolve().parents[2]
    added = {row["type"]: row for row in json.loads((root / "tools/conversion/tables/commands-added.json").read_text(encoding="utf-8"))["commands"]}
    assert added[AR.RENAMED]["sender"] == "bridge" and set(added[AR.RENAMED]["fields"]) == {"old", "new"}
    legacy = {row["type"] for row in json.loads((root / "tools/conversion/tables/commands.json").read_text(encoding="utf-8"))["commands"]}
    assert AR.RENAMED not in legacy
    listener = (root / "custom_components/padspan_ha/area_rename.py").read_text(encoding="utf-8")
    assert 'hass.async_create_task(send(hass, RENAMED, {"old": old, "new": new}))' in listener
    assert "websocket_command" not in listener and "async_save" not in listener and "_auto_backup" not in listener
    engines = (root / "custom_components/padspan_ha/engine/padspan_engine/area_rename.py").read_text(encoding="utf-8")
    assert "async_listen" not in engines and "homeassistant" not in engines
    assert AR.ALERTS_REQUEST in messages.BRIDGE_REQUESTS


# ── On the real stores (new) ────────────────────────────────────────────────

async def test_the_real_fabric_and_model_hold_the_new_name_in_the_database(database, tmp_path) -> None:
    """New. The rename saves each store through the store's own writer, so the rows of the engine's database hold the
    new name, and a new set of store objects reads it."""
    engine = Engine(database=database, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {}
    engine.bridge.handler = _answers()
    await stored.Store(database, FABRIC_STORE_KEY).async_save(
        {"floors": {"ground": {"rooms": {"Den": {"type": "poly", "revision": 3}, "Hall": {}}}}, "history": [],
         "scanner_positions_m": {}, "beacon_positions_m": {"b1": {"room": "Den", "x_m": 1.0, "y_m": 1.0, "floor_id": "ground"}},
         "rf_barriers_m": [], "light_positions_m": {}})
    await stored.Store(database, MODEL_STORE_KEY).async_save({"room_meta": {"Den": {"color": "#ffffff"}}})

    async def _boot() -> tuple[ModelStore, FabricStore]:
        mdl = ModelStore(engine)
        await mdl.async_setup()
        fab = FabricStore(engine)
        await fab.async_setup()
        mdl.attach_fabric(fab)
        engine.data[DOMAIN][DATA_MODEL], engine.data[DOMAIN][DATA_FABRIC] = mdl, fab
        return mdl, fab

    mdl, fab = await _boot()
    assert "Den" in fab.data["floors"]["ground"]["rooms"] and "Den" in mdl.data["room_meta"], "the seed is as the stores keep it"
    done = await AR.async_rename_room(engine, "Den", "Study")
    assert done["fabric"] == 2 and done["model"] >= 1
    assert _asked(engine, "auto_backup")[0]["store_keys"] == [FABRIC_STORE_KEY, MODEL_STORE_KEY]
    fabric_rows = await stored.Store(database, FABRIC_STORE_KEY).async_load()
    assert set(fabric_rows["floors"]["ground"]["rooms"]) == {"Study", "Hall"}
    assert fabric_rows["beacon_positions_m"]["b1"]["room"] == "Study"
    model_rows = await stored.Store(database, MODEL_STORE_KEY).async_load()
    assert "Study" in model_rows["room_meta"] and "Den" not in model_rows["room_meta"]
    mdl, fab = await _boot()
    assert "Study" in fab.data["floors"]["ground"]["rooms"] and "Study" in mdl.data["room_meta"]
