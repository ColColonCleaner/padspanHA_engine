# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard P7: the import preview writes nothing (ws_house3d_import.house3d_import_preview), on the engine.

The cases came from the legacy file tests/test_house3d_import.py. Each one keeps its legacy name, its docstring and
each assertion. tests/engine/test_ws_house3d_import.py holds a part of each case: the refusal, and that the database
holds no row of a store that keeps its data in `json_rows`. A case here holds the rest. The legacy case counted each
write of Home Assistant's store (`disk.writes`), and its port counts each call of `Store.async_save` (`_saves`), so a
write of the settings store, which keeps no row in `json_rows`, is counted too. The legacy case of the five stores
wrote each store's file, and its port saves each store into the engine's database and compares each row of each table.

The engine holds no licence key. A legacy case gave the settings a key, and its port gives the engine the bridge's
answer for that key (`ANSWERS`).
"""
from __future__ import annotations

import base64
import copy

import pytest

from padspan_engine import commands
from padspan_engine import ws_house3d as W3
from padspan_engine.const import (DATA_FABRIC, DATA_HOUSE3D, DATA_MODEL, DOMAIN, FABRIC_STORE_KEY, HOUSE3D_STORE_KEY,
                                  MAPS_STORE_KEY, MODEL_STORE_KEY, SETTINGS_STORE_KEY)
from padspan_engine.context import Engine
from padspan_engine.storage import stored
from tests.engine.house3d_commands import ANSWERS, PREVIEW, _engine, _result, _saves, _seed, database  # noqa: F401
from tests.engine.test_sh3d_furniture import _FURNISHED, _ROOMS, _home, _make_sh3d


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


_FILE = _b64(_make_sh3d(_home(_ROOMS + _FURNISHED)))


async def _preview(engine: Engine, b64: str = _FILE) -> dict:
    """house3d_import_preview: its result, or {"error": code, "message": sentence}, as the legacy `_preview` gave."""
    reply = await commands.run(engine, PREVIEW, {"sh3d_base64": b64})
    if not reply.ok:
        return {"error": reply.code, "message": reply.error}
    return reply.result


async def _no_file(engine: Engine) -> bool:
    """The engine's form of the legacy check that the 3D file does not exist."""
    return not await stored.Store(engine.database, HOUSE3D_STORE_KEY).async_written()


def _rows(engine: Engine) -> dict:
    """Each row of each table of the database: the engine's form of each store file's bytes."""
    out = {}
    for (table,) in engine.database.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name").fetchall():
        out[table] = sorted(engine.database.execute(f'SELECT * FROM "{table}"').fetchall(), key=repr)
    return out


# ═══ refused, and nothing touched ════════════════════════════════════════════

async def test_refused_while_off_and_nothing_is_read_or_written(database, tmp_path, monkeypatch):
    engine = _engine(database, tmp_path, on=False)
    writes = _saves(monkeypatch)
    out = await _preview(engine)
    assert out["error"] == W3.OFF_CODE and out["message"] == W3.OFF_MESSAGE
    assert writes == [] and await _no_file(engine)


@pytest.mark.parametrize("tier", ["free", "bright"])
async def test_below_pro_it_is_as_if_off_whatever_the_switch_says(database, tmp_path, monkeypatch, tier):
    engine = _engine(database, tmp_path, answer=ANSWERS[tier])
    writes = _saves(monkeypatch)
    out = await _preview(engine)
    assert out["error"] == W3.OFF_CODE and "Pro" in out["message"] and "padspan.traks.ca" in out["message"]
    assert writes == [] and await _no_file(engine)


# ═══ the room import's upload mechanism and limits ═══════════════════════════

@pytest.mark.parametrize("b64,code,words", [
    ("not base64!!", "bad_base64", "decode"),
    (_b64(b"not a zip at all"), "parse_failed", "not a ZIP"),
    (_b64(_make_sh3d('<?xml version="1.0"?><!DOCTYPE home [<!ENTITY a "a">]><home/>')), "parse_failed", "DOCTYPE"),
    (_b64(_make_sh3d("<home><pieceOfFurniture")), "parse_failed", "not valid XML"),
    ("", "parse_failed", "not a ZIP"),
# Named ids: a ZIP made here carries the clock in its header, and xdist
# workers that collect a second apart refuse to run differing test names.
], ids=["not_base64", "not_a_zip", "doctype", "bad_xml", "empty"])
async def test_what_cannot_be_read_is_said_plainly_and_nothing_is_written(database, tmp_path, monkeypatch, b64, code,
                                                                          words):
    engine = _engine(database, tmp_path)
    writes = _saves(monkeypatch)
    out = await _preview(engine, b64)
    assert out["error"] == code and words in out["message"], out
    assert writes == []


# ═══ it writes nothing ═══════════════════════════════════════════════════════

async def test_the_preview_writes_nothing_and_reads_nothing_but_the_upload(database, tmp_path, monkeypatch):
    """Declining the preview writes nothing because the preview itself
    never writes: the 3D file, the fabric, the model, the maps and the
    settings keep every byte, the live map is unchanged, and the 3D file is
    not even loaded."""
    seeds = {
        HOUSE3D_STORE_KEY: {"schema": 1, "pieces": {}, "openings": {"win_5e6f7a8b": {
            "kind": "window", "floor_id": "main", "a_m": [2.1, -9.23], "b_m": [3.3, -9.23], "sill_m": 0.9,
            "head_m": 2.1}}},
        FABRIC_STORE_KEY: {"rf_barriers_m": [{"id": "bar_a71a3324", "name": "Barrier 1", "material": "metal",
                                              "floor_id": "main", "points_m": [[3.035, -9.228], [5.46, -9.255]]}],
                           "room_geometry_m": {"Kitchen": {"floor_id": "main", "points_m": [[0, 0], [4, 0], [4, 3]]}}},
        MODEL_STORE_KEY: {"floors": [{"id": "main", "name": "Main"}]},
        MAPS_STORE_KEY: {"maps": [{"id": "m1", "name": "Main floor"}]},
        SETTINGS_STORE_KEY: {"atlas_3d_enabled": True},
    }
    engine = _engine(database, tmp_path)
    for k, v in seeds.items():
        await _seed(engine, v, k)
    for k in seeds:
        assert await stored.Store(engine.database, k).async_written(), k
    raw = _rows(engine)
    live = {DATA_MODEL: {"light_positions_m": {"light.kitchen": {"x_m": 1.0}}}, DATA_FABRIC: {"rf_barriers_m": []}}
    for k, v in live.items():
        engine.data[DOMAIN][k] = copy.deepcopy(v)
    engine.data[DOMAIN].pop(DATA_HOUSE3D, None)
    writes = _saves(monkeypatch)
    for _ in range(3):
        out = _result(await commands.run(engine, PREVIEW, {"sh3d_base64": _FILE}))
        assert len(out["pieces"]) == 5
    assert writes == []
    assert _rows(engine) == raw
    for k, v in live.items():
        assert engine.data[DOMAIN][k] == v, k
    assert DATA_HOUSE3D not in engine.data[DOMAIN], "the 3D file is never loaded by a preview"
