# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard, Furnish's floors and walls: each room's floor material and wall colours, and each floor's outside wall
colour, saved by house3d_edit on the engine's database.

The cases came from the legacy file tests/test_house3d_finish.py, which called the websocket handler with a connection
and wrote the 3D file to disk through a stand-in for Home Assistant's store. Each case here keeps its legacy name and
each assertion that has an engine form. The cases of the store's edit alone that a tool moved are in
tests/engine/test_house3d_finish.py.

What stays in the legacy file: the command's schema, the read house3d_get, the backups and restores of the bridge, and
the opt-in report.
"""
from __future__ import annotations

from padspan_engine import house3d_store as H
from padspan_engine import ws_house3d as W
from padspan_engine.const import DATA_HOUSE3D, DOMAIN
from tests.engine.house3d_commands import _edit, _engine, _stored, database  # noqa: F401

_DEN = {"floor": "wood", "wall": "#3f6e8c", "walls": {"0": "#aa3322", "2": "#ffffff"}}


# ═══ saved, read back ═════════════════════════════════════════════════════════

async def test_any_user_at_pro_saves_them_and_a_restart_reads_them_back(database, tmp_path):
    engine = _engine(database, tmp_path)
    out = await _edit(engine, rooms={"Den": dict(_DEN)}, floors={"main": {"outside": "#c8b89a"}})
    assert out["data"]["rooms"] == {"Den": _DEN} and out["counts"]["rooms"] == 1 and out["counts"]["floors"] == 1
    on_disk = await _stored(engine)
    assert on_disk["rooms"] == {"Den": _DEN} and on_disk["floors"] == {"main": {"outside": "#c8b89a"}}
    engine.data[DOMAIN].pop(DATA_HOUSE3D)                                  # a restart: read from the file again
    again = (await H.async_get_store(engine)).data
    assert again["rooms"] == {"Den": _DEN} and again["floors"] == {"main": {"outside": "#c8b89a"}}


async def test_refused_while_off_like_every_other_save(database, tmp_path):
    engine = _engine(database, tmp_path, on=False)
    assert (await _edit(engine, rooms={"Den": dict(_DEN)}))["error"] == W.OFF_CODE
    assert await _stored(engine) is None
