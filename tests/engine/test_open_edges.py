# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Open edges: rooms with no wall between them (a loft, one big open space).

An open edge, or no barrier at all, already lets signal through: the solver
and the coverage map add up the attenuation of the barriers a ray crosses
and nothing else. What was missing was the tool, and one rule:

  store   _norm_barrier: an open wall saved from now on is 0 dB. One stored
          at 6 dB by an old path stays until it is saved again (the owner,
          2026-11-02: no heal at startup); the railing stamp doesn't save it.
          A rewritten barrier keeps its place in the list (the first barrier
          wins an overlap in the 3D house).
  stamp   async_stamp_barrier_rails: only the rail key, on the stored record
  tool    Mapping → Edit → Signal walls: "Open edge: tap a room edge" writes
          an Open (0 dB) barrier along the stretch shared with the room next
          door, or the whole edge with no neighbour, rail "none"; a shared edge
          is marked once; a signal wall there is replaced only on a confirm;
          "Open all edges" does a room and "Remove open edges" takes it back
          (tests/js/open_edges.mjs)
  help    the barrier help and the Live Aboard editor say so, in four languages
"""

from __future__ import annotations

import asyncio
import copy
import json
from unittest.mock import AsyncMock, MagicMock
from padspan_engine.fabric_store import FabricStore


def _fabric(barriers: list[dict]) -> FabricStore:
    fab = FabricStore.__new__(FabricStore)
    fab.engine = MagicMock()
    fab.store = AsyncMock()
    fab.store.async_save = AsyncMock()
    fab.data = {"floors": {"main": {"rooms": {"Kitchen": {"type": "poly", "points_m": [[0, 0], [4, 0], [4, 3]]}}}},
                "rf_barriers_m": barriers, "history": [], "light_positions_m": {"light.a": {"x_m": 1, "y_m": 2}}}
    return fab


def _run(coro):
    return asyncio.run(coro)


def _bars() -> list[dict]:
    return [{"id": "edge", "name": "Gallery", "material": "open", "attenuation_dbm": 6, "floor_id": "upper",
             "points_m": [[0.1234, 4.5678], [20, 4]], "invert_state": False, "keep_me": {"a": 1}},
            {"id": "wall", "name": "Half wall", "material": "metal", "attenuation_dbm": 12, "floor_id": "upper",
             "points_m": [[5, 4], [8, 4]]},
            {"id": "chosen", "name": "Chosen", "material": "open", "attenuation_dbm": 0, "floor_id": "main",
             "points_m": [[0, 0], [1, 0]], "rail": "glass"}]


def test_a_rewritten_barrier_keeps_its_place_and_a_new_one_goes_last():
    """The first barrier wins an overlap in the 3D house (applyBarriers), so
    saving one must not move it: a railing click once put a wall in a railing."""
    fab = _fabric(_bars())
    _run(fab.async_spatial_update(set_barriers=[{**_bars()[0], "rail": "none"}]))
    assert [b["id"] for b in fab.data["rf_barriers_m"]] == ["edge", "wall", "chosen"]
    assert fab.data["rf_barriers_m"][0]["rail"] == "none"
    _run(fab.async_spatial_update(set_barriers=[{"id": "new", "name": "New", "material": "brick", "points_m": [[0, 0], [1, 1]]}]))
    assert [b["id"] for b in fab.data["rf_barriers_m"]] == ["edge", "wall", "chosen", "new"]
    # A file that somehow holds an id twice ends with it once, where it first stood.
    fab2 = _fabric([*_bars(), copy.deepcopy(_bars()[0])])
    _run(fab2.async_spatial_update(set_barriers=[_bars()[0]]))
    assert [b["id"] for b in fab2.data["rf_barriers_m"]] == ["edge", "wall", "chosen"]


def test_the_stamp_writes_only_the_rail_key_where_the_barrier_stands():
    before = _bars()
    fab = _fabric(_bars())
    others = copy.deepcopy({k: v for k, v in fab.data.items() if k not in ("rf_barriers_m", "history")})
    counts = _run(fab.async_stamp_barrier_rails({"edge": "glass", "wall": "none", "chosen": "none", "gone": "glass"}))
    assert counts == {"glass": 1, "none": 0}
    after = fab.data["rf_barriers_m"]
    assert [b["id"] for b in after] == ["edge", "wall", "chosen"]
    assert after[0].pop("rail") == "glass"
    # Byte for byte: corners, 6 dB, floor, name and keys this version doesn't know.
    assert json.dumps(after) == json.dumps(before[:2] + [before[2]])
    assert fab.data["rf_barriers_m"][2]["rail"] == "glass", "a word already there stays"
    assert {k: v for k, v in fab.data.items() if k not in ("rf_barriers_m", "history")} == others
    assert fab.store.async_save.await_count == 1
    assert [h["op"] for h in fab.data["history"]] == ["barrier_rails_stamp"]


def test_the_stamp_with_nothing_to_do_does_not_save():
    fab = _fabric(_bars())
    assert _run(fab.async_stamp_barrier_rails({"chosen": "none", "wall": "glass"})) == {"glass": 0, "none": 0}
    assert fab.store.async_save.await_count == 0 and fab.data["history"] == []


def _bar(**kw):
    return {"name": "Open edge — Loft", "floor_id": "upper", "points_m": [[0, 0], [4, 0]], **kw}


def test_an_open_barrier_saved_at_6_db_reads_as_open():
    out = FabricStore._norm_barrier(_bar(material="open", attenuation_dbm=6))
    assert out["attenuation_dbm"] == 0.0


def test_an_open_barrier_with_no_attenuation_reads_as_open():
    out = FabricStore._norm_barrier(_bar(material="open"))
    assert out["attenuation_dbm"] == 0.0
    assert FabricStore._norm_barrier(_bar(material="Open "))["attenuation_dbm"] == 0.0


def test_other_materials_keep_their_attenuation():
    assert FabricStore._norm_barrier(_bar(material="metal", attenuation_dbm=12))["attenuation_dbm"] == 12
    assert FabricStore._norm_barrier(_bar(material="custom", attenuation_dbm=3))["attenuation_dbm"] == 3
    assert "attenuation_dbm" not in FabricStore._norm_barrier(_bar(material="brick"))


def test_the_tool_s_rail_and_points_survive_the_store():
    """The per-edge rail key is kept as written (none until one is chosen);
    the edge's own vertices are stored as they came, on the floor given."""
    out = FabricStore._norm_barrier(_bar(material="open", attenuation_dbm=0, rail="none"))
    assert out["rail"] == "none"
    assert out["points_m"] == [[0.0, 0.0], [4.0, 0.0]]
    assert out["floor_id"] == "upper"
