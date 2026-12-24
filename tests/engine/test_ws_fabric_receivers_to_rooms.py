# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The command receivers_to_rooms, "Put my receivers in their rooms", in the engine (ws_fabric.py), and its rules:
plan_rooms_m, the pure function receivers_to_rooms, and _same_spot.

The command's handler is the function receivers_to_rooms_command, because the pure rule holds the name
receivers_to_rooms in the same module.

Three cases are ports of the cases of the same names in tests/test_ai_wizard_rooms.py. A legacy case replaced the
module's `_auto_backup` and `ws_radios.live_radios`. A port reads the backup requests that the engine sent the
bridge, and replaces `ws_radios.live_radios` the same way. The legacy house had a maps store with no `data`, so the
redraw of the plans' pins failed there and was quiet. The engine's house has the real maps store, so the redraw
runs, and the first port holds what it writes. The last line of the first legacy case, the report's rule for the
three event names, stays in the legacy file, because the bridge holds that rule.

test_a_room_traced_on_two_floors_plans_is_split_and_never_picked_blind holds the assertion of plan_rooms_m in the
third legacy case, on the engine's real model store. test_both_writers_of_receiver_metres_redraw_the_plans is the
port of the case of that name in tests/test_redraw_plan_pins.py. Each other case is new.
"""
from __future__ import annotations

import copy
import inspect

from padspan_engine import fabric_truth, ws_radios
from padspan_engine.const import DATA_FABRIC, DATA_MODEL, DATA_SETTINGS, DOMAIN, FABRIC_STORE_KEY, NOT_LOADED_MESSAGE
from padspan_engine.plan_geom import inside
from padspan_engine.ws_fabric import _same_spot, plan_rooms_m, receivers_to_rooms

from tests.engine.ws_fabric_commands import (RECEIVERS_TO_ROOMS, backups, call, counting, fabric, house,  # noqa: F401
                                             maps, model, no_backup, opened)

_T = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0, "scale_y_m": 8.0, "rotation_rad": 0.0,
      "shear_rad": 0.0, "reference_measurements": [{"distance_m": 10.0}]}
_SQ = {"type": "poly", "points": [[0.1, 0.1], [0.4, 0.1], [0.4, 0.4], [0.1, 0.4]]}
_DEN_M = {"type": "poly", "points_m": [[0, 0], [4, 0], [4, 3], [0, 3]]}
_BACKUP_FAILED = "The safety backup couldn't be made, so no receiver was moved."


def _plan(mid: str, floor_id: str, rooms: dict) -> dict:
    return {"id": mid, "floor_id": floor_id, "name": mid, "image": {"width": 1000, "height": 800},
            "room_bounds": copy.deepcopy(rooms), "receivers": []}


def _sq(x0: float, y0: float, x1: float, y1: float) -> dict:
    return {"points_m": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "floor_id": "main"}


def _live(monkeypatch, sources: list[str]) -> list[str]:
    """The live receivers of a case, as the legacy cases gave them: ws_radios.live_radios replaced."""
    monkeypatch.setattr(ws_radios, "live_radios", lambda _engine: [{"source": s} for s in sources])
    return sources


def _settings(engine) -> dict:
    return engine.data[DOMAIN][DATA_SETTINGS].data


# ═══ plan_rooms_m ═════════════════════════════════════════════════════════════

async def test_a_room_traced_on_two_floors_plans_is_split_and_never_picked_blind(house) -> None:
    """The assertion of plan_rooms_m in tests/test_ai_wizard_rooms.py's case of a room on two floors' plans: the room
    is in neither the rooms nor the waiting rooms, and its outline of each floor is kept."""
    mdl = model(house)
    plans = [_plan("main_plan", "main", {"Office": _SQ}), _plan("upper_plan", "upper", {"Office": _SQ})]
    mdl.data["map_transforms"] = {"main_plan": dict(_T), "upper_plan": {**_T, "floor_id": "upper"}}
    rooms, waiting, split = plan_rooms_m(plans, mdl)
    assert "Office" not in rooms and set(split["Office"]) == {"main", "upper"} and not waiting
    assert split["Office"]["upper"]["floor_id"] == "upper"


async def test_a_room_on_a_plan_with_a_scale_is_in_metres_on_its_plans_floor(house) -> None:
    """New: the outline is the arithmetic of the map's placement, on the plan's floor, and nothing is written."""
    mdl = model(house)
    plan = _plan("p1", "ground", {"Den": _SQ})
    mdl.data["map_transforms"] = {"p1": dict(_T)}
    rooms, waiting, split = plan_rooms_m([plan], mdl)
    expected = fabric_truth.recompute_room_from_map(plan, "Den", mdl)
    assert rooms == {"Den": {**expected, "floor_id": "ground"}} and waiting == {} and split == {}
    assert mdl.room_geometry_m() == {}


async def test_a_room_on_a_plan_with_no_scale_is_waiting_for_that_plan(house) -> None:
    """New: a room traced only on a plan with no readable placement waits for that plan's scale. A room that a plan
    with a scale also traces is not waiting."""
    mdl = model(house)
    plans = [_plan("noscale", "main", {"Attic": _SQ, "Den": _SQ}), _plan("p1", "main", {"Den": _SQ}),
             {"name": "no id", "room_bounds": {"Hall": _SQ}}, "not a plan"]
    mdl.data["map_transforms"] = {"p1": dict(_T)}
    rooms, waiting, split = plan_rooms_m(plans, mdl)
    assert set(rooms) == {"Den"} and waiting == {"Attic": "noscale"} and split == {}


# ═══ the pure receivers_to_rooms ══════════════════════════════════════════════

def test_each_receiver_is_placed_inside_its_room_or_skipped_with_its_reason() -> None:
    """New: each live receiver in sorted order, the reasons placed_already, no_area, no_scale (with its plan),
    no_outline and two_plans, and a placed one inside its outline at the default height, on its outline's floor."""
    rooms = {"Den": {**_sq(0, 0, 4, 3), "floor_id": "upper"}, "Flat": {"points_m": [[0, 0], [1, 1]]}}
    scanners = {"r_new": {"room": "Den"}, "r_held": {"room": "Den"}, "r_none": {}, "r_wait": {"room": "Attic"},
                "r_flat": {"room": "Flat"}, "r_split": {"room": "Office"}, "r_other": "not a record"}
    split = {"Office": {"main": _sq(0, 0, 2, 2), "upper": _sq(5, 5, 7, 7)}}
    live = {"r_new", "r_held", "r_none", "r_wait", "r_flat", "r_split", "r_other", "r_unknown"}
    out, skipped = receivers_to_rooms(scanners, rooms, {"r_held"}, live, {"Attic": "plan_9"}, split, {})
    assert list(out) == ["r_new"]
    p = out["r_new"]
    assert inside(p["x_m"], p["y_m"], rooms["Den"]["points_m"])
    assert (p["z_m"], p["floor_id"], p["map_id"]) == (2.4, "upper", None)
    assert skipped == [{"source": "r_flat", "why": "no_outline"}, {"source": "r_held", "why": "placed_already"},
                       {"source": "r_none", "why": "no_area"}, {"source": "r_other", "why": "no_area"},
                       {"source": "r_split", "why": "two_plans"}, {"source": "r_unknown", "why": "no_area"},
                       {"source": "r_wait", "why": "no_scale", "map_id": "plan_9"}]


def test_a_room_on_two_floors_goes_by_its_areas_floor() -> None:
    """New: a room in the split list goes by the floor of its Home Assistant area. A room of the house is never
    split."""
    split = {"Office": {"main": _sq(0, 0, 2, 2), "upper": {**_sq(5, 5, 7, 7), "floor_id": "upper"}}}
    out, skipped = receivers_to_rooms({"r1": {"room": "Office"}}, {}, set(), {"r1"}, None, split, {"Office": "upper"})
    assert skipped == [] and out["r1"]["floor_id"] == "upper" and 5 <= out["r1"]["x_m"] <= 7
    house_room = {"Office": _sq(10, 10, 12, 12)}
    out, _ = receivers_to_rooms({"r1": {"room": "Office"}}, house_room, set(), {"r1"}, None, split, {"Office": "upper"})
    assert 10 <= out["r1"]["x_m"] <= 12 and out["r1"]["floor_id"] == "main"


# ═══ _same_spot ═══════════════════════════════════════════════════════════════

def test_a_receiver_is_where_the_press_put_it_only_to_the_millimetre_and_on_its_floor() -> None:
    """New: x, y and the height within a millimetre, and the same floor. No position is no match."""
    was = [1.0, 2.0, 2.4, "main"]
    assert _same_spot({"x_m": 1.0004, "y_m": 2.0, "z_m": 2.4, "floor_id": "main"}, was)
    assert not _same_spot({"x_m": 1.002, "y_m": 2.0, "z_m": 2.4, "floor_id": "main"}, was)
    assert not _same_spot({"x_m": 1.0, "y_m": 2.0, "z_m": 1.1, "floor_id": "main"}, was)
    assert not _same_spot({"x_m": 1.0, "y_m": 2.0, "z_m": 2.4, "floor_id": "upper"}, was)
    assert not _same_spot({}, was) and not _same_spot(None, was)


# ═══ the two writers of a receiver's metres ═══════════════════════════════════

def test_both_writers_of_receiver_metres_redraw_the_plans() -> None:
    """Port of tests/test_redraw_plan_pins.py::test_both_writers_of_receiver_metres_redraw_the_plans: the receiver's
    own save and "Put my receivers in their rooms" are the engine's handlers."""
    from padspan_engine import ws_fabric as engine_fabric
    for fn in (engine_fabric.fabric_scanner_position_set, engine_fabric.receivers_to_rooms_command):
        assert "await _redraw_plan_pins(engine, mdl)" in inspect.getsource(fn), fn.__name__


# ═══ the command ══════════════════════════════════════════════════════════════

async def test_receivers_go_into_their_rooms_never_move_one_placed_and_undo_in_one_step(house, monkeypatch) -> None:
    """Port of the case of this name in tests/test_ai_wizard_rooms.py. Owner, 2026-11-12, "Put my receivers in their
    rooms", and the review after it: no AI; only live receivers (the one rule, ws_radios.live_radios), never another
    device the model keeps with an area; each into a point inside its room, through a backup and the one spatial
    writer; one already placed (in metres, or on a plan by `source` or the older `id`) never moved; what it
    couldn't, and why; what it placed kept in the settings so the Undo survives a reload; Undo backs up first and
    takes back only those still exactly where it put them (x, y, height and floor).

    The legacy case made its rooms with the Setup Wizard's read and its commit. The command reads a room's outline
    alone, so this case gives the fabric one outlined room."""
    mdl, fab = model(house), fabric(house)
    await fab.async_correct_room("main", "Den", copy.deepcopy(_DEN_M))
    rooms = mdl.room_geometry_m()
    room = sorted(rooms)[0]
    counts = counting(house)
    live = _live(monkeypatch, ["new", "held", "onplan", "oldplan", "elsewhere", "noarea"])
    await fab.async_spatial_update(set_scanners={"held": {"x_m": 1.0, "y_m": 1.0, "z_m": 2.0, "floor_id": "main"}}, op="test")
    plan = _plan("g1", "main", {})
    plan["receivers"] = [{"source": "onplan", "x": 0.5, "y": 0.5}, {"id": "oldplan", "x": 0.4, "y": 0.4}]   # an older record: `id` only
    maps(house).data["maps"] = [plan]
    mdl.data["map_transforms"] = {"g1": {**_T, "floor_id": "main"}}
    mdl.data["scanners"] = {s: {"room": room, "floor_id": "main"} for s in ("new", "held", "onplan", "oldplan", "esphome-plug")}
    mdl.data["scanners"]["elsewhere"] = {"room": "Nowhere", "floor_id": "main"}
    got = await call(house, RECEIVERS_TO_ROOMS)
    assert [p["source"] for p in got["placed"]] == ["new"] and got["placed"][0]["room"] == room       # not the plug: it isn't a live radio
    assert inside(got["placed"][0]["x_m"], got["placed"][0]["y_m"], rooms[room]["points_m"])
    assert {s["source"]: s["why"] for s in got["skipped"]} == {"held": "placed_already", "onplan": "placed_already", "oldplan": "placed_already",
                                                               "elsewhere": "no_outline", "noarea": "no_area"}
    pos = mdl.scanner_positions_m()
    assert pos["held"]["x_m"] == 1.0 and "onplan" not in pos and "esphome-plug" not in pos and pos["new"]["floor_id"] == rooms[room].get("floor_id")
    assert backups(house) and backups(house)[0]["store_keys"] == [FABRIC_STORE_KEY]
    # The redraw of the plans' pins, which the legacy house could not run: each receiver with metres has a pin now.
    assert {rx.get("source") or rx.get("id") for rx in maps(house).get_map("g1")["receivers"]} == {"onplan", "oldplan", "held", "new"}
    kept = _settings(house)["ai_map_wizard"]["receivers_placed"]
    assert list(kept) == ["new"] and kept["new"][2] == 2.4                       # kept in the settings: a reload keeps the Undo
    assert counts.get("setup_receivers_rooms:pressed") == 1 and counts.get("setup_receivers_placed:1") == 1
    assert (await call(house, RECEIVERS_TO_ROOMS))["placed"] == [] and len(backups(house)) == 1     # nothing left: nothing moved, no backup
    # Review 2026-11-12: Setup's count and reasons are this rule's, by a dry run that writes nothing.
    dry = await call(house, RECEIVERS_TO_ROOMS, dry_run=True)
    assert dry["ready"] == [] and dry["undo"] == 1 and {s["why"] for s in dry["skipped"]} == {"placed_already", "no_outline", "no_area"}
    assert len(backups(house)) == 1
    live.append("later")
    mdl.data["scanners"]["later"] = {"room": room, "floor_id": "main"}
    assert [r["source"] for r in (await call(house, RECEIVERS_TO_ROOMS, dry_run=True))["ready"]] == ["later"]
    assert [p["source"] for p in (await call(house, RECEIVERS_TO_ROOMS))["placed"]] == ["later"]
    assert list(_settings(house)["ai_map_wizard"]["receivers_placed"]) == ["later"]     # the Undo is the last press's
    _settings(house)["ai_map_wizard"]["receivers_placed"] = kept                        # (the undo below runs on the first press's)
    # Undo: one placed by the press but raised since is left; the one untouched goes; a backup first.
    await fab.async_spatial_update(set_scanners={"new2": {**pos["new"], "z_m": 2.4}}, op="test")
    _settings(house)["ai_map_wizard"]["receivers_placed"] = {**kept, "new2": [pos["new"]["x_m"], pos["new"]["y_m"], 2.4, pos["new"]["floor_id"]]}
    await fab.async_spatial_update(set_scanners={"new2": {**pos["new"], "z_m": 1.1}}, op="test")        # its height set since
    out = await call(house, RECEIVERS_TO_ROOMS, undo=True)
    assert out["undone"] == ["new"] and out["left"] == ["new2"] and "new" not in mdl.scanner_positions_m() and "new2" in mdl.scanner_positions_m()
    assert len(backups(house)) == 3 and "receivers_placed" not in _settings(house)["ai_map_wizard"]
    assert counts.get("setup_receivers_rooms:undone") == 1


async def test_rooms_drawn_on_a_plan_count_for_the_receivers_button(house, monkeypatch) -> None:
    """Port of the case of this name in tests/test_ai_wizard_rooms.py. Review 2026-11-13, break 5: a room drawn by
    hand reached the house only through the Setup Wizard's "Put it on the map", after the receivers step, so "Put my
    receivers in their rooms" said "no outline". Now a room drawn on a plan with a scale counts as soon as it is
    drawn (in metres by the arithmetic "Put it on the map" previews), and no room is written to the house; a room
    drawn only on a plan with no scale says so, with that plan, so the panel offers its scale."""
    mdl = model(house)
    plan = _plan("p1", "main", {"Den": _SQ})
    maps(house).data["maps"] = [plan, {"id": "noscale", "name": "Attic plan", "floor_id": "main", "receivers": [],
                                       "room_bounds": {"Attic": {"type": "poly", "points": [[0.1, 0.1], [0.5, 0.1], [0.5, 0.5]]}}}]
    mdl.data["map_transforms"] = {"p1": dict(_T)}
    assert fabric_truth.placement_is_readable(mdl.map_transform("p1") or {})
    _live(monkeypatch, ["den1", "attic1"])
    mdl.data["scanners"] = {"den1": {"room": "Den", "floor_id": "main"}, "attic1": {"room": "Attic", "floor_id": "main"}}
    assert "Den" not in mdl.room_geometry_m()
    dry = await call(house, RECEIVERS_TO_ROOMS, dry_run=True)
    assert [r["source"] for r in dry["ready"]] == ["den1"]
    assert dry["skipped"] == [{"source": "attic1", "why": "no_scale", "map_id": "noscale"}]
    den = fabric_truth.recompute_room_from_map(plan, "Den", mdl)
    got = await call(house, RECEIVERS_TO_ROOMS)
    assert [p["source"] for p in got["placed"]] == ["den1"] and inside(got["placed"][0]["x_m"], got["placed"][0]["y_m"], den["points_m"])
    assert "Den" not in mdl.room_geometry_m() and mdl.scanner_positions_m()["den1"]["floor_id"] == "main"   # the room itself stays on the plan


async def test_a_room_traced_on_two_floors_plans_goes_by_its_areas_floor_or_is_skipped(house, monkeypatch) -> None:
    """Port of the case of this name in tests/test_ai_wizard_rooms.py. Review 2026-11-11: two plans tracing one room
    name, the room not on the house: the LAST plan's was taken, so a receiver could land on the wrong floor. Now the
    plan on the floor of the receiver's Home Assistant area; when that can't be told (no floor, or none of the plans
    is on it), skipped with its reason, never guessed. The legacy case replaced Home Assistant's area registry, and
    this case gives the engine the areas that the bridge sends."""
    mdl = model(house)
    maps(house).data["maps"] = [_plan("main_plan", "main", {"Office": _SQ}), _plan("upper_plan", "upper", {"Office": _SQ})]
    mdl.data["map_transforms"] = {"main_plan": dict(_T), "upper_plan": {**_T, "floor_id": "upper"}}
    _live(monkeypatch, ["r1"])
    mdl.data["scanners"] = {"r1": {"room": "Office", "floor_id": "main"}}
    for floor in (None, "basement"):                          # no floor on the area, or none of the plans on it: skipped
        house.areas.replace([{"id": "office", "name": "Office", "floor_id": floor}])
        dry = await call(house, RECEIVERS_TO_ROOMS, dry_run=True)
        assert dry["ready"] == [] and dry["skipped"] == [{"source": "r1", "why": "two_plans"}], floor
    house.areas.replace([{"id": "office", "name": "Office", "floor_id": "upper"}])
    got = await call(house, RECEIVERS_TO_ROOMS)
    assert [p["source"] for p in got["placed"]] == ["r1"] and mdl.scanner_positions_m()["r1"]["floor_id"] == "upper"


async def test_the_command_refuses_while_the_model_or_the_fabric_is_missing(house) -> None:
    """New: each of the two stores, for a press, a dry run and an Undo."""
    for key in (DATA_MODEL, DATA_FABRIC):
        held = house.data[DOMAIN].pop(key)
        for msg in ({}, {"dry_run": True}, {"undo": True}):
            assert await call(house, RECEIVERS_TO_ROOMS, **msg) == {"error": "no_model", "message": NOT_LOADED_MESSAGE}, (key, msg)
        house.data[DOMAIN][key] = held


async def _one_receiver_in_the_den(house, monkeypatch) -> None:
    await fabric(house).async_correct_room("main", "Den", copy.deepcopy(_DEN_M))
    _live(monkeypatch, ["r1"])
    model(house).data["scanners"] = {"r1": {"room": "Den", "floor_id": "main"}}


async def test_a_press_with_no_backup_moves_no_receiver(house, monkeypatch) -> None:
    """New: the bridge makes no backup, so the press is refused, and nothing is written or counted."""
    await _one_receiver_in_the_den(house, monkeypatch)
    counts = counting(house)
    no_backup(house)
    assert await call(house, RECEIVERS_TO_ROOMS) == {"error": "backup_failed", "message": _BACKUP_FAILED}
    assert model(house).scanner_positions_m() == {} and "receivers_placed" not in (_settings(house).get("ai_map_wizard") or {})
    assert dict(counts) == {}


async def test_an_undo_with_no_backup_takes_no_receiver_back(house, monkeypatch) -> None:
    """New: the Undo is refused, the receiver stays where the press put it, and the record of the press stays."""
    await _one_receiver_in_the_den(house, monkeypatch)
    assert [p["source"] for p in (await call(house, RECEIVERS_TO_ROOMS))["placed"]] == ["r1"]
    kept = copy.deepcopy(_settings(house)["ai_map_wizard"]["receivers_placed"])
    counts = counting(house)
    no_backup(house)
    assert await call(house, RECEIVERS_TO_ROOMS, undo=True) == {"error": "backup_failed", "message": _BACKUP_FAILED}
    assert "r1" in model(house).scanner_positions_m() and _settings(house)["ai_map_wizard"]["receivers_placed"] == kept
    assert dict(counts) == {}


async def test_an_undo_with_nothing_to_take_back_takes_no_backup(house, monkeypatch) -> None:
    """New: no press before it, so the Undo moves nothing and asks for no backup. It is counted."""
    await _one_receiver_in_the_den(house, monkeypatch)
    counts = counting(house)
    assert await call(house, RECEIVERS_TO_ROOMS, undo=True) == {"ok": True, "undone": [], "left": []}
    assert backups(house) == [] and dict(counts) == {"setup_receivers_rooms:undone": 1}


async def test_a_dry_run_writes_nothing_and_counts_nothing(house, monkeypatch) -> None:
    """New: the dry run names the receiver with its room, and it takes no backup, moves nothing and counts nothing."""
    await _one_receiver_in_the_den(house, monkeypatch)
    counts = counting(house)
    assert await call(house, RECEIVERS_TO_ROOMS, dry_run=True) == {"ok": True, "ready": [{"source": "r1", "room": "Den"}],
                                                                  "skipped": [], "undo": 0}
    assert backups(house) == [] and model(house).scanner_positions_m() == {} and dict(counts) == {}
    assert "receivers_placed" not in (_settings(house).get("ai_map_wizard") or {})


async def test_a_press_counts_the_band_of_the_receivers_that_it_placed(house, monkeypatch) -> None:
    """New: two receivers placed count in the band 2_3, and a press that places none counts in the band 0 and
    takes no backup."""
    await fabric(house).async_correct_room("main", "Den", copy.deepcopy(_DEN_M))
    _live(monkeypatch, ["r1", "r2"])
    model(house).data["scanners"] = {s: {"room": "Den", "floor_id": "main"} for s in ("r1", "r2")}
    counts = counting(house)
    assert len((await call(house, RECEIVERS_TO_ROOMS))["placed"]) == 2
    assert dict(counts) == {"setup_receivers_rooms:pressed": 1, "setup_receivers_placed:2_3": 1}
    assert (await call(house, RECEIVERS_TO_ROOMS))["placed"] == [] and len(backups(house)) == 1
    assert dict(counts) == {"setup_receivers_rooms:pressed": 2, "setup_receivers_placed:2_3": 1, "setup_receivers_placed:0": 1}
