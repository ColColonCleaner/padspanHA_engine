# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard P1, part C: the 3D editor's Save (ws_house3d.house3d_edit), on the engine's database.

The cases came from the legacy file tests/test_house3d_edit.py, which called the websocket handler with a connection
and wrote the 3D file to disk through a stand-in for Home Assistant's store. Each case here keeps its legacy name, its
docstring and each assertion that has an engine form: the command runs through `commands.run`, the file is the store's
rows, and a count of the calls of `Store.async_save` stands for the legacy count of the disk's writes.

What stays in the legacy file: the access rule and the schema of the command, the backups of the bridge, the read
house3d_get (the topic `house3d` replaces it), and the form of a failed write that Home Assistant's store swallows
(the engine's store raises when its transaction fails).
"""
from __future__ import annotations

import asyncio
import copy
import math

import pytest

from padspan_engine import commands
from padspan_engine import house3d_store as H
from padspan_engine.const import (DATA_FABRIC, DATA_MODEL, DOMAIN, FABRIC_STORE_KEY, HOUSE3D_STORE_KEY, MAPS_STORE_KEY,
                                  MODEL_STORE_KEY, SETTINGS_STORE_KEY)
from padspan_engine.storage import stored
from tests.engine.house3d_commands import (EDIT, _edit, _engine, _others, _result, _saves, _seed, _stamp, _store,
                                           _stored, database)  # noqa: F401

_WIN = {"kind": "window", "floor_id": "main", "a_m": [2.1, -9.23], "b_m": [3.3, -9.23], "sill_m": 0.9, "head_m": 2.1}
_DOOR = {"kind": "door", "floor_id": "main", "a_m": [5.0, 0.0], "b_m": [5.0, 0.9], "head_m": 2.03,
         "hinge": "left", "swing": "in"}


# ═══ checked on the way in ═══════════════════════════════════════════════════

def _win(**kw):
    return {"openings": {"win_5e6f7a8b": {**_WIN, **kw}}}


def _door(**kw):
    return {"openings": {"door_0a1b2c3d": {**_DOOR, **kw}}}


_BAD = {
    "window narrower than 0.3 m": _win(b_m=[2.39, -9.23]),
    "door narrower than 0.6 m": _door(b_m=[5.0, 0.59]),
    "window wider than 50 m": _win(b_m=[60.0, -9.23]),
    "sill above the head": _win(sill_m=2.2, head_m=2.1),
    "head equal to the sill": _win(sill_m=1.0, head_m=1.0),
    "a NaN": _win(sill_m=math.nan),
    "an infinity": _win(a_m=[math.inf, 0.0]),
    "a bool for a number": _win(sill_m=True),
    "text for a number": _win(head_m="2.1"),
    "a negative sill": _win(sill_m=-0.1),
    "a head over 10 m": _win(head_m=10.5),
    "a door 0.4 m high": _door(head_m=0.4),
    "a hinge not left or right": _door(hinge="up"),
    "a swing not in or out": _door(swing="sideways"),
    "a window with a hinge": _win(hinge="left"),
    "a door with a sill": {"openings": {"door_0a1b2c3d": {**_DOOR, "sill_m": 0.0}}},
    "a point of three numbers": _win(a_m=[1.0, 2.0, 3.0]),
    "a missing key": {"openings": {"win_5e6f7a8b": {k: v for k, v in _WIN.items() if k != "head_m"}}},
    "an unknown key": _win(colour="red"),
    "a win_ id that is a door": {"openings": {"win_5e6f7a8b": dict(_DOOR)}},
    "a floor id that is empty": _win(floor_id=" "),
    "a short id": {"openings": {"win_5e6f7a8": dict(_WIN)}},
    "an id in capitals": {"openings": {"win_5E6F7A8B": dict(_WIN)}},
    "an id not hex": {"openings": {"door_zzzzzzzz": dict(_DOOR)}},
    "a barrier id with a space": {"openings": {"bar 1": {"hinge": "right"}}},
    "a barrier id of 41 characters": {"openings": {"b" * 41: {"hinge": "right"}}},
    "a barrier override with a floor": {"openings": {"bar_a71a3324": {"hinge": "right", "floor_id": "main"}}},
    "an empty barrier override": {"openings": {"bar_a71a3324": {}}},
    "a barrier head under its sill": {"openings": {"bar_a71a3324": {"sill_m": 1.5, "head_m": 1.0}}},
    "a light that is not an entity id": {"lights": {"Light.Kitchen": {"z_m": 1.0}}},
    "a light with two dots": {"lights": {"light..kitchen": {"z_m": 1.0}}},
    "a device with no domain": {"devices": {"kitchen_temperature": {"z_m": 1.0}}},
    "a height under the floor": {"lights": {"light.kitchen": {"z_m": -0.01}}},
    "a height over 10 m": {"devices": {"sensor.kitchen_temperature": {"z_m": 10.01}}},
    "a height with another key": {"lights": {"light.kitchen": {"z_m": 1.0, "x_m": 2.0}}},
    "an entry that is a list": {"lights": {"light.kitchen": [1.0]}},
    "a section that is a list": {"lights": [["light.kitchen", 1.0]]},
    "nothing at all": {},
    "an added id with a newline after it": {"openings": {"win_5e6f7a8b\n": dict(_WIN)}},
    "a barrier id with a newline after it": {"openings": {"bar_a71a3324\n": {"hinge": "right"}}},
    "a light id with a newline after it": {"lights": {"light.kitchen\n": {"z_m": 1.0}}},
    "a number too big for a float": {"lights": {"light.kitchen": {"z_m": 10 ** 400}}},
}


@pytest.mark.parametrize("name", sorted(_BAD))
async def test_a_bad_edit_is_refused_and_nothing_written(database, tmp_path, monkeypatch, name):
    engine = _engine(database, tmp_path)
    writes = _saves(monkeypatch)
    out = await _edit(engine, **_BAD[name])
    assert out.get("error") == "invalid", (name, out)
    assert writes == [] and await _stored(engine) is None, name


# ═══ atomic ═════════════════════════════════════════════════════════════════

async def test_one_bad_entry_and_nothing_of_the_edit_is_written(database, tmp_path, monkeypatch):
    before = {**H.empty(), "lights": {"light.kitchen": {"z_m": 1.2}}}
    engine = _engine(database, tmp_path)
    await _seed(engine, before)
    raw, stamp = await _stored(engine), _stamp(engine)
    writes = _saves(monkeypatch)
    out = await _edit(engine, openings={"win_5e6f7a8b": dict(_WIN)}, lights={"light.kitchen": {"z_m": 2.0}},
                      devices={"sensor.kitchen_temperature": {"z_m": 99}})
    assert out["error"] == "invalid" and "z_m" in out["message"]
    assert writes == [] and await _stored(engine) == raw and _stamp(engine) == stamp
    assert _store(engine).data == H.normalise(before), "memory unchanged too"


async def test_saves_take_turns(database, tmp_path, monkeypatch):
    """Two Saves at once, the first of which fails: the second neither
    carries the first's change nor is rolled back by it, and the memory and
    the file agree."""
    engine = _engine(database, tmp_path)
    await _seed(engine, H.empty())
    store = await H.async_get_store(engine)
    real, calls = stored.Store.async_save, []

    async def _slow_save(self, data):
        # Each write yields to the loop, so the two commands can interleave; the first write fails.
        calls.append(self.key)
        await asyncio.sleep(0)
        if len(calls) == 1:
            raise OSError(28, "No space left on device")
        return await real(self, data)

    monkeypatch.setattr(stored.Store, "async_save", _slow_save)
    first, second = await asyncio.gather(commands.run(engine, EDIT, {"lights": {"light.a": {"z_m": 1.1}}}),
                                         commands.run(engine, EDIT, {"lights": {"light.b": {"z_m": 2.2}}}))
    assert not first.ok and first.code == "save_failed"
    assert _result(second)["data"]["lights"] == {"light.b": {"z_m": 2.2}}
    on_disk = await _stored(engine)
    assert store.data == on_disk and on_disk["lights"] == {"light.b": {"z_m": 2.2}}


async def test_two_first_uses_at_once_load_one_store(database, tmp_path, monkeypatch):
    """A Save and a read that both find nothing loaded: one store, so the
    Save is in the memory every later Save starts from."""
    engine = _engine(database, tmp_path)
    await _seed(engine, H.empty())
    real_load, real_save = stored.Store.async_load, stored.Store.async_save

    async def _slow_load(self):
        # A load and a save each yield to the loop, as the legacy stand-in's slow store did.
        data = await real_load(self)
        await asyncio.sleep(0)
        return data

    async def _slow_save(self, data):
        await asyncio.sleep(0)
        return await real_save(self, data)

    monkeypatch.setattr(stored.Store, "async_load", _slow_load)
    monkeypatch.setattr(stored.Store, "async_save", _slow_save)
    # The engine's form of the legacy read house3d_get: the store's first use, as that read made it.
    await asyncio.gather(commands.run(engine, EDIT, {"lights": {"light.a": {"z_m": 1.5}}}), H.async_get_store(engine))
    out = await _edit(engine, lights={"light.b": {"z_m": 2.0}})
    assert set(out["data"]["lights"]) == {"light.a", "light.b"}
    assert set((await _stored(engine))["lights"]) == {"light.a", "light.b"}


@pytest.mark.parametrize("schema", [2, 99, "1", 1.5, True, None, -1])
async def test_a_newer_padspans_file_is_kept_whole_and_never_written(database, tmp_path, monkeypatch, schema):
    """After a downgrade the file can be a newer PadSpan's: read and kept
    whole in memory (backups carry it as it is), and never written. An edit
    reshaped its sections to this version's and wrote them back."""
    newer = {"schema": schema, "lights": [{"entity_id": "light.a", "z_m": 1.4}], "devices": 5,
             "openings": {"win_00000001": {**_WIN, "tint": "blue"}}, "rooms3d": {"k": 1}}
    engine = _engine(database, tmp_path)
    await _seed(engine, newer)
    raw, stamp = await _stored(engine), _stamp(engine)
    writes = _saves(monkeypatch)
    out = await _edit(engine, openings={"door_0a1b2c3d": dict(_DOOR)})
    assert out == {"error": "house3d_newer", "message": H.NEWER_MESSAGE}
    assert writes == [] and await _stored(engine) == raw and _stamp(engine) == stamp
    assert _store(engine).data == newer, "every section kept as it is"
    # The legacy read answered the store's counts.
    assert _store(engine).counts() == {"pieces": 0, "lights": 0, "openings": 1, "devices": 0,
                                       "figures": 0, "rooms": 0, "floors": 0}
    with pytest.raises(H.EditError):
        H.apply_edit(newer, {"openings": {"door_0a1b2c3d": dict(_DOOR)}})


@pytest.mark.parametrize("schema,want", [(1, True), (0, True), ("absent", True), (1.0, False), (0.0, False), (2, False),
                                         (True, False)])
async def test_the_read_says_whether_this_version_writes_the_file(database, tmp_path, schema, want):
    """The browser can't tell a schema of 1.0 from 1 (JSON reads both as the
    number 1), and this version never writes the first: house3d_get says
    itself whether the file is writable, by the same rule as every write."""
    data = {**H.empty(), "lights": {"light.a": {"z_m": 1.0}}}
    if schema == "absent":
        data.pop("schema")
    else:
        data["schema"] = schema
    engine = _engine(database, tmp_path)
    await _seed(engine, data)
    # The legacy read's "writable" was H.writable of the store's data.
    assert H.writable((await H.async_get_store(engine)).data) is want
    assert ("error" in await _edit(engine, lights={"light.b": {"z_m": 2.0}})) is not want, "the read says what the write does"


async def test_the_whole_draft_is_one_write(database, tmp_path, monkeypatch):
    engine = _engine(database, tmp_path)
    writes = _saves(monkeypatch)
    out = await _edit(engine, openings={"win_5e6f7a8b": dict(_WIN), "door_0a1b2c3d": dict(_DOOR),
                                        "bar_a71a3324": {"hinge": "right"}},
                      lights={"light.kitchen": {"z_m": 1.55}}, devices={"sensor.kitchen_temperature": {"z_m": 1.4}})
    assert writes == [HOUSE3D_STORE_KEY], "one store write for the whole draft"
    assert out["counts"]["openings"] == 3 and out["counts"]["lights"] == 1 and out["counts"]["devices"] == 1
    assert await _stored(engine) == out["data"]


# ═══ tolerant: what it does not own stays ════════════════════════════════════

async def test_every_key_it_does_not_own_is_kept(database, tmp_path):
    # The tracked id of a beacon's look is a made-up address (the legacy case had another made-up one).
    seeded = {
        "schema": 1, "future_top": {"x": 1}, "rooms3d": {"kept": True},
        "pieces": {"fur_1": {"id": "fur_1", "recipe": {"kind": "sofa"}, "label": "Mum's old couch"}},
        "figures": {"person.alex": {"params": {"height_m": 1.8}}}, "library": {"terms_version": 1},
        "lights": {"light.a": {"z_m": 1.0, "glow": "warm"}, "light.b": {"z_m": 2.0}, "light.c": {"z_m": 0.5, "note": "n"}},
        "devices": {"02:00:00:5A:5A:01": {"recipe": {"kind": "tag"}}, "sensor.t": {"z_m": 1.5}},
        "openings": {"bar_a71a3324": {"hinge": "left", "swing": "in", "lean": 3},
                     "win_00000001": {**_WIN, "tint": "blue"}},
    }
    engine = _engine(database, tmp_path)
    await _seed(engine, seeded)
    out = (await _edit(engine,
                       lights={"light.a": {"z_m": 1.25}, "light.b": None, "light.c": None},
                       devices={"sensor.t": {"z_m": 1.6}},
                       openings={"bar_a71a3324": {"hinge": "right"}, "win_00000001": None,
                                 "door_0a1b2c3d": dict(_DOOR)}))["data"]
    for k in ("future_top", "rooms3d", "pieces", "figures", "library"):
        assert out[k] == seeded[k], k
    assert out["lights"] == {"light.a": {"z_m": 1.25, "glow": "warm"}, "light.c": {"note": "n"}}
    assert out["devices"] == {"02:00:00:5A:5A:01": {"recipe": {"kind": "tag"}}, "sensor.t": {"z_m": 1.6}}
    assert out["openings"]["bar_a71a3324"] == {"lean": 3, "hinge": "right"}, "set replaces what it owns, keeps the rest"
    assert "win_00000001" not in out["openings"], "a window drawn in 3D goes whole"
    assert out["openings"]["door_0a1b2c3d"] == _DOOR


async def test_a_floor_that_no_longer_exists_is_accepted(database, tmp_path):
    engine = _engine(database, tmp_path)
    out = await _edit(engine, openings={"win_5e6f7a8b": {**_WIN, "floor_id": "a_floor_since_deleted"}})
    assert out["data"]["openings"]["win_5e6f7a8b"]["floor_id"] == "a_floor_since_deleted"


# ═══ the map is never written ════════════════════════════════════════════════

async def test_editing_and_saving_leaves_the_map_bytes_unchanged(database, tmp_path, monkeypatch):
    """The fabric (rooms, walls, light positions), the model, the maps and
    the settings keep every byte; the 3D file is the only write."""
    seeds = {
        FABRIC_STORE_KEY: {"rf_barriers_m": [{"id": "bar_a71a3324", "name": "Barrier 1", "material": "metal",
                                              "floor_id": "main", "points_m": [[3.035, -9.228], [5.46, -9.255]]}],
                           "light_positions_m": {"light.kitchen": {"x_m": 1.0, "y_m": 2.0, "floor_id": "main"}},
                           "room_geometry_m": {"Kitchen": {"floor_id": "main", "points_m": [[0, 0], [4, 0], [4, 3]]}}},
        MODEL_STORE_KEY: {"floors": [{"id": "main", "name": "Main"}], "scanner_positions_m": {"aa": {"z_m": 2.1}}},
        MAPS_STORE_KEY: {"maps": [{"id": "m1", "name": "Main floor"}]},
        SETTINGS_STORE_KEY: {"atlas_3d_enabled": True},
    }
    engine = _engine(database, tmp_path)
    for k, v in seeds.items():
        await _seed(engine, v, k)
    raw = _others(engine)
    live = {DATA_MODEL: {"light_positions_m": {"light.kitchen": {"x_m": 1.0}}}, DATA_FABRIC: {"rf_barriers_m": []}}
    for k, v in live.items():
        engine.data[DOMAIN][k] = copy.deepcopy(v)
    writes = _saves(monkeypatch)
    await _edit(engine, openings={"win_5e6f7a8b": dict(_WIN), "bar_a71a3324": {"hinge": "right", "swing": "out"}},
                lights={"light.kitchen": {"z_m": 1.55}}, devices={"sensor.kitchen_temperature": {"z_m": 1.4}})
    await _edit(engine, openings={"win_5e6f7a8b": None}, lights={"light.kitchen": None})
    assert writes == [HOUSE3D_STORE_KEY, HOUSE3D_STORE_KEY]
    assert _others(engine) == raw
    for k, v in live.items():
        assert engine.data[DOMAIN][k] == v, k
