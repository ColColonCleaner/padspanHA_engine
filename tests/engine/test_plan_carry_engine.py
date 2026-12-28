# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Carry-along in the engine (plan_carry.py): what was placed on a floor plan, moved with it when the plan is.

The cases came from the legacy file tests/test_plan_carry.py, and two from tests/test_telemetry_optin_features.py. A
case here runs on the engine's database, with the stores that the engine's start makes: the model store, the fabric,
the maps store, the calibration store and the settings store, and the sub-zones' store where a case needs it. Each
command goes through `commands.run`, and a case asserts on the reply what the legacy case asserted on the connection.
The automatic backup is the engine's request to the bridge, and a case answers it. The usage report's count is the
engine's count (report.py).

The legacy house measured its plan "n1" with the bridge's command `ws_maps_scale_measure`. A case here gives "n1" the
same placement with the model store's own writer of a measured placement (`async_set_map_transform`), and it pins the
receiver and traces the room on "n1" with the maps store's own writer (`async_update_map`). The plans "n1" and "g1"
go into the maps store as the legacy harness put them there. The legacy harness's three plans of the floor
"basement" are left out, because no rule of carry-along reads a plan of another floor.

The last cases are new, and each docstring says so: the three commands with their field checks, the request for the
backup, and the start's call of `attach`. Held with the bridge, in the legacy file: the access rule and the
registration of the commands. The fit command of the maps is in tests/engine/test_ws_maps_fit_suggest.py.
"""
from __future__ import annotations

import copy
import json

import pytest

from padspan_engine import commands, start
from padspan_engine import plan_carry as C
from padspan_engine import subzones as SZ
from padspan_engine.command_registry import INVALID
from padspan_engine.const import (CALIBRATION_STORE_KEY, DATA_CALIBRATION, DATA_FABRIC, DATA_MAPS, DATA_MODEL, DATA_SETTINGS,
                                  DOMAIN, FABRIC_STORE_KEY, MAPS_STORE_KEY, MODEL_STORE_KEY)
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.receiver_beacons import RECEIVER_PIN_KIND
from padspan_engine.storage import db, stored

BACKUP_ID = "bk_1"
LIST, APPLY, DISMISS = "padspan_ha/plan_carry_list", "padspan_ha/plan_carry_apply", "padspan_ha/plan_carry_dismiss"

# The legacy harness's two plans of the main floor: "g1", measured at 10 m by 8 m, and "n1", never measured.
_G1 = {"id": "g1", "name": "Measured", "floor_id": "main", "image": {"filename": "other.png", "width": 640, "height": 480, "sha256": "gg"},
       "updated": "2026-11-09", "room_bounds": {}, "receivers": [], "beacons": [], "lights": [], "stack": {"z_level": 0, "ceiling_height_m": 2.4}}
_N1 = {"id": "n1", "name": "New plan", "floor_id": "main", "image": {"filename": "other.png", "width": 1000, "height": 800, "sha256": "nn"},
       "updated": "2026-11-09", "room_bounds": {}, "receivers": [], "beacons": [], "lights": [], "stack": {"z_level": 0, "ceiling_height_m": 2.4}}
_T_G1 = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0, "scale_y_m": 8.0, "rotation_rad": 0.0, "floor_id": "main"}
# The legacy measurement of "n1": half the picture's width is five metres, so the plan is 10 m by 8 m.
_MEASURED = {"scale_x_m": 10.0, "scale_y_m": 8.0, "floor_id": "main", "reference_measurements": [
    {"p1": [0.1, 0.5], "p2": [0.6, 0.5], "distance_m": 5.0, "px_per_meter": 100.0, "angle_deg": 0, "date": "2026-11-09", "source": "guided"}]}


@pytest.fixture
def opened():
    """Each database that a case opens, closed after the case."""
    held: list = []
    yield held
    stored.Store.waiting.clear()
    for connection in held:
        connection.close()


async def _house(opened: list, folder) -> tuple[Engine, object, object, object]:
    """The legacy file's house, on a new engine's database in `folder`. The bridge makes a backup for each request."""
    connection = db.open_database(folder / "data" / db.DATABASE_NAME)
    opened.append(connection)
    (folder / "config" / ".storage").mkdir(parents=True, exist_ok=True)
    engine = Engine(database=connection, data_dir=folder / "data", config_dir=folder / "config")
    started = await start.start(engine)
    assert started.failed == {}, started.failed
    held = engine.data[DOMAIN]
    mdl, ms, cal, fab = held[DATA_MODEL], held[DATA_MAPS], held[DATA_CALIBRATION], held[DATA_FABRIC]
    await held[DATA_SETTINGS].async_set(telemetry_enabled=True)
    engine.bridge.handler = lambda kind, data: messages.Result(ok=True, result=BACKUP_ID)
    ms.data["maps"] = [copy.deepcopy(_G1), copy.deepcopy(_N1)]
    await ms.store.async_save(ms.data)
    await mdl.async_set_map_transform("g1", dict(_T_G1), reanchor=True)
    await mdl.async_ensure_world_gauge(ms.data["maps"])
    await mdl.async_set_map_transform("n1", copy.deepcopy(_MEASURED))
    t = mdl.map_transform("n1")
    assert (t["scale_x_m"], t["scale_y_m"], t["origin_x_m"]) == (10.0, 8.0, 0.0)
    # On the plan: a room traced on it, a receiver pinned on it; in that room a light; elsewhere a light and a receiver.
    await ms.async_update_map("n1", room_bounds={"Kitchen": {"type": "poly", "points": [[0.1, 0.125], [0.5, 0.125], [0.5, 0.5], [0.1, 0.5]]}},
                              receivers=[{"id": "r1", "source": "AA:BB", "x": 0.2, "y": 0.25, "room": "Kitchen"}])
    await fab.async_correct_room("main", "Kitchen", {"type": "poly", "points_m": [[1, 1], [5, 1], [5, 4], [1, 4]]})
    await fab.async_correct_room("main", "Hall", {"type": "poly", "points_m": [[6, 1], [9, 1], [9, 7], [6, 7]]})
    await mdl.async_set_scanner_position_m("AA:BB", 2.0, 2.0, 2.2, "main")
    await mdl.async_set_scanner_position_m("CC:DD", 8.0, 6.0, 2.4, "main")            # not pinned on this plan
    await mdl.async_set_light_position_m("light.kitchen", 3.0, 3.0, "main", label="Kitchen light")
    await mdl.async_set_light_position_m("light.hall", 8.0, 2.0, "main")               # in a room not traced on this plan
    await mdl.async_set_rf_barrier_m({"name": "Kitchen north", "floor_id": "main", "points_m": [[1, 1], [5, 1]], "attenuation_dbm": 6})
    await mdl.async_set_rf_barrier_m({"name": "Hall wall", "floor_id": "main", "points_m": [[6, 1], [6, 7]], "attenuation_dbm": 6})
    await mdl.async_set_beacon_position_m("bk", 2.0, 3.5, "main", room="Kitchen", kind="tag", label="Fridge tag")
    await mdl.async_set_beacon_position_m("bh", 8.0, 5.0, "main", room="Hall")
    for pid, label, x, y, mid in (("cp_a", "Phone", 2.0, 3.0, "n1"), ("cp_b", "[auto] tag", 4.0, 2.0, "n1"), ("cp_c", "Phone", 7.0, 5.0, "other")):
        cal.data.setdefault("points", []).append({"id": pid, "label": label, "room": "Kitchen", "map_id": mid, "floor_id": "main",
                                                  "x_m": x, "y_m": y, "x_frac": x / 10, "y_frac": y / 8, "scanner_readings": {"AA:BB": -60},
                                                  "collected_at": "2026-01-01T00:00:00+00:00"})
    assert callable(getattr(mdl, "carry_more", None)), "the engine's start gave the model store the sub-zones' places"
    return engine, mdl, ms, cal


async def _move(mdl, ms, cal, **pose):
    res = await mdl.async_reanchor_map("n1", ms.get_map("n1"), cal, **pose)
    assert res.get("ok"), res
    return res


async def _run(engine: Engine, name: str, **data):
    """The command's result, as the legacy `_call` gave the result that the connection sent."""
    reply = await commands.run(engine, name, data)
    assert reply.ok, f"{reply.code}: {reply.error}"
    return reply.result


def _held_counts(engine: Engine) -> dict:
    """The usage report's counts of carry-along, as the legacy `_ours(h, "plan_carry:")` read them."""
    return {k[len("plan_carry:"):]: v for k, v in engine.counts.items() if k.startswith("plan_carry:")}


def _backups(engine: Engine) -> list:
    return [request.data for request in engine.bridge.asked if request.type == "auto_backup"]


# The plan moved a metre east and made a fifth wider: a spot at fraction f of its width goes from 10 f to 1 + 12 f.
_POSE = {"origin_x_m": 1.0, "origin_y_m": 0.0, "scale_x_m": 12.0, "scale_y_m": 8.0}
_to = lambda x, y: [round(1 + x / 10 * 12, 3), y]  # noqa: E731


# ═══ The legacy cases ═════════════════════════════════════════════════════════

async def test_a_first_placing_notes_nothing_and_a_move_notes_where_the_plan_stood(opened, tmp_path) -> None:
    engine, mdl, ms, cal = await _house(opened, tmp_path)
    assert not mdl.data.get(C.MOVED_KEY), "measured for the first time: there was nowhere it stood before"
    assert await C.carry_list(engine) == []
    await _move(mdl, ms, cal, **_POSE)
    was = mdl.data[C.MOVED_KEY]["n1"]
    assert (was["origin_x_m"], was["scale_x_m"], was["scale_y_m"]) == (0.0, 10.0, 8.0) and was["at"]
    await _move(mdl, ms, cal, origin_x_m=1.5)                   # moved again: still where the things were put
    assert mdl.data[C.MOVED_KEY]["n1"]["scale_x_m"] == 10.0 and mdl.data[C.MOVED_KEY]["n1"]["origin_x_m"] == 0.0


async def test_the_list_says_what_would_move_and_moves_nothing(opened, tmp_path) -> None:
    engine, mdl, ms, cal = await _house(opened, tmp_path)
    await _move(mdl, ms, cal, **_POSE)
    before = json.dumps([mdl.room_geometry_m(), mdl.scanner_positions_m(), mdl.light_positions_m(), cal.data], sort_keys=True, default=str)
    got = (await _run(engine, LIST))["plans"]
    assert len(got) == 1
    p = got[0]
    assert (p["map_id"], p["rooms"], p["receivers"], p["points"], p["points_hand"], p["devices"]) == ("n1", ["Kitchen"], 1, 2, 1, 1), p
    assert p["shift_m"] == pytest.approx(2.0, abs=0.01), "the room's far corner: 5 m across goes to 7 m"
    assert json.dumps([mdl.room_geometry_m(), mdl.scanner_positions_m(), mdl.light_positions_m(), cal.data], sort_keys=True, default=str) == before
    plan = C.carry_plan(engine, "n1")
    assert plan["receivers"] == {"AA:BB": _to(2.0, 2.0)} and plan["devices"] == {"light.kitchen": _to(3.0, 3.0)}
    assert plan["points"] == {"cp_a": _to(2.0, 3.0), "cp_b": _to(4.0, 2.0)}
    assert plan["rooms"]["Kitchen"] == [_to(1, 1), _to(5, 1), _to(5, 4), _to(1, 4)]


async def test_only_what_is_ticked_moves_after_a_backup_and_the_rest_is_untouched(opened, tmp_path) -> None:
    engine, mdl, ms, cal = await _house(opened, tmp_path)
    await _move(mdl, ms, cal, **_POSE)
    assert (await _run(engine, APPLY, map_id="n1", kinds=[]))["code"] == "none_chosen"
    pts0, rooms0, lights0 = copy.deepcopy(cal.data["points"]), copy.deepcopy(mdl.room_geometry_m()), copy.deepcopy(mdl.light_positions_m())
    out = await _run(engine, APPLY, map_id="n1", kinds=["receivers"])
    assert out["ok"] is True and out["moved"] == {**dict.fromkeys(C.KINDS, 0), "receivers": 1} and out["backup_id"]
    pos = mdl.scanner_positions_m()
    assert [pos["AA:BB"]["x_m"], pos["AA:BB"]["y_m"], pos["AA:BB"]["z_m"]] == [*_to(2.0, 2.0), 2.2], "its height kept"
    assert (pos["CC:DD"]["x_m"], pos["CC:DD"]["y_m"]) == (8.0, 6.0), "a receiver not pinned on the plan stays"
    assert cal.data["points"] == pts0 and mdl.room_geometry_m() == rooms0 and mdl.light_positions_m() == lights0
    assert await C.carry_list(engine) == [] and "n1" not in (mdl.data.get(C.MOVED_KEY) or {}), "answered: no longer listed"


async def test_everything_ticked_goes_to_the_same_spot_on_the_picture(opened, tmp_path) -> None:
    engine, mdl, ms, cal = await _house(opened, tmp_path)
    await _move(mdl, ms, cal, **_POSE)
    out = await _run(engine, APPLY, map_id="n1", kinds=list(C.KINDS))
    assert out["ok"] is True and out["moved"] == {"rooms": 1, "receivers": 1, "points": 2, "devices": 1, "walls": 1, "beacons": 1, "zones": 0}
    bars = {b["name"]: b["points_m"] for b in mdl.rf_barriers_m()}
    assert bars["Kitchen north"] == [_to(1, 1), _to(5, 1)] and bars["Hall wall"] == [[6.0, 1.0], [6.0, 7.0]], "a wall of another room stays"
    bp = mdl.beacon_positions_m()
    assert [bp["bk"]["x_m"], bp["bk"]["y_m"]] == _to(2.0, 3.5) and bp["bk"]["label"] == "Fridge tag" and (bp["bh"]["x_m"], bp["bh"]["y_m"]) == (8.0, 5.0)
    geo, lp = mdl.room_geometry_m(), mdl.light_positions_m()
    assert [list(p[:2]) for p in geo["Kitchen"]["points_m"]] == [_to(1, 1), _to(5, 1), _to(5, 4), _to(1, 4)]
    assert [list(p[:2]) for p in geo["Hall"]["points_m"]] == [[6, 1], [9, 1], [9, 7], [6, 7]], "a room not traced on the plan stays"
    assert [lp["light.kitchen"]["x_m"], lp["light.kitchen"]["y_m"]] == _to(3.0, 3.0) and lp["light.kitchen"]["label"] == "Kitchen light"
    assert (lp["light.hall"]["x_m"], lp["light.hall"]["y_m"]) == (8.0, 2.0)
    by = {p["id"]: p for p in cal.data["points"]}
    assert [by["cp_a"]["x_m"], by["cp_a"]["y_m"]] == _to(2.0, 3.0) and [by["cp_b"]["x_m"], by["cp_b"]["y_m"]] == _to(4.0, 2.0)
    assert (by["cp_c"]["x_m"], by["cp_c"]["y_m"]) == (7.0, 5.0), "a point recorded on another plan stays"
    assert all(by[k]["scanner_readings"] == {"AA:BB": -60} and by[k]["room"] == "Kitchen" for k in ("cp_a", "cp_b", "cp_c")), "only a point's place changes"
    assert by["cp_a"]["x_frac"] == pytest.approx(0.2, abs=1e-3), "back on the spot of the picture it was clicked on"


async def test_a_dismissal_forgets_it_and_a_backup_that_fails_moves_nothing(opened, tmp_path) -> None:
    engine, mdl, ms, cal = await _house(opened, tmp_path)
    await _move(mdl, ms, cal, **_POSE)
    real = engine.bridge.handler
    engine.bridge.handler = lambda kind, data: messages.Result(ok=False, result=None)
    before = json.dumps([mdl.room_geometry_m(), mdl.scanner_positions_m(), cal.data], sort_keys=True, default=str)
    out = await _run(engine, APPLY, map_id="n1", kinds=list(C.KINDS))
    assert out["ok"] is False and out["code"] == "backup_failed"
    assert json.dumps([mdl.room_geometry_m(), mdl.scanner_positions_m(), cal.data], sort_keys=True, default=str) == before
    assert len(await C.carry_list(engine)) == 1, "still offered"
    engine.bridge.handler = real
    assert await _run(engine, DISMISS, map_id="n1") == {"ok": True}
    assert await C.carry_list(engine) == [] and json.dumps([mdl.room_geometry_m(), mdl.scanner_positions_m(), cal.data], sort_keys=True, default=str) == before
    assert (await _run(engine, APPLY, map_id="n1", kinds=["rooms"]))["code"] == "nothing"


async def test_only_what_stood_there_then_and_still_does_is_offered(opened, tmp_path) -> None:
    """Review 2026-11-16: a room traced after the move, a receiver put right by hand, a point recorded afterwards and a
    room Reconcile had already fixed were each offered the move. Only what the note saw, untouched since, is."""
    engine, mdl, ms, cal = await _house(opened, tmp_path)
    fab = engine.data[DOMAIN][DATA_FABRIC]
    await _move(mdl, ms, cal, **_POSE)
    assert set(mdl.data[C.MOVED_KEY]["n1"]["stood"]) == {"rooms", "receivers", "devices", "walls", "beacons", "zones"}
    await mdl.async_set_scanner_position_m("AA:BB", 3.4, 2.0, 2.2, "main")                       # put right by hand
    await fab.async_correct_room("main", "Kitchen", {"type": "poly", "points_m": [[2.2, 1], [7, 1], [7, 4], [2.2, 4]]})   # fixed since
    ms.get_map("n1")["room_bounds"]["Hall"] = {"type": "poly", "points": [[0.5, 0.1], [0.7, 0.1], [0.7, 0.8], [0.5, 0.8]]}   # traced since
    cal.data["points"].append({"id": "cp_new", "label": "Phone", "room": "Kitchen", "map_id": "n1", "floor_id": "main", "x_m": 6.0, "y_m": 2.0,
                               "scanner_readings": {"AA:BB": -55}, "collected_at": "2099-01-01T00:00:00+00:00"})
    cal.data["points"].append({"id": "cp_undated", "label": "Phone", "room": "Kitchen", "map_id": "n1", "floor_id": "main", "x_m": 6.0, "y_m": 3.0,
                               "scanner_readings": {"AA:BB": -55}})
    plan = C.carry_plan(engine, "n1")
    assert plan["rooms"] == {} and plan["receivers"] == {} and set(plan["points"]) == {"cp_a", "cp_b"}, plan
    assert plan["devices"] == {}, "its room is no longer where the note saw it, so what is in it is not guessed at"
    # A plan moved with nothing on it (a scan just placed) offers nothing, whatever is put on it afterwards.
    mdl.data[C.MOVED_KEY]["n1"]["stood"] = {"rooms": {}, "receivers": {}, "devices": {}}
    cal.data["points"] = [p for p in cal.data["points"] if p["id"] in ("cp_new", "cp_undated")]
    assert C.carry_plan(engine, "n1") is None
    mdl.data[C.MOVED_KEY]["n1"].pop("stood")                    # a note with no picture of what stood: nothing offered
    assert C.carry_plan(engine, "n1") is None


async def test_a_picture_cut_or_extended_is_no_move_and_a_move_cut_short_is_never_made_twice(opened, tmp_path, monkeypatch) -> None:
    engine, mdl, ms, cal = await _house(opened, tmp_path)
    assert await mdl.async_rebase_placement("n1", -0.2, 0.0, 1.2, 1.0) is True                  # the canvas padded on the left
    assert not mdl.data.get(C.MOVED_KEY) and await C.carry_list(engine) == [], "nothing moved in the house"
    await _move(mdl, ms, cal, origin_x_m=1.0, origin_y_m=0.0, scale_x_m=14.0, scale_y_m=8.0)
    assert len(await C.carry_list(engine)) == 1
    assert await mdl.async_rebase_placement("n1", 0.0, 0.0, 0.5, 1.0) is True                   # then cut: the note described a picture that is gone
    assert not mdl.data.get(C.MOVED_KEY)
    mdl.data[C.MOVED_KEY] = "not a dict"                                                          # a damaged store never stops a placement
    await _move(mdl, ms, cal, origin_x_m=3.0)
    assert isinstance(mdl.data[C.MOVED_KEY], dict)
    # A move that fails part-way has already been answered: asked again, nothing moves a second time.
    engine2, mdl2, ms2, cal2 = await _house(opened, tmp_path / "second")
    await _move(mdl2, ms2, cal2, **_POSE)

    async def boom(*a, **k):
        raise RuntimeError("disk")

    monkeypatch.setattr(mdl2, "async_set_light_position_m", boom)
    with pytest.raises(RuntimeError):
        await C.carry_apply(engine2, "n1", list(C.KINDS))
    assert "n1" not in (mdl2.data.get(C.MOVED_KEY) or {}) and (await _run(engine2, APPLY, map_id="n1", kinds=["rooms"]))["code"] == "nothing"


async def _second_plan(mdl, ms) -> None:
    """The floor's other plan, g1, over the hall's half of the house only (x 5.5 to 10 m), the hall traced on it; and on
    n1's picture two receivers in no room: one where g1 does not reach, one where it does."""
    g1 = ms.get_map("g1")
    g1["floor_id"] = "main"
    g1["room_bounds"] = {"Hall": {"type": "poly", "points": [[0.111, 0.125], [0.778, 0.125], [0.778, 0.875], [0.111, 0.875]]}}
    mdl.data["map_transforms"]["g1"] = {**mdl.data["map_transforms"]["g1"], "floor_id": "main", "origin_x_m": 5.5, "scale_x_m": 4.5}
    await mdl.async_set_scanner_position_m("EE:FF", 0.5, 7.0, 2.4, "main")
    await mdl.async_set_scanner_position_m("GG:HH", 9.5, 0.5, 2.4, "main")
    await mdl.async_rederive_map_fracs("n1", ms.get_map("n1"))
    assert sorted(r["source"] for r in ms.get_map("n1")["receivers"]) == ["AA:BB", "CC:DD", "EE:FF", "GG:HH"], "as a house has it: all pinned on n1"


async def test_a_receiver_in_a_room_only_the_floors_other_plan_traces_stays(opened, tmp_path) -> None:
    """Review 2026-12-20: a plan's pins are every receiver of its floor that lands on its picture, so with a second plan
    of the floor tracing the hall, the hall's receiver was offered the move with n1. A receiver goes only as a light
    does: standing in a room traced on this plan, or in no room where no other plan of the floor reaches."""
    engine, mdl, ms, cal = await _house(opened, tmp_path)
    await _second_plan(mdl, ms)
    await _move(mdl, ms, cal, **_POSE)
    plan = C.carry_plan(engine, "n1")
    assert plan["receivers"] == {"AA:BB": _to(2.0, 2.0), "EE:FF": _to(0.5, 7.0)}, plan["receivers"]
    assert (await _run(engine, LIST))["plans"][0]["receivers"] == 2, "the panel's count is the server's"
    out = await _run(engine, APPLY, map_id="n1", kinds=["receivers"])
    assert out["ok"] is True and out["moved"]["receivers"] == 2
    pos = mdl.scanner_positions_m()
    assert [pos["AA:BB"]["x_m"], pos["AA:BB"]["y_m"]] == _to(2.0, 2.0), "in its own room: it goes with the plan"
    assert [pos["EE:FF"]["x_m"], pos["EE:FF"]["y_m"]] == _to(0.5, 7.0), "in no room, on no other plan: it goes with the plan"
    assert (pos["CC:DD"]["x_m"], pos["CC:DD"]["y_m"]) == (8.0, 6.0), "the hall's receiver stays in the hall"
    assert (pos["GG:HH"]["x_m"], pos["GG:HH"]["y_m"]) == (9.5, 0.5), "in no room but on the other plan too: nothing says it is this one's"


async def test_on_a_floor_with_one_plan_a_receiver_in_a_room_drawn_elsewhere_still_goes(opened, tmp_path) -> None:
    """Second review 2026-12-20: the hall is drawn in the house but not traced on n1 (as the robovac import, Layout or
    Plan AI draw rooms), and no other plan of the floor reaches it: its receiver, pinned on n1, goes with n1 as before."""
    engine, mdl, ms, cal = await _house(opened, tmp_path)
    ms.get_map("g1")["floor_id"] = "basement"                          # n1 the floor's one plan
    mdl.data["map_transforms"]["g1"] = {**mdl.data["map_transforms"]["g1"], "floor_id": "basement"}
    await mdl.async_rederive_map_fracs("n1", ms.get_map("n1"))         # every receiver on n1's picture pinned, as a house has it
    assert "CC:DD" in [r["source"] for r in ms.get_map("n1")["receivers"]]
    await _move(mdl, ms, cal, **_POSE)
    plan = C.carry_plan(engine, "n1")
    assert plan["receivers"] == {"AA:BB": _to(2.0, 2.0), "CC:DD": _to(8.0, 6.0)}, plan["receivers"]


async def test_a_sub_zone_in_a_moved_room_goes_with_it_a_circle_by_its_centre(opened, tmp_path) -> None:
    """The legacy case put a stand-in for the sub-zones' store in place. This case writes the three sub-zones into the
    engine's store with its own writer, so each has the id that the store gives it."""
    engine, mdl, ms, cal = await _house(opened, tmp_path)
    zs = await SZ.async_get_store(engine)
    desk = (await zs.async_put(None, {"name": "Desk", "floor_id": "main", "type": "poly", "points_m": [[2, 2], [3, 2], [3, 3]], "dwell_s": 5}))["id"]
    sink = (await zs.async_put(None, {"name": "Sink", "floor_id": "main", "type": "circle", "cx_m": 4.0, "cy_m": 3.0, "r_m": 0.5}))["id"]
    bench = (await zs.async_put(None, {"name": "Bench", "floor_id": "main", "type": "circle", "cx_m": 8.0, "cy_m": 3.0, "r_m": 0.5}))["id"]
    C.attach(engine)
    await _move(mdl, ms, cal, **_POSE)
    assert (await _run(engine, LIST))["plans"][0]["zones"] == 2
    out = await _run(engine, APPLY, map_id="n1", kinds=["zones"])
    assert out["ok"] is True and out["moved"]["zones"] == 2 and out["moved"]["rooms"] == 0
    z = zs.zones()
    assert z[desk]["points_m"] == [_to(2, 2), _to(3, 2), _to(3, 3)] and z[desk]["dwell_s"] == 5
    assert [z[sink]["cx_m"], z[sink]["cy_m"], z[sink]["r_m"]] == [*_to(4.0, 3.0), 0.5] and z[bench]["cx_m"] == 8.0


# ═══ The usage report's count, from tests/test_telemetry_optin_features.py ════

async def test_a_move_that_held_a_receiver_back_is_counted_once(opened, tmp_path) -> None:
    engine, mdl, ms, cal = await _house(opened, tmp_path)
    await _second_plan(mdl, ms)
    await _move(mdl, ms, cal, **_POSE)
    assert C.carry_plan(engine, "n1")["receivers_held"] == 2, "the hall's receiver and the one in no room another plan reaches"
    assert (await _run(engine, LIST))["plans"] and _held_counts(engine) == {}, "listing it is no move"
    out = await _run(engine, APPLY, map_id="n1", kinds=["rooms"])
    assert out["ok"] is True and _held_counts(engine) == {"held_back_receivers": 1}, "once a move, whatever was ticked"


async def test_a_move_with_nothing_held_back_says_nothing_new(opened, tmp_path) -> None:
    engine, mdl, ms, cal = await _house(opened, tmp_path)
    await _move(mdl, ms, cal, **_POSE)
    assert "receivers_held" not in C.carry_plan(engine, "n1")
    assert (await _run(engine, APPLY, map_id="n1", kinds=["receivers"]))["ok"] is True
    assert _held_counts(engine) == {}


# ═══ New: what the engine's form adds ═════════════════════════════════════════

async def test_the_three_commands_answer_through_the_engine_and_refuse_a_missing_field(opened, tmp_path) -> None:
    """New: each command runs through `commands.run`. A field that the legacy schema requires, missing or of a wrong
    kind, fails the command with the code `invalid_format` and changes nothing."""
    engine, mdl, ms, cal = await _house(opened, tmp_path)
    await _move(mdl, ms, cal, **_POSE)
    assert [p["map_id"] for p in (await _run(engine, LIST))["plans"]] == ["n1"]
    for name, data in ((APPLY, {"kinds": ["rooms"]}), (APPLY, {"map_id": "n1"}), (APPLY, {"map_id": "n1", "kinds": "rooms"}),
                       (APPLY, {"map_id": 5, "kinds": ["rooms"]}), (DISMISS, {}), (DISMISS, {"map_id": None})):
        reply = await commands.run(engine, name, data)
        assert (reply.ok, reply.code) == (False, INVALID), (name, data, reply)
    assert _backups(engine) == [] and "n1" in mdl.data[C.MOVED_KEY], "a refused command asks for no backup and forgets nothing"
    assert await _run(engine, DISMISS, map_id="n1") == {"ok": True}
    assert "n1" not in (mdl.data.get(C.MOVED_KEY) or {}) and (await _run(engine, LIST))["plans"] == []


async def test_the_backup_is_asked_of_the_bridge_for_the_four_stores_before_the_first_write(opened, tmp_path) -> None:
    """New: the automatic backup is the engine's request `auto_backup` to the bridge, with the legacy note and the
    four stores that a move writes. At the request, nothing has moved yet."""
    engine, mdl, ms, cal = await _house(opened, tmp_path)
    await _move(mdl, ms, cal, **_POSE)
    at_the_request: list = []

    def _bridge(kind, data):
        at_the_request.append((mdl.scanner_positions_m()["AA:BB"]["x_m"], "n1" in (mdl.data.get(C.MOVED_KEY) or {})))
        return messages.Result(ok=True, result=BACKUP_ID)

    engine.bridge.handler = _bridge
    out = await _run(engine, APPLY, map_id="n1", kinds=["receivers"])
    assert out == {"ok": True, "moved": {**dict.fromkeys(C.KINDS, 0), "receivers": 1}, "backup_id": BACKUP_ID}
    (asked,) = _backups(engine)
    assert asked["store_keys"] == [MODEL_STORE_KEY, FABRIC_STORE_KEY, MAPS_STORE_KEY, CALIBRATION_STORE_KEY]
    assert asked["note"] == "Before moving what was placed on 'New plan' with it"
    assert at_the_request == [(2.0, True)], "asked before the note is forgotten and before the first write"


async def test_the_engines_start_gives_the_model_store_the_sub_zones_places(opened, tmp_path) -> None:
    """New: the legacy websocket registration called `attach`. The engine's start calls it once the model store is
    there, so a plan's first move notes the sub-zones that stood on it, with no command run before it."""
    engine, mdl, ms, cal = await _house(opened, tmp_path)
    more = mdl.carry_more
    zs = await SZ.async_get_store(engine)
    desk = (await zs.async_put(None, {"name": "Desk", "floor_id": "main", "type": "poly", "points_m": [[2, 2], [3, 2], [3, 3]]}))["id"]
    assert more() == {"zones": {desk: [[2.0, 2.0], [3.0, 2.0], [3.0, 3.0]]}}
    await _move(mdl, ms, cal, **_POSE)
    assert mdl.data[C.MOVED_KEY]["n1"]["stood"]["zones"] == {desk: [[2.0, 2.0], [3.0, 2.0], [3.0, 3.0]]}
    await start.start(engine)
    assert mdl.carry_more is more, "a second start keeps the one function"


async def test_a_receivers_own_beacon_is_never_carried_with_a_room(opened, tmp_path) -> None:
    """New: no legacy case held this rule. A receiver's own beacon follows its receiver, so a moved plan's list
    holds the tag in the moved room and leaves the receiver's own beacon out."""
    engine, mdl, ms, cal = await _house(opened, tmp_path)
    await mdl.async_set_beacon_position_m("rx_own", 2.5, 2.5, "main", room="Kitchen", kind=RECEIVER_PIN_KIND)
    assert mdl.beacon_positions_m()["rx_own"]["kind"] == RECEIVER_PIN_KIND, "the pin is in the model as the rule reads it"
    await _move(mdl, ms, cal, **_POSE)
    plan = C.carry_plan(engine, "n1")
    assert "bk" in plan["beacons"] and "rx_own" not in plan["beacons"]
