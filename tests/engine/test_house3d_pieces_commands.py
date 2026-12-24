# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard P2, Furnish: furniture in the 3D file, through house3d_edit and house3d_clear on the engine's database.

The cases came from the legacy file tests/test_house3d_pieces.py, which called the websocket handlers with a
connection and wrote the 3D file to disk through a stand-in for Home Assistant's store. Each case here keeps its legacy
name, its docstring and each assertion that has an engine form. The pieces and the list of bad pieces are the ones that
tests/engine/test_house3d_pieces.py took from the legacy file.

What stays in the legacy file: the access rule and the schema of the commands, the panel's own numbers, the backups,
restores and factory resets of the bridge, and the store's version in Home Assistant. A failed write here is one that
raises, because the engine's store raises when its transaction fails; the legacy write was one that Home Assistant's
store swallows.
"""
from __future__ import annotations

import copy

import pytest

from padspan_engine import house3d_store as H
from padspan_engine import ws_house3d as W
from padspan_engine.const import (DATA_FABRIC, DATA_MODEL, DOMAIN, FABRIC_STORE_KEY, HOUSE3D_STORE_KEY, MAPS_STORE_KEY,
                                  MODEL_STORE_KEY, SETTINGS_STORE_KEY)
from padspan_engine.contract import messages
from padspan_engine.storage import stored
from tests.engine.house3d_commands import (_backups, _clear, _edit, _engine, _others, _saves, _seed, _stamp, _store,
                                           _stored, _tier, database)  # noqa: F401
from tests.engine.test_house3d_edit_commands import _DOOR, _WIN
from tests.engine.test_house3d_pieces import _BAD, _pieces, _sofa


# ═══ the gate ═════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("how", ["off", "free", "bright"])
async def test_refused_while_off_and_below_pro_and_nothing_written(database, tmp_path, monkeypatch, how):
    engine = _engine(database, tmp_path, on=how != "off")
    _tier(engine, "pro" if how == "off" else how)
    writes = _saves(monkeypatch)
    out = await _edit(engine, **_pieces(_sofa()))
    assert out["error"] == W.OFF_CODE
    assert writes == [] and await _stored(engine) is None


async def test_any_user_at_pro_saves_furniture_and_the_schema_takes_it(database, tmp_path):
    engine = _engine(database, tmp_path)
    out = await _edit(engine, **_pieces(_sofa()))
    assert out["data"]["pieces"]["fur_1a2b3c4d"]["recipe"]["kind"] == "sofa"
    assert out["counts"]["pieces"] == 1


# ═══ checked on the way in ════════════════════════════════════════════════════

@pytest.mark.parametrize("name", sorted(_BAD))
async def test_a_bad_piece_is_refused_and_nothing_written(database, tmp_path, monkeypatch, name):
    engine = _engine(database, tmp_path)
    writes = _saves(monkeypatch)
    out = await _edit(engine, **copy.deepcopy(_BAD[name]))
    assert out.get("error") == "invalid", (name, out)
    assert writes == [] and await _stored(engine) is None, name


# ═══ atomic, and one write with the rest of the draft ═════════════════════════

async def test_one_bad_piece_and_nothing_of_the_save_is_written(database, tmp_path, monkeypatch):
    before = {**H.empty(), "pieces": {"fur_1a2b3c4d": _sofa()}}
    engine = _engine(database, tmp_path)
    await _seed(engine, before)
    raw, stamp = await _stored(engine), _stamp(engine)
    writes = _saves(monkeypatch)
    out = await _edit(engine, openings={"win_5e6f7a8b": dict(_WIN)}, lights={"light.kitchen": {"z_m": 2.0}},
                      pieces={"fur_1a2b3c4d": _sofa(x_m=1.0), "fur_00000001": _sofa(id="fur_00000001", z_m=99)})
    assert out["error"] == "invalid" and "z_m" in out["message"]
    assert writes == [] and await _stored(engine) == raw and _stamp(engine) == stamp
    assert _store(engine).data == H.normalise(before)


async def test_a_failed_write_changes_no_furniture(database, tmp_path, monkeypatch):
    # The legacy case's write was one that Home Assistant's store swallows; the engine's store raises instead.
    before = {**H.empty(), "pieces": {"fur_1a2b3c4d": _sofa()}}
    engine = _engine(database, tmp_path)
    await _seed(engine, before)
    store = await H.async_get_store(engine)

    async def _fails(self, data):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(stored.Store, "async_save", _fails)
    out = await _edit(engine, pieces={"fur_1a2b3c4d": None})
    assert out["error"] == "save_failed" and store.data == before


async def test_furniture_doors_and_heights_are_one_write(database, tmp_path, monkeypatch):
    engine = _engine(database, tmp_path)
    writes = _saves(monkeypatch)
    out = await _edit(engine, openings={"door_0a1b2c3d": dict(_DOOR)}, devices={"sensor.t": {"z_m": 1.4}},
                      pieces={"fur_1a2b3c4d": _sofa(), "fur_00000001": _sofa(id="fur_00000001", floor_id="up", z_m=0.75)})
    assert writes == [HOUSE3D_STORE_KEY]
    assert out["counts"] == {"pieces": 2, "lights": 0, "openings": 1, "devices": 1, "figures": 0, "rooms": 0, "floors": 0}
    assert await _stored(engine) == out["data"]


# ═══ Remove all furniture ═════════════════════════════════════════════════════

async def _furnished(engine) -> dict:
    data = {**H.empty(), "pieces": {"fur_1a2b3c4d": _sofa(), "fur_00000001": _sofa(id="fur_00000001")},
            "openings": {"win_5e6f7a8b": dict(_WIN)}, "lights": {"light.a": {"z_m": 1.5}}, "library": {"x": 1},
            "future_top": [1]}
    await _seed(engine, data)
    return data


async def test_remove_all_furniture_backs_up_first_then_removes_every_piece_and_keeps_the_rest(database, tmp_path):
    engine = _engine(database, tmp_path)
    order = []

    def _bk(kind, data):
        order.append(("backup", data["note"], tuple(data["store_keys"]), copy.deepcopy(_store(engine).data["pieces"])))
        return messages.Result(ok=True, result="bk_9")

    engine.bridge.handler = _bk
    before = await _furnished(engine)
    out = await _clear(engine, only="pieces")
    assert out == {"cleared": True, "backup_id": "bk_9"}
    assert order[0][1] == "Before removing all furniture in Live Aboard" and order[0][2] == (HOUSE3D_STORE_KEY,)
    assert set(order[0][3]) == {"fur_1a2b3c4d", "fur_00000001"}, "the backup has the furniture"
    on_disk = await _stored(engine)
    assert on_disk == {**before, "pieces": {}}, "every piece gone, everything else kept"
    assert _store(engine).data == on_disk


@pytest.mark.parametrize("how", ["off", "free", "no furniture", "a newer file"])
async def test_remove_all_furniture_refused_or_nothing_to_do_takes_no_backup(database, tmp_path, monkeypatch, how):
    engine = _engine(database, tmp_path, on=how != "off")
    _tier(engine, "free" if how == "free" else "pro")
    if how == "no furniture":
        await _seed(engine, {**H.empty(), "lights": {"light.a": {"z_m": 1.0}}})
    elif how == "a newer file":
        await _seed(engine, {"schema": 2, "pieces": [{"id": "fur_1a2b3c4d"}]})
    else:
        await _furnished(engine)
    raw, stamp = await _stored(engine), _stamp(engine)
    writes = _saves(monkeypatch)
    out = await _clear(engine, only="pieces")
    want = {"off": {"error": W.OFF_CODE}, "free": {"error": W.OFF_CODE}, "a newer file": {"error": W.NEWER_CODE},
            "no furniture": {"cleared": True, "backup_id": None}}[how]
    assert out == want
    assert _backups(engine) == [] and writes == [] and await _stored(engine) == raw and _stamp(engine) == stamp


# ═══ editing furniture changes no other file ═════════════════════════════════

async def test_editing_furniture_changes_no_other_file(database, tmp_path, monkeypatch):
    """The fabric (rooms, walls, light positions), the model, the maps and the
    settings keep every byte through adding, moving, raising, moving between
    floors and removing furniture; the 3D file is the only write."""
    seeds = {
        FABRIC_STORE_KEY: {"rf_barriers_m": [{"id": "bar_a71a3324", "floor_id": "main",
                                              "points_m": [[3.035, -9.228], [5.46, -9.255]]}],
                           "light_positions_m": {"light.lounge_lamp": {"x_m": 1.0, "y_m": 2.0, "floor_id": "main"}}},
        MODEL_STORE_KEY: {"floors": [{"id": "main"}, {"id": "up"}], "scanner_positions_m": {"aa": {"z_m": 2.1}}},
        MAPS_STORE_KEY: {"maps": [{"id": "m1", "name": "Main floor"}]},
        SETTINGS_STORE_KEY: {"atlas_3d_enabled": True},
    }
    engine = _engine(database, tmp_path)
    for k, v in seeds.items():
        await _seed(engine, v, k)
    raw = _others(engine)
    live = {DATA_MODEL: {"light_positions_m": {"light.lounge_lamp": {"x_m": 1.0}}}, DATA_FABRIC: {"rf_barriers_m": []}}
    for k, v in live.items():
        engine.data[DOMAIN][k] = copy.deepcopy(v)
    writes = _saves(monkeypatch)
    await _edit(engine, **_pieces(_sofa(entity_id="light.lounge_lamp")))
    await _edit(engine, **_pieces(_sofa(floor_id="up", z_m=0.9, rotation=105)))
    await _edit(engine, pieces={"fur_1a2b3c4d": None})
    assert writes == [HOUSE3D_STORE_KEY] * 3
    assert _others(engine) == raw
    for k, v in live.items():
        assert engine.data[DOMAIN][k] == v, k
