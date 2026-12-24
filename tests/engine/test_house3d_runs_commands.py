# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard's Strip tool: where an LED strip or a string of lights really goes, in the 3D file (house3d_edit's
lights[<entity id>].run, the store's edit, and house3d_clear's "Remove all furniture"), on the engine.

The cases came from the legacy file tests/test_house3d_runs.py. A case of a command runs it through `commands.run` on
the engine's database; each other case calls the store's functions as the legacy case did. Each keeps its legacy
name, its docstring and each assertion. The cases that a tool moved are in tests/engine/test_house3d_runs.py.
"""
from __future__ import annotations

import copy

import pytest

from padspan_engine import house3d_store as H
from tests.engine.house3d_commands import BACKUP_ID, _clear, _edit, _engine, _seed, _stored, database  # noqa: F401
from tests.engine.test_house3d_pieces import _sofa

_RUN = {"pts": [[1.0, 0.02, 1.4], [3.5, 0.02, 1.4], [3.5, 2.0, 1.4]], "face": "down", "loop": False}
_LOOP = {"pts": [[0.02, 0.02, 2.5], [5.98, 0.02, 2.5], [5.98, 4.98, 2.5], [0.02, 4.98, 2.5]], "face": "up", "loop": True,
         "gaps": [2]}
_STRING = {"pts": [[0.0, 0.0, 2.4], [4.0, 0.0, 2.4], [4.0, 3.0, 2.2]], "face": "room", "loop": False,
           "sag_m": 0.3, "spacing_m": 0.4}


def _set(entry: dict, base: dict | None = None) -> dict:
    return H.apply_edit(base or H.empty(), {"lights": {"light.a": entry}})


# ═══ checked on the way in ════════════════════════════════════════════════════

@pytest.mark.parametrize("run", [_RUN, _LOOP, _STRING, {**_RUN, "piece": "fur_1a2b3c4d"}])
def test_a_good_run_is_kept_as_sent(run):
    base = {**H.empty(), "pieces": {"fur_1a2b3c4d": _sofa()}}
    out = _set({"kind": "string" if "sag_m" in run else "undercab", "run": copy.deepcopy(run)}, base)
    assert out["lights"]["light.a"]["run"] == run


async def test_a_bad_run_writes_nothing(database, tmp_path):
    engine = _engine(database, tmp_path)
    await _seed(engine, {**H.empty(), "lights": {"light.a": {"run": _RUN}}})
    before = await _stored(engine)
    out = await _edit(engine, lights={"light.a": {"run": {**_RUN, "face": "sideways"}}, "light.b": {"z_m": 1.0}})
    assert "error" in out and "face must be one of" in out["message"], out
    assert await _stored(engine) == before


# ═══ on a piece of furniture ══════════════════════════════════════════════════

def test_piece_point_is_the_pieces_own_frame():
    p = _sofa(x_m=2.0, y_m=1.0, z_m=0.5, rotation=90.0)
    # across (cos, sin) = (0, 1) and to the front (-sin, cos) = (-1, 0) at 90°.
    assert H.piece_point(p, [1.0, 0.0, 0.2]) == [2.0, 2.0, 0.7]
    assert H.piece_point(p, [0.0, 0.5, 0.0]) == [1.5, 1.0, 0.5]
    assert H.piece_point(_sofa(x_m=0, y_m=0, z_m=0, rotation=0.0), [0.3, -0.2, 1.0]) == [0.3, -0.2, 1.0]


def test_a_piece_removed_in_the_same_save_leaves_its_run_where_it_was():
    sofa = _sofa(x_m=2.0, y_m=1.0, z_m=0.0, rotation=90.0)
    base = H.apply_edit({**H.empty(), "pieces": {sofa["id"]: sofa}},
                        {"lights": {"light.a": {"kind": "undercab", "run": {**_RUN, "piece": sofa["id"]}}}})
    out = H.apply_edit(base, {"pieces": {sofa["id"]: None}})
    run = out["lights"]["light.a"]["run"]
    assert "piece" not in run and run["face"] == "down" and run["loop"] is False
    assert run["pts"] == [H.piece_point(sofa, p) for p in _RUN["pts"]]
    assert out["lights"]["light.a"]["kind"] == "undercab"


async def test_remove_all_furniture_leaves_the_runs_on_pieces_where_they_were(database, tmp_path):
    engine = _engine(database, tmp_path)
    sofa = _sofa(x_m=3.0, y_m=2.0, z_m=0.4, rotation=180.0)
    data = {**H.empty(), "pieces": {sofa["id"]: sofa},
            "lights": {"light.a": {"kind": "tv", "run": {**_RUN, "piece": sofa["id"]}}, "light.b": {"run": _LOOP}}}
    await _seed(engine, data)
    assert await _clear(engine, only="pieces") == {"cleared": True, "backup_id": BACKUP_ID}
    disk_now = await _stored(engine)
    assert disk_now["pieces"] == {}
    assert disk_now["lights"]["light.a"]["run"]["pts"] == [H.piece_point(sofa, p) for p in _RUN["pts"]]
    assert "piece" not in disk_now["lights"]["light.a"]["run"] and disk_now["lights"]["light.b"] == {"run": _LOOP}


async def test_saved_through_house3d_edit_and_read_back(database, tmp_path):
    engine = _engine(database, tmp_path)
    out = await _edit(engine, lights={"light.deck_string": {"kind": "string", "run": _STRING}})
    assert "error" not in out, out
    on_disk = await _stored(engine)
    assert on_disk["lights"]["light.deck_string"] == {"kind": "string", "run": _STRING}
