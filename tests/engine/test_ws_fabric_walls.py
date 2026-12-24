# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Signal walls and open edges: the commands fabric_rf_barrier_set, fabric_rf_barrier_remove,
fabric_rf_barrier_rails_stamp and fabric_open_edges_apply in the engine (ws_fabric.py).

The first two cases are the legacy cases of tests/test_open_edges.py that ran a handler. A legacy case put its walls
straight into a fake fabric store's data, and its port puts the same walls into the real fabric store's data on the
engine's database. A legacy case counted each call of the module's `_bump`, and its port reads the engine's counts of
the usage report with the report on (ws_fabric_commands.counting). A legacy case counted the fake store's saves, and
its port counts the saves of the fabric store's key.

The cases of fabric_rf_barrier_set and fabric_rf_barrier_remove are new. No legacy case ran those two handlers for a
rule of their own: tests/test_door_window_barriers.py and tests/test_rooms_editor_walls.py read the panel's text.
"""
from __future__ import annotations

import copy

from padspan_engine.const import DATA_FABRIC, DATA_MODEL, DOMAIN, FABRIC_STORE_KEY, NOT_LOADED_MESSAGE

from tests.engine.ws_fabric_commands import (BARRIER_REMOVE, BARRIER_SET, OPEN_EDGES, RAILS_STAMP, call,  # noqa: F401
                                             counting, fabric, house, model, opened, saves)


def _bars() -> list[dict]:
    return [{"id": "edge", "name": "Gallery", "material": "open", "attenuation_dbm": 6, "floor_id": "upper",
             "points_m": [[0.1234, 4.5678], [20, 4]], "invert_state": False, "keep_me": {"a": 1}},
            {"id": "wall", "name": "Half wall", "material": "metal", "attenuation_dbm": 12, "floor_id": "upper",
             "points_m": [[5, 4], [8, 4]]},
            {"id": "chosen", "name": "Chosen", "material": "open", "attenuation_dbm": 0, "floor_id": "main",
             "points_m": [[0, 0], [1, 0]], "rail": "glass"}]


# ═══ tests/test_open_edges.py ═════════════════════════════════════════════════

async def test_the_stamp_command_counts_words_never_walls(house) -> None:
    """Port of tests/test_open_edges.py::test_the_stamp_command_counts_words_never_walls."""
    fabric(house).data["rf_barriers_m"] = _bars()
    counts = counting(house)
    result = await call(house, RAILS_STAMP, rails={"edge": "none"})
    assert counts == {"rail_stamped:none": 1}
    assert result == {"ok": True, "stamped": {"glass": 0, "none": 1}}


async def test_the_tool_s_write_is_one_save_all_or_nothing(house, monkeypatch) -> None:
    """Port of tests/test_open_edges.py::test_the_tool_s_write_is_one_save_all_or_nothing."""
    fab = fabric(house)
    fab.data["rf_barriers_m"] = _bars()
    counts = counting(house)
    saved = saves(monkeypatch)
    before = copy.deepcopy(fab.data["rf_barriers_m"])
    # One piece that can't be stored: nothing is written, and it says so.
    result = await call(house, OPEN_EDGES, action="replaced", remove_barrier_ids=["wall"],
                        set_barriers=[{"name": "Open edge — Kitchen", "material": "open", "points_m": [[0, 0], [1, 1]]},
                                      {"name": "No points", "material": "brick", "points_m": []}])
    assert result["error"] == "invalid" and fab.data["rf_barriers_m"] == before
    assert saved.count(FABRIC_STORE_KEY) == 0 and counts == {}
    # Shortened wall, its new piece, the open edge, a wall gone: one save, one count.
    result = await call(house, OPEN_EDGES, action="replaced", remove_barrier_ids=["chosen"],
                        set_barriers=[{**before[1], "points_m": [[5, 4], [6, 4]]},
                                      {"name": "Half wall (2)", "material": "metal", "attenuation_dbm": 12,
                                       "floor_id": "upper", "points_m": [[7, 4], [8, 4]]},
                                      {"name": "Open edge — Kitchen", "material": "open", "attenuation_dbm": 0,
                                       "rail": "none", "floor_id": "upper", "points_m": [[6, 4], [7, 4]]}])
    assert saved.count(FABRIC_STORE_KEY) == 1 and counts == {"open_edge:replaced": 1}
    after = fab.data["rf_barriers_m"]
    assert [b["name"] for b in after] == ["Gallery", "Half wall", "Half wall (2)", "Open edge — Kitchen"]
    assert after[1]["id"] == "wall" and after[1]["points_m"] == [[5.0, 4.0], [6.0, 4.0]] and after[1]["attenuation_dbm"] == 12
    assert result["barriers"][-1]["id"] == after[3]["id"]


# ═══ new: what the engine's handlers add ══════════════════════════════════════

async def test_a_new_wall_gets_an_id_and_the_default_floor_and_is_counted(house) -> None:
    """New: a wall with no id is new, and the reply carries the stored entry with the id that it got."""
    counts = counting(house)
    result = await call(house, BARRIER_SET, barrier={"name": "Brick wall", "material": "brick",
                                                     "points_m": [[0, 0], [3, 0]]})
    assert result["ok"] is True
    stored = result["barrier"]
    assert stored["id"] and stored["floor_id"] == "main" and stored["points_m"] == [[0.0, 0.0], [3.0, 0.0]]
    assert [b["id"] for b in model(house).rf_barriers_m()] == [stored["id"]]
    assert counts == {"wall_placed": 1}


async def test_a_wall_with_no_name_or_no_usable_points_is_refused(house) -> None:
    """New: the handler's two sentences, and nothing is stored or counted."""
    counts = counting(house)
    assert await call(house, BARRIER_SET, barrier={"points_m": [[0, 0], [3, 0]]}) == {
        "error": "invalid", "message": "A signal wall needs a name."}
    assert await call(house, BARRIER_SET, barrier={"name": "Wall", "points_m": [[0, 0]]}) == {
        "error": "invalid", "message": "A wall needs a name of at most 200 characters and 2 to 1,000 points"}
    assert model(house).rf_barriers_m() == [] and counts == {}


async def test_a_wall_is_removed_by_its_id_and_counted(house) -> None:
    """New: the wall goes, the other stays, and the removal is counted."""
    fabric(house).data["rf_barriers_m"] = _bars()
    counts = counting(house)
    assert await call(house, BARRIER_REMOVE, barrier_id=" wall ") == {"ok": True}
    assert [b["id"] for b in model(house).rf_barriers_m()] == ["edge", "chosen"]
    assert counts == {"wall_removed": 1}


async def test_a_removal_with_no_id_is_refused(house) -> None:
    """New: the handler's own sentence, and nothing is removed or counted."""
    fabric(house).data["rf_barriers_m"] = _bars()
    counts = counting(house)
    assert await call(house, BARRIER_REMOVE, barrier_id="  ") == {"error": "invalid",
                                                                   "message": "Pick a signal wall first."}
    assert len(model(house).rf_barriers_m()) == 3 and counts == {}


async def test_each_command_refuses_while_its_store_is_missing(house) -> None:
    """New: the legacy refusals no_model and no_fabric."""
    house.data[DOMAIN].pop(DATA_FABRIC)
    assert await call(house, RAILS_STAMP, rails={"edge": "none"}) == {"error": "no_fabric",
                                                                       "message": NOT_LOADED_MESSAGE}
    assert await call(house, OPEN_EDGES, action="tap", set_barriers=[], remove_barrier_ids=[]) == {
        "error": "no_fabric", "message": NOT_LOADED_MESSAGE}
    house.data[DOMAIN].pop(DATA_MODEL)
    assert await call(house, BARRIER_SET, barrier={"name": "Wall", "points_m": [[0, 0], [3, 0]]}) == {
        "error": "no_model", "message": NOT_LOADED_MESSAGE}
    assert await call(house, BARRIER_REMOVE, barrier_id="wall") == {"error": "no_model",
                                                                     "message": NOT_LOADED_MESSAGE}
