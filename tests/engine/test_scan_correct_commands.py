# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A room scan corrects its floor plan's scale, on the engine (scan_correct.py in the engine package).

The cases came from the legacy file tests/test_scan_correct.py, the cases of the house. Each runs on the engine's
database with the house of scan_correct_commands.py, and each command goes through `commands.run`. A case asserts on
the reply's result what the legacy case asserted on the connection. Where a legacy case read the legacy backup, its
port reads the request to the bridge and the placement of "n1" at that moment. Where a legacy case made a state with
the legacy handler `ws_plan_carry_apply`, its port runs the engine's command padspan_ha/plan_carry_apply. Where a legacy
case gave a robot's link to a stand-in for the robot's store, its port sends the input `robots`. Where a legacy case
counted the writes of the legacy disk, its port counts each save of the engine's stored rows.
A made-up house only: no real house data.
"""
from __future__ import annotations

import copy
import json
import math

import pytest

from padspan_engine import scan_correct as S
from padspan_engine.const import DATA_FABRIC, DATA_HOUSE3D, DATA_SUBZONES, DOMAIN

from tests.engine.scan_correct_commands import (APPLY, BAY, HIDE, PREVIEW, ROBOT, apply, backups, backups_taken, call, everything,  # noqa: F401
                                                house, near, opened, preview, robots, scan_map, to, undo, xy)
from tests.engine.test_plan_carry_engine import BACKUP_ID


async def test_the_preview_says_how_far_off_and_changes_nothing(opened, tmp_path, monkeypatch):  # noqa: F811
    from tests.engine.house3d_commands import _saves
    engine, mdl, ms, cal = await house(opened, tmp_path)
    saves = _saves(monkeypatch)
    before = everything(engine, mdl, ms, cal)
    p = await preview(engine)
    assert p["ok"] is True and (p["map_id"], p["room"]) == ("n1", "Kitchen") and p["rooms"][0]["suggested"] is True, "named after the room"
    assert p["fit"]["factor"] == [0.85, 0.8] and p["fit"]["room_m"]["plan"] == [4.0, 3.0] and p["fit"]["room_m"]["scan"] == pytest.approx([3.4, 2.4], abs=0.002)
    assert p["outline"]["kind"] == "stepped" and p["outline"]["options"] == ["drawn", "rectangle", "scanned"] and p["outline"]["chosen"] is None, \
        "a scan with a step: the owner says which outline the room takes"
    assert p["changes"] == {"rooms": 1, "receivers": 1, "points": 2, "devices": 2, "walls": 1, "beacons": 1, "zones": 2, "furniture": 1, "openings": 1}
    assert p["kept"] == {"robovac_points": 1} and p["undo"] is None and p["already"] is False
    # Drawn as the plan stands now: the traced room where it is on the picture, the true room smaller, on the same middle.
    ov = p["overlay"]
    assert ov["drawn"] == [[0.1, 0.125], [0.5, 0.125], [0.5, 0.5], [0.1, 0.5]]
    xs, ys = [q[0] for q in ov["rectangle"]], [q[1] for q in ov["rectangle"]]
    assert (round(max(xs) - min(xs), 3), round(max(ys) - min(ys), 3)) == (0.34, 0.3) and round((max(xs) + min(xs)) / 2, 3) == 0.3
    assert everything(engine, mdl, ms, cal) == before and saves == [], "a preview writes nothing"


async def test_apply_moves_everything_on_the_plan_to_its_same_spot_on_the_picture(opened, tmp_path):  # noqa: F811
    engine, mdl, ms, cal = await house(opened, tmp_path)
    dom = engine.data[DOMAIN]
    taken = backups_taken(engine, mdl)
    t0, pts0 = copy.deepcopy(mdl.map_transform("n1")), copy.deepcopy({p["id"]: p for p in cal.data["points"]})
    assert (await apply(engine))["code"] == "pick_outline", "nothing is done until the outline is chosen"
    out = await apply(engine, outline="rectangle")
    assert out["ok"] is True and out["moved"] == {"rooms": 1, "receivers": 1, "points": 2, "devices": 2, "walls": 1, "beacons": 1, "zones": 2,
                                                  "furniture": 1, "openings": 1}, out
    bk = backups(engine)
    assert bk and out["backup_id"] == BACKUP_ID and "from a room scan" in bk[-1]["note"]
    assert taken[-1]["n1"]["scale_x_m"] == 10.0, "a backup first, of the house as it was"
    t = mdl.map_transform("n1")
    assert [t["scale_x_m"], t["scale_y_m"], t["origin_x_m"], t["origin_y_m"]] == pytest.approx([8.5, 6.4, 0.45, 0.5], abs=0.001)
    assert (t["rotation_rad"], t.get("shear_rad")) == (t0["rotation_rad"], t0.get("shear_rad")), "its turn and lean stay"
    assert t["reference_measurements"][:-2] == t0["reference_measurements"] and [r["source"] for r in t["reference_measurements"][-2:]] == ["scan", "scan"]
    at = lambda x, y: pytest.approx(to(x, y), abs=0.002)  # noqa: E731
    geo = mdl.room_geometry_m()
    assert near(geo["Kitchen"]["points_m"], [[1.3, 1.3], [4.7, 1.3], [4.7, 3.7], [1.3, 3.7]], 0.002), \
        "the room: the scan's rectangle, where the traced room's middle was"
    assert [list(q[:2]) for q in geo["Hall"]["points_m"]] == [[6, 1], [9, 1], [9, 7], [6, 7]], "a room not traced on the plan stays"
    pos = mdl.scanner_positions_m()
    assert xy(pos["AA:BB"]) == at(2.0, 2.0) and pos["AA:BB"]["z_m"] == 2.2 and xy(pos["CC:DD"]) == [8.0, 6.0]
    lp = mdl.light_positions_m()
    assert xy(lp["light.kitchen"]) == at(3.0, 3.0) and lp["light.kitchen"]["label"] == "Kitchen light" and xy(lp["light.hall"]) == [8.0, 2.0]
    assert xy(lp["light.porch"]) == at(0.5, 7.0), "on the picture in no room, where no other plan of the floor reaches: it goes with the picture"
    bars = {b["name"]: b["points_m"] for b in mdl.rf_barriers_m()}
    assert bars["Kitchen north"] == [at(1, 1), at(5, 1)] and bars["Hall wall"] == [[6.0, 1.0], [6.0, 7.0]]
    bp = mdl.beacon_positions_m()
    assert xy(bp["bk"]) == at(2.0, 3.5) and bp["bk"]["label"] == "Fridge tag" and xy(bp["bh"]) == [8.0, 5.0]
    by = {p["id"]: p for p in cal.data["points"]}
    assert xy(by["cp_a"]) == at(2.0, 3.0) and xy(by["cp_b"]) == at(4.0, 2.0) and xy(by["cp_c"]) == [7.0, 5.0]
    assert [by["cp_a"]["x_frac"], by["cp_a"]["y_frac"]] == pytest.approx([0.2, 0.375], abs=1e-3), "back on the spot of the picture it was clicked on"
    for pid in ("cp_a", "cp_b", "cp_c"):
        assert {k: v for k, v in by[pid].items() if k not in ("x_m", "y_m", "x_frac", "y_frac")} == \
               {k: v for k, v in pts0[pid].items() if k not in ("x_m", "y_m", "x_frac", "y_frac")}, "only a point's place changes"
    assert by["cp_r"] == pts0["cp_r"], "the robovac's point stays where its own map put it, readings and all"
    zs = {z["name"]: z for z in dom[DATA_SUBZONES].zones().values()}
    assert zs["Desk"]["points_m"] == [at(2, 2), at(3, 2), at(3, 3)] and [zs["Sink"]["cx_m"], zs["Sink"]["cy_m"]] == at(4.0, 3.0)
    assert zs["Sink"]["r_m"] == 0.5 and zs["Bench"]["cx_m"] == 8.0
    h3 = dom[DATA_HOUSE3D].data
    assert xy(h3["pieces"]["fur_00000001"]) == at(2.5, 2.5) and xy(h3["pieces"]["fur_00000002"]) == [7.5, 4.0]
    door = h3["openings"]["door_0a1b2c3d"]
    assert [door["a_m"], door["b_m"]] == [at(1.0, 2.0), at(1.0, 2.9)] and door["hinge"] == "left"
    # The pictures' own copies: the kitchen traced where the rectangle is, the receiver's pin on the spot it was pinned.
    m = ms.get_map("n1")
    assert near(m["room_bounds"]["Kitchen"]["points"], [[0.1, 0.125], [0.5, 0.125], [0.5, 0.5], [0.1, 0.5]], 0.001)
    assert [m["receivers"][0]["x"], m["receivers"][0]["y"]] == pytest.approx([0.2, 0.25], abs=1e-3)
    st = mdl.map_transform("s1")
    assert (st["scale_x_m"], st["scale_y_m"]) == (3.4, 2.8) and (st["origin_x_m"], st["origin_y_m"]) == pytest.approx((1.3, 1.3), abs=0.002), \
        "the scan placed on its room, its size its own"


async def test_undo_puts_every_record_back_exactly(opened, tmp_path):  # noqa: F811
    engine, mdl, ms, cal = await house(opened, tmp_path)
    before = json.loads(everything(engine, mdl, ms, cal))
    assert (await apply(engine, outline="scanned"))["ok"] is True
    p = await preview(engine)
    assert p["undo"]["map_id"] == "n1" and p["undo"]["room"] == "Kitchen"
    out = await undo(engine)
    assert out["ok"] is True and out["left_as_is"] == 0 and out["backup_id"], out
    now = json.loads(everything(engine, mdl, ms, cal))
    assert now == before, [k for k in before if now[k] != before[k]]
    assert (await undo(engine))["code"] == "nothing", "one Undo"


@pytest.mark.parametrize("since", ["moved", "measured"])
async def test_undo_refuses_whole_once_the_plan_was_moved_or_measured_since(opened, tmp_path, since):  # noqa: F811
    from padspan_engine.ws_fabric import async_write_measured_transform
    engine, mdl, ms, cal = await house(opened, tmp_path)
    assert (await apply(engine, outline="rectangle"))["ok"] is True
    if since == "moved":
        assert (await mdl.async_reanchor_map("n1", ms.get_map("n1"), cal, origin_x_m=0.6)).get("ok")
    else:
        await async_write_measured_transform(engine, "n1", {"scale_x_m": 8.0, "scale_y_m": 6.4, "floor_id": "main"})     # Edit → Measure's writer
    was = everything(engine, mdl, ms, cal)
    out = await undo(engine)
    assert out["ok"] is False and out["code"] == "moved_since" and "backup" in out["message"]
    assert everything(engine, mdl, ms, cal) == was, "nothing put back: not one record"


async def test_a_scan_with_no_room_to_match_says_so_plainly(opened, tmp_path):  # noqa: F811
    engine, mdl, ms, cal = await house(opened, tmp_path)
    ms.get_map("n1")["room_bounds"] = {}
    p = await preview(engine)
    assert p["ok"] is True and p["map_id"] is None and p["rooms"] == [] and p["message"] == S.NO_ROOM
    out = await apply(engine, outline="rectangle")
    assert out["ok"] is False and out["code"] == "no_room" and out["message"] == "That room is not traced on the plan."
    ms.get_map("n1")["room_bounds"] = {"Den": {"type": "poly", "points": [[0.1, 0.125], [0.5, 0.125], [0.5, 0.5], [0.1, 0.5]]}}
    p = await preview(engine)
    assert p["map_id"] is None and [(c["room"], c["suggested"]) for c in p["rooms"]] == [("Den", False)] and "message" not in p, \
        "a room the scan's name doesn't say: offered, not chosen for the owner"
    mdl.data["map_transforms"].pop("n1")
    assert (await preview(engine, map_id="n1", room="Den"))["code"] == "no_scale"


async def test_a_scan_whose_one_room_is_a_piece_of_furniture_is_refused(opened, tmp_path):  # noqa: F811
    """The owner's first scan, read by an earlier version: its one "room" was the bed, a third of its walls' extent."""
    engine, mdl, ms, cal = await house(opened, tmp_path)
    sm, st = scan_map([[1.2, 0.3], [2.6, 0.3], [2.6, 2.3], [1.2, 2.3]], walls=BAY)
    ms.data["maps"][-1], mdl.data["map_transforms"]["s1"] = sm, st
    was = everything(engine, mdl, ms, cal)
    for out in (await preview(engine), await apply(engine, outline="rectangle")):
        assert out["ok"] is False and out["code"] == "not_the_room" and "Import the scan again" in out["message"]
    assert everything(engine, mdl, ms, cal) == was


async def test_a_second_apply_changes_nothing_and_the_first_undo_still_holds(opened, tmp_path):  # noqa: F811
    engine, mdl, ms, cal = await house(opened, tmp_path)
    before = json.loads(everything(engine, mdl, ms, cal))
    assert (await apply(engine, outline="rectangle"))["ok"] is True
    after = everything(engine, mdl, ms, cal)
    p = await preview(engine, map_id="n1", room="Kitchen", outline="rectangle")
    assert p["already"] is True and p["fit"]["factor"] == pytest.approx([1.0, 1.0], abs=0.001) and p["outline"]["kind"] == "stepped"
    out = await apply(engine, outline="rectangle")
    assert out["ok"] is False and out["code"] == "already" and everything(engine, mdl, ms, cal) == after
    assert (await undo(engine))["ok"] is True
    assert json.loads(everything(engine, mdl, ms, cal)) == before, "the Undo is still the first correction's"


async def test_another_room_is_a_warning_said_plainly_and_can_be_corrected_anyway(opened, tmp_path):  # noqa: F811
    """The kitchen's scan asked of a room of other proportions is matched only by bending the plan to it; asked of a room
    traced as an L, they share too little. Each is a warning with its reason and the rooms to pick from: nothing is
    written until it is accepted, and then the same backup and Undo hold."""
    engine, mdl, ms, cal = await house(opened, tmp_path)
    rb = ms.get_map("n1")["room_bounds"]
    rb["Pantry"] = {"type": "poly", "points": [[0.6, 0.125], [0.7, 0.125], [0.7, 0.5], [0.6, 0.5]]}                 # 1 x 3 m
    rb["Den"] = {"type": "poly", "points": [[0.55, 0.55], [0.9, 0.55], [0.9, 0.7], [0.7, 0.7], [0.7, 0.95], [0.55, 0.95]]}  # an L
    before = json.loads(everything(engine, mdl, ms, cal))
    was = everything(engine, mdl, ms, cal)
    for room, code, says in (("Pantry", "not_this_room", "would stretch the plan"), ("Den", "poor_match", "share only")):
        p = await preview(engine, map_id="n1", room=room)
        assert p["ok"] is True and p["warning"]["code"] == code and says in p["warning"]["message"] and room in p["warning"]["message"], p
        assert "correct it anyway" in p["warning"]["message"] and {c["room"] for c in p["rooms"]} == {"Kitchen", "Pantry", "Den"}
        assert p["changes"] and p["fit"]["doubt"], "said in full, as any correction"
        out = await apply(engine, room=room, outline="drawn")
        assert out["ok"] is False and out["code"] == code and out["needs"] == "accept_warning", out
        assert everything(engine, mdl, ms, cal) == was, "nothing written until it is accepted"
        out = await apply(engine, room=room, outline="drawn", accept_warning=True)
        assert out["ok"] is True, out
        assert mdl.data[S.LEDGER]["n1"]["accepted"] == code and (await preview(engine))["undo"]["accepted"] == code
        assert (await undo(engine))["ok"] is True
        now = json.loads(everything(engine, mdl, ms, cal))
        assert now == before, [k for k in before if now[k] != before[k]]
    p = await preview(engine)
    assert p["room"] == "Kitchen" and "warning" not in p, "the room the scan is of: no warning"
    big = dict(scan_id="s1", map_id="n1", room="Pantry", across="40 m", down="40 m")
    assert (await call(engine, PREVIEW, **big))["code"] == "no_fit", "a plan more than four times off is still refused"
    assert (await call(engine, PREVIEW, **{**big, "across": "a lot"}))["code"] == "size", "and a size that isn't one"


async def test_a_room_that_could_lie_either_way_round_is_never_guessed(opened, tmp_path):  # noqa: F811
    """Review 2026-12-20: one rectangle can't tell a plan off evenly from one off unevenly with the room a quarter turn
    round. 3.24 x 3.0 m traced on a plan 14 % too big across and 33 % too big down: both ways are plausible, so both
    are said and drawn, nothing is picked, and the plan is corrected only once the owner says which way it lies."""
    from tests.engine.test_scan_correct import _OFF, _box
    assert S.fit_plan(_box(3.24, 3.0), _OFF, (1000, 1000), [[0, 0], [3.24, 0], [3.24, 3.0], [0, 3.0]])["both_ways"] is True
    engine, mdl, ms, cal = await house(opened, tmp_path, scan=[[0, 0], [3.24, 0], [3.24, 3.0], [0, 3.0]])
    mdl.data["map_transforms"]["n1"].update(scale_x_m=11.4, scale_y_m=10.64)
    ms.get_map("n1")["room_bounds"]["Kitchen"]["points"] = [[0.1, 0.125], [0.424, 0.125], [0.424, 0.5], [0.1, 0.5]]
    before = json.loads(everything(engine, mdl, ms, cal))
    p = await preview(engine)
    assert p["which_way"] is True and p["turn"] is None and [w["turn"] for w in p["ways"]] == [False, True]
    laid, turned = p["ways"]
    assert laid["factor"] == pytest.approx([1 / 1.14, 1 / 1.33], abs=0.002) and turned["factor"] == pytest.approx([0.812, 0.812], abs=0.002)
    assert all(w["overlay"]["scanned"] and w["overlay"]["drawn"] for w in p["ways"]), "each drawn, to pick from"
    out = await apply(engine, outline="rectangle")
    assert out["ok"] is False and out["code"] == "which_way" and "which way" in out["message"]
    assert json.loads(everything(engine, mdl, ms, cal)) == before
    q = await preview(engine, map_id="n1", room="Kitchen", turn=True)
    assert q["which_way"] is False and q["turn"] is True and q["fit"]["factor"] == turned["factor"]
    out = await apply(engine, outline="rectangle", turn=False)
    assert out["ok"] is True and out["plan_m"]["new"] == pytest.approx([10.0, 8.0], abs=0.02), out
    assert mdl.data[S.LEDGER]["n1"]["turn"] is False, "the way he said, kept with the correction"
    assert (await undo(engine))["ok"] is True
    # A room that can lie only one way is still read without asking.
    second = tmp_path / "second"
    second.mkdir()
    engine2, mdl2, ms2, cal2 = await house(opened, second)
    p2 = await preview(engine2)
    assert "which_way" not in p2 and "ways" not in p2 and (await apply(engine2, outline="rectangle"))["ok"] is True


async def test_a_receiver_in_a_room_only_the_floors_other_plan_traces_stays(opened, tmp_path):  # noqa: F811
    """Review 2026-12-20: a plan's pins are every receiver of its floor that lands on its picture. With a second plan of
    the same floor tracing the hall, the hall's receiver is pinned on n1 too, and was moved with it. It goes only as a
    light does: standing in a room traced on this plan, or in no room where no other plan reaches."""
    engine, mdl, ms, cal = await house(opened, tmp_path)
    g1 = ms.get_map("g1")
    g1["floor_id"] = "main"
    g1["room_bounds"] = {"Hall": {"type": "poly", "points": [[0.6, 0.125], [0.9, 0.125], [0.9, 0.875], [0.6, 0.875]]}}
    await mdl.async_rederive_map_fracs("n1", ms.get_map("n1"))
    assert [r["source"] for r in ms.get_map("n1")["receivers"]] == ["AA:BB", "CC:DD"], "as the house has it: both pinned on n1"
    p = await preview(engine)
    assert p["changes"]["receivers"] == 1 and p["changes"]["devices"] == 1, p["changes"]
    out = await apply(engine, outline="rectangle")
    assert out["ok"] is True and out["moved"]["receivers"] == 1
    pos = mdl.scanner_positions_m()
    assert xy(pos["AA:BB"]) == pytest.approx(to(2.0, 2.0), abs=0.002) and xy(pos["CC:DD"]) == [8.0, 6.0], "the hall's receiver stays in the hall"
    assert xy(mdl.light_positions_m()["light.hall"]) == [8.0, 2.0]


async def test_carry_along_and_the_correction_move_the_same_receivers(opened, tmp_path):  # noqa: F811
    """Review 2026-12-20: the correction picked a plan's receivers by its rooms while carry-along moved every receiver
    pinned on it. One rule for both now: the same house, corrected from the scan or moved and carried along, moves the
    same receivers (in a room traced on n1, or in no room where the floor's other plan doesn't reach)."""
    from tests.engine.test_plan_carry_engine import _POSE, _second_plan
    moved = {}
    for path in ("scan", "carry"):
        folder = tmp_path / path
        folder.mkdir()
        engine, mdl, ms, cal = await house(opened, folder)
        await _second_plan(mdl, ms)
        before = {s: xy(v) for s, v in mdl.scanner_positions_m().items()}
        if path == "scan":
            assert (await apply(engine, outline="rectangle"))["ok"] is True
        else:
            assert (await mdl.async_reanchor_map("n1", ms.get_map("n1"), cal, **_POSE)).get("ok")
            assert (await call(engine, "padspan_ha/plan_carry_apply", map_id="n1", kinds=["receivers"]))["ok"] is True
        moved[path] = {s for s, v in mdl.scanner_positions_m().items() if xy(v) != before[s]}
    assert moved["scan"] == moved["carry"] == {"AA:BB", "EE:FF"}, moved


async def test_hide_keeps_the_size_note_away_on_the_plans_own_record(opened, tmp_path, monkeypatch):  # noqa: F811
    from tests.engine.house3d_commands import _saves
    engine, mdl, ms, cal = await house(opened, tmp_path)
    saves = _saves(monkeypatch)
    writes = len(saves)
    assert await call(engine, HIDE, map_id="n1") == {"ok": True}
    assert ms.get_map("n1")["size_note_hidden"] is True and len(saves) == writes + 1, "saved"
    assert await call(engine, HIDE, map_id="n1") == {"ok": True} and len(saves) == writes + 1, "once is enough"
    assert (await call(engine, HIDE, map_id="gone"))["code"] == "not_found"


async def test_hiding_the_size_note_after_a_correction_is_not_an_edit_to_undo(opened, tmp_path):  # noqa: F811
    """Review 2026-12-20: Hide wrote onto the plan's record, and Undo took that for an edit and left the plan's
    drawing. Hide is no part of the drawing: Undo puts everything back, and the note stays hidden."""
    engine, mdl, ms, cal = await house(opened, tmp_path)
    before = json.loads(everything(engine, mdl, ms, cal))
    assert (await apply(engine, outline="scanned"))["ok"] is True
    assert await call(engine, HIDE, map_id="n1") == {"ok": True}
    out = await undo(engine)
    assert out["ok"] is True and out["left_as_is"] == 0, out
    assert ms.get_map("n1").pop("size_note_hidden") is True, "hidden it stays"
    now = json.loads(everything(engine, mdl, ms, cal))
    assert now == before, [k for k in before if now[k] != before[k]]


async def test_undo_after_the_plan_is_edited_leaves_its_drawing_and_puts_back_the_rest(opened, tmp_path):  # noqa: F811
    """A room traced on the corrected plan since: Undo puts the plan's scale and everything in metres back, and leaves
    the plan's drawing (its record) as it is, saying so; the backup is the full way back."""
    engine, mdl, ms, cal = await house(opened, tmp_path)
    t0, before = copy.deepcopy(mdl.map_transform("n1")), json.loads(everything(engine, mdl, ms, cal))
    assert (await apply(engine, outline="scanned"))["ok"] is True
    traced = copy.deepcopy(ms.get_map("n1")["room_bounds"]["Kitchen"])
    rb = copy.deepcopy(ms.get_map("n1")["room_bounds"])
    rb["Pantry"] = {"type": "poly", "points": [[0.6, 0.6], [0.7, 0.6], [0.7, 0.7], [0.6, 0.7]]}
    await ms.async_update_map("n1", room_bounds=rb)                                  # Edit → Rooms → Save
    out = await undo(engine)
    assert out["ok"] is True and out["left_as_is"] == 1, out
    assert mdl.map_transform("n1") == t0, "the plan's scale and place back exactly"
    now = json.loads(everything(engine, mdl, ms, cal))
    assert now["fabric"] == before["fabric"] and now["cal"] == before["cal"] and now["zones"] == before["zones"] and now["h3"] == before["h3"]
    m = ms.get_map("n1")
    assert "Pantry" in m["room_bounds"] and m["room_bounds"]["Kitchen"] == traced, "the drawing as it is now: the edit and the scan's outline stay"
    assert S.LEDGER not in mdl.data


async def test_undo_after_a_restart_puts_every_record_back(opened, tmp_path):  # noqa: F811
    """Every store read back from its JSON, as after a restart: the ledger's copies and fingerprints still hold."""
    engine, mdl, ms, cal = await house(opened, tmp_path)
    before = json.loads(everything(engine, mdl, ms, cal))
    assert (await apply(engine, outline="scanned"))["ok"] is True
    dom = engine.data[DOMAIN]
    for st in (mdl, ms, cal, dom[DATA_FABRIC], dom[DATA_SUBZONES], dom[DATA_HOUSE3D]):
        st.data = json.loads(json.dumps(st.data))
    out = await undo(engine)
    assert out["ok"] is True and out["left_as_is"] == 0, out
    now = json.loads(everything(engine, mdl, ms, cal))
    assert now == before, [k for k in before if now[k] != before[k]]


async def test_a_correction_that_fails_partway_puts_everything_back(opened, tmp_path, monkeypatch):  # noqa: F811
    """The plan's scale and everything on it already written when the calibration store fails: all of it put back, no
    Undo left behind, and the backup taken first is there."""
    engine, mdl, ms, cal = await house(opened, tmp_path)
    before = json.loads(everything(engine, mdl, ms, cal))

    async def boom(_map_id):
        raise RuntimeError("the disk went away")

    monkeypatch.setattr(cal, "async_remap_from_metres", boom)
    out = await apply(engine, outline="rectangle")
    assert out["ok"] is False and out["code"] == "failed" and "put back" in out["message"]
    now = json.loads(everything(engine, mdl, ms, cal))
    assert now == before, [k for k in before if now[k] != before[k]]
    assert backups(engine) and (await preview(engine))["undo"] is None


async def test_a_backup_that_fails_changes_nothing(opened, tmp_path):  # noqa: F811
    from tests.engine.ws_fabric_commands import no_backup
    engine, mdl, ms, cal = await house(opened, tmp_path)
    no_backup(engine)
    was = everything(engine, mdl, ms, cal)
    out = await apply(engine, outline="rectangle")
    assert out["ok"] is False and out["code"] == "backup_failed" and everything(engine, mdl, ms, cal) == was


# ═══ by hand (owner, 2026-12-20: "a tool for overlay alignment and maybe tie point to another map") ═══════════════

async def _hand_preview(engine, hand, **kw):
    return await call(engine, PREVIEW, scan_id="s1", hand=hand, **kw)


async def _hand_apply(engine, hand, map_id=None, **kw):
    return await call(engine, APPLY, scan_id="s1", map_id=map_id or hand["with"], hand=hand, **kw)


def _measured_maps(mdl, ms):
    """A robovac's map (imported: its picture's name says so) and another room scan of the kitchen, both on the main floor."""
    for mid, name, extra in (("rv1", "Robovac map", {"image": {"filename": "rv1.png", "original_filename": "vacuum_map.png", "width": 500, "height": 400}}),
                             ("s2", "Kitchen again", {"kind": "scan", "image": {"filename": "s2.png", "original_filename": "room-scan.png", "width": 500, "height": 400},
                                                      "scan": {"rooms": [{"name": "Kitchen", "points": [[0, 0], [1, 0], [1, 1], [0, 1]]}], "corners": []}})):
        ms.data["maps"].append({"id": mid, "name": name, "floor_id": "main", "room_bounds": {}, "receivers": [], "beacons": [], "lights": [], **extra})
    mdl.data["map_transforms"]["rv1"] = {"origin_x_m": -0.7, "origin_y_m": 0.4, "scale_x_m": 12.0, "scale_y_m": 9.6, "rotation_rad": 0.2,
                                        "shear_rad": 0.0, "floor_id": "main"}
    mdl.data["map_transforms"]["s2"] = {"origin_x_m": 0.5, "origin_y_m": 0.8, "scale_x_m": 5.0, "scale_y_m": 4.0, "rotation_rad": -0.05,
                                        "floor_id": "main", "origin_anchored": True}     # the kitchen scanned again, with the hall door


async def test_the_overlay_from_the_fit_is_the_fit(opened, tmp_path):  # noqa: F811
    """Opened on a plan whose room the fit reads, the overlay starts where the fit is; sent as it is, it is the same
    correction, through the same preview."""
    engine, mdl, ms, cal = await house(opened, tmp_path)
    auto = await preview(engine, map_id="n1", room="Kitchen", outline="rectangle")
    start = await _hand_preview(engine, {"with": "n1"}, map_id="n1", room="Kitchen")
    assert start["ok"] is True and "fit" not in start and [m["id"] for m in start["maps"]] == ["n1"]
    ov = start["hand"]["overlay"]
    assert ov["factor"] == [0.85, 0.8] and abs(ov["turn_rad"]) < 1e-6 and ov["at"] == pytest.approx([0.3, 0.3125], abs=1e-4)
    p = await _hand_preview(engine, {"with": "n1", "overlay": ov}, map_id="n1", room="Kitchen", outline="rectangle")
    assert p["ok"] is True and p["fit"]["how"] == "hand" and p["fit"]["factor"] == [0.85, 0.8]
    assert p["fit"]["plan_m"]["new"] == pytest.approx(auto["fit"]["plan_m"]["new"], abs=0.001) and p["changes"] == auto["changes"]
    assert p["kept"] == auto["kept"]
    assert p["outline"]["options"] == auto["outline"]["options"] and p["shift_m"] == pytest.approx(auto["shift_m"], abs=0.01)
    assert p["fit"]["room_m"]["scan"] == pytest.approx([3.4, 2.4], abs=0.002)


async def test_a_hand_line_up_is_refused_when_it_isnt_readable_and_writes_nothing(opened, tmp_path, monkeypatch):  # noqa: F811
    from tests.engine.house3d_commands import _saves
    engine, mdl, ms, cal = await house(opened, tmp_path)
    saves = _saves(monkeypatch)
    was, writes = everything(engine, mdl, ms, cal), len(saves)
    ov = {"factor": [0.85, 0.8], "turn_rad": 0.0, "at": [0.3, 0.3]}
    bad = [({"with": "nope"}, "no_map"), ({"with": "g1"}, "no_map"),                            # not there; another floor
           ({"with": "s1"}, "no_map"),                                                           # the scan itself
           ({"with": "n1", "overlay": {**ov, "factor": [5.0, 0.8]}}, "hand_size"),
           ({"with": "n1", "overlay": {**ov, "factor": [0.2, 0.8]}}, "hand_size"),
           ({"with": "n1", "overlay": {**ov, "turn_rad": float("nan")}}, "hand"),
           ({"with": "n1", "overlay": {**ov, "at": [float("inf"), 0.3]}}, "hand"),
           ({"with": "n1", "overlay": {**ov, "factor": ["0.85", 0.8]}}, "hand"),
           ({"with": "n1", "pairs": [[[0.1, 0.1], [3.0, 0.2]], [[0.9, 0.9], [0.5, 0.5]]]}, "hand"),   # a point off the picture
           ({"with": "n1", "pairs": [[[0.5, 0.5], [0.3, 0.3]], [[0.51, 0.5], [0.4, 0.3]]]}, "close"),
           ({"with": "n1", "pairs": [[[0.0, 0.0], [0.1, 0.1]], [[1.0, 1.0], [0.9, 0.9]]] * 13}, "hand"),   # too many
           ({"with": "n1", "pairs": [[[0.0, 0.0], [0.1, 0.1]], [[1.0, 0.0], [0.112, 0.1]]]}, "hand_size")]   # the plan 28 x too big
    for hand, code in bad:
        for out in (await _hand_preview(engine, hand), await _hand_apply(engine, hand, map_id=hand["with"] if hand["with"] != "nope" else "n1")):
            assert out["ok"] is False and out["code"] == code, (hand, out)
    out = await _hand_apply(engine, {"with": "n1", "overlay": ov}, map_id="g1")
    assert out["ok"] is False and out["code"] == "no_map", "the map pressed for is the map lined up with"
    assert (await _hand_apply(engine, {"with": "n1"}))["code"] == "hand_empty", "nothing lined up yet: nothing to correct"
    assert everything(engine, mdl, ms, cal) == was and len(saves) == writes


async def test_tie_points_correct_the_plan_with_the_same_backup_carry_and_undo(opened, tmp_path):  # noqa: F811
    """Four corners tapped on the scan and on the plan: the plan's two scales, everything on it to its same spot on the
    picture, a backup first, the robovac's points staying, and one Undo putting every record back."""
    from tests.engine.test_scan_correct import _CORNERS, _tie
    engine, mdl, ms, cal = await house(opened, tmp_path)
    taken = backups_taken(engine, mdl)
    before = json.loads(everything(engine, mdl, ms, cal))
    pts0 = copy.deepcopy({p["id"]: p for p in cal.data["points"]})
    hand = {"with": "n1", "pairs": _tie(*_CORNERS)}
    p = await _hand_preview(engine, hand, map_id="n1", room="Kitchen")
    assert p["fit"]["factor"] == pytest.approx([0.85, 0.8], abs=1e-4) and p["hand"]["scales"] == "two" and max(p["hand"]["misses_cm"]) < 0.1
    assert p["changes"]["receivers"] == 1 and p["kept"] == {"robovac_points": 1} and p["outline"]["chosen"] is None
    assert (await _hand_apply(engine, hand, room="Kitchen"))["code"] == "pick_outline", "a room traced on the plan: its outline is chosen first"
    out = await _hand_apply(engine, hand, room="Kitchen", outline="rectangle")
    assert out["ok"] is True and out["moved"] == {"rooms": 1, "receivers": 1, "points": 2, "devices": 2, "walls": 1, "beacons": 1, "zones": 2,
                                                  "furniture": 1, "openings": 1}, out
    assert backups(engine) and out["backup_id"] == BACKUP_ID and taken[-1]["n1"]["scale_x_m"] == 10.0
    t = mdl.map_transform("n1")
    assert [t["scale_x_m"], t["scale_y_m"], t["origin_x_m"], t["origin_y_m"]] == pytest.approx([8.5, 6.4, 0.45, 0.5], abs=0.001)
    assert xy(mdl.scanner_positions_m()["AA:BB"]) == pytest.approx(to(2.0, 2.0), abs=0.002)
    assert near(mdl.room_geometry_m()["Kitchen"]["points_m"], [[1.3, 1.3], [4.7, 1.3], [4.7, 3.7], [1.3, 3.7]], 0.002)
    assert {p["id"]: p for p in cal.data["points"]}["cp_r"] == pts0["cp_r"], "the robovac's point stays"
    st = mdl.map_transform("s1")
    assert (st["scale_x_m"], st["scale_y_m"]) == (3.4, 2.8) and (st["origin_x_m"], st["origin_y_m"]) == pytest.approx((1.3, 1.3), abs=0.002)
    led = mdl.data[S.LEDGER]["n1"]
    assert led["hand"] == {"with": "n1", "via": "points", "pairs": [[list(a), list(b), True] for a, b in hand["pairs"]],
                           "map": {"id": "n1", "picture": led["hand"]["map"]["picture"], "robot_map_id": None}}
    assert led["backup_id"] == out["backup_id"]
    info = (await preview(engine))["undo"]
    assert info["map_id"] == "n1" and info["hand"] == {**led["hand"], "changed": False}, "the tie points kept, so the card can open them again"
    back = await undo(engine)
    assert back["ok"] is True and back["left_as_is"] == 0, back
    now = json.loads(everything(engine, mdl, ms, cal))
    assert now == before, [k for k in before if now[k] != before[k]]


async def test_an_overlay_corrects_a_plan_with_no_room_traced(opened, tmp_path):  # noqa: F811
    """No room traced: nothing for the fit to read, but the owner can still lay the scan over the plan. The plan's
    scales and origin change, its drawing keeps its rooms (none), everything on it stays on its spot."""
    engine, mdl, ms, cal = await house(opened, tmp_path)
    ms.get_map("n1")["room_bounds"] = {}
    before = json.loads(everything(engine, mdl, ms, cal))
    assert (await preview(engine))["message"] == S.NO_ROOM
    start = await _hand_preview(engine, {"with": "n1"})
    assert start["hand"]["overlay"] == {"factor": [1.0, 1.0], "turn_rad": 0.0, "at": [0.5, 0.5]}, "no fit and the scan nowhere yet: the picture's middle"
    ov = {"factor": [0.85, 0.8], "turn_rad": 0.0, "at": [0.3, 0.3125]}
    p = await _hand_preview(engine, {"with": "n1", "overlay": ov})
    assert p["ok"] is True and p["room"] is None and p["outline"]["options"] == [] and p["fit"]["factor"] == [0.85, 0.8]
    out = await _hand_apply(engine, {"with": "n1", "overlay": ov})
    assert out["ok"] is True and out["room"] is None, out
    t = mdl.map_transform("n1")
    assert [t["scale_x_m"], t["scale_y_m"], t["origin_x_m"], t["origin_y_m"]] == pytest.approx([8.5, 6.4, 0.45, 0.5], abs=0.001)
    assert ms.get_map("n1")["room_bounds"] == {}
    assert (await undo(engine))["ok"] is True
    now = json.loads(everything(engine, mdl, ms, cal))
    assert now == before, [k for k in before if now[k] != before[k]]


@pytest.mark.parametrize("other", ["rv1", "s2"])
async def test_tied_to_a_measured_map_only_the_scan_moves_and_no_size_changes(opened, tmp_path, other):  # noqa: F811
    from tests.engine.test_scan_correct import _CORNERS, _SCAN_AT
    engine, mdl, ms, cal = await house(opened, tmp_path)
    _measured_maps(mdl, ms)
    before = json.loads(everything(engine, mdl, ms, cal))
    kinds = {m["id"]: m["kind"] for m in (await preview(engine))["maps"]}
    assert kinds == {"n1": "plan", "rv1": "robovac", "s2": "scan"}
    true = lambda x, y: (1.3 + x * math.cos(0.1) - y * math.sin(0.1), 1.3 + x * math.sin(0.1) + y * math.cos(0.1))  # noqa: E731
    hand = {"with": other, "pairs": [[_SCAN_AT(x, y), list(S._frac(mdl.map_transform(other), true(x, y)))] for x, y in _CORNERS]}  # noqa: SLF001
    assert (await _hand_preview(engine, {"with": other, "overlay": {"factor": [1.0, 1.0], "turn_rad": 0.0, "at": [0.5, 0.5]}}))["code"] == "measured"
    p = await _hand_preview(engine, hand)
    assert p["ok"] is True and p["fit"]["how"] == "placed" and p["changes"] == {} and p["hand"]["mode"] == "place"
    assert p["fit"]["turned_deg"] == pytest.approx(math.degrees(0.1), abs=0.05) and max(p["hand"]["misses_cm"]) < 0.1
    sizes = {k: (v["scale_x_m"], v["scale_y_m"]) for k, v in mdl.data["map_transforms"].items()}
    others = {k: copy.deepcopy(v) for k, v in mdl.data["map_transforms"].items() if k != "s1"}
    out = await _hand_apply(engine, hand)
    assert out["ok"] is True and out["moved"] == {} and out["placed"]["with"] in ("Robovac map", "Kitchen again"), out
    assert {k: (v["scale_x_m"], v["scale_y_m"]) for k, v in mdl.data["map_transforms"].items()} == sizes, "no map's size changed"
    assert {k: v for k, v in mdl.data["map_transforms"].items() if k != "s1"} == others, "nothing but the scan moved"
    st = mdl.map_transform("s1")
    assert (st["origin_x_m"], st["origin_y_m"], st["rotation_rad"]) == pytest.approx((1.3, 1.3, 0.1), abs=1e-4)
    assert everything(engine, mdl, ms, cal) != json.dumps(before, sort_keys=True)
    info = (await preview(engine))["undo"]
    assert info["map_id"] == "s1" and info["lined_up_with"] in ("Robovac map", "Kitchen again"), info
    assert (await _hand_apply(engine, hand))["code"] == "already"
    back = await undo(engine, map_id="s1")
    assert back["ok"] is True and back["left_as_is"] == 0, back
    now = json.loads(everything(engine, mdl, ms, cal))
    assert now == before, [k for k in before if now[k] != before[k]]


async def test_a_robovacs_linked_map_counts_as_measured(opened, tmp_path):  # noqa: F811
    engine, mdl, ms, cal = await house(opened, tmp_path)
    _measured_maps(mdl, ms)
    ms.get_map("rv1")["image"]["original_filename"] = "robot.png"
    assert {m["id"]: m["kind"] for m in (await preview(engine))["maps"]}["rv1"] == "plan"
    robots(engine, {"map_id": "rv1"})
    assert {m["id"]: m["kind"] for m in (await preview(engine))["maps"]}["rv1"] == "robovac"


async def test_a_measured_map_that_disagrees_on_size_is_said_and_never_applied(opened, tmp_path):  # noqa: F811
    from tests.engine.test_scan_correct import _CORNERS, _SCAN_AT
    engine, mdl, ms, cal = await house(opened, tmp_path)
    _measured_maps(mdl, ms)
    rv = mdl.map_transform("rv1")
    for big, said in ((1.06, 6.0), (1.02, None)):
        true = lambda x, y: (1.3 + big * x, 1.3 + big * y)  # noqa: E731,B023
        hand = {"with": "rv1", "pairs": [[_SCAN_AT(x, y), list(S._frac(rv, true(x, y)))] for x, y in _CORNERS]}  # noqa: SLF001
        p = await _hand_preview(engine, hand)
        assert p["ok"] is True and p["hand"].get("size_off_pct") == (pytest.approx(said, abs=0.2) if said else None), p["hand"]
        assert p["fit"]["how"] == "placed" and p["changes"] == {}, "a size said, never applied"


async def test_each_picture_offers_its_corners_to_snap_to(opened, tmp_path):  # noqa: F811
    engine, mdl, ms, cal = await house(opened, tmp_path)
    _measured_maps(mdl, ms)
    start = (await _hand_preview(engine, {"with": "n1"}, map_id="n1", room="Kitchen"))["hand"]["corners"]
    scan = ms.get_map("s1")["scan"]
    assert sorted(map(tuple, start["scan"])) == sorted({(round(x, 4), round(y, 4)) for x, y in scan["corners"] + scan["rooms"][0]["points"]})
    assert sorted(map(tuple, start["other"])) == sorted({(0.1, 0.125), (0.5, 0.125), (0.5, 0.5), (0.1, 0.5)}), "the plan's traced room"
    assert (await _hand_preview(engine, {"with": "rv1"}))["hand"]["corners"]["other"] == [], "a robovac's map with no rooms of its own: free taps"
    await engine.data[DOMAIN][DATA_FABRIC].async_correct_room("main", "Robot den", {"type": "poly", "points_m": [[2, 5], [4, 5], [4, 7]]},
                                                              committed_by="external_import")
    got = (await _hand_preview(engine, {"with": "rv1"}))["hand"]["corners"]["other"]
    assert len(got) == 3 and got[0] == pytest.approx(list(S._frac(mdl.map_transform("rv1"), (2, 5))), abs=1e-4), "its own rooms' corners"  # noqa: SLF001


async def test_a_line_up_with_the_robovacs_map_says_when_that_map_has_changed(opened, tmp_path):  # noqa: F811
    from tests.engine.test_scan_correct import _CORNERS, _SCAN_AT
    engine, mdl, ms, cal = await house(opened, tmp_path)
    _measured_maps(mdl, ms)
    robots(engine, {"map_id": "rv1", "robot_map_id": "robot-map-7"})
    true = lambda x, y: (1.3 + x, 1.3 + y)  # noqa: E731
    hand = {"with": "rv1", "pairs": [[_SCAN_AT(x, y), list(S._frac(mdl.map_transform("rv1"), true(x, y)))] for x, y in _CORNERS]}  # noqa: SLF001
    assert (await _hand_apply(engine, hand))["ok"] is True
    led = mdl.data[S.LEDGER]["s1"]["hand"]
    assert led["map"]["robot_map_id"] == "robot-map-7" and led["map"]["id"] == "rv1" and "placement" in led["map"], "kept against the robovac's map"
    assert (await preview(engine))["undo"]["hand"]["changed"] is False
    robots(engine, {"map_id": "rv1", "robot_map_id": "robot-map-8"})            # the robovac mapped the floor again
    assert (await preview(engine))["undo"]["hand"]["changed"] is True
    robots(engine, {"map_id": "rv1", "robot_map_id": "robot-map-7"})
    mdl.data["map_transforms"]["rv1"]["origin_x_m"] += 0.5                  # or its map was lined up again
    assert (await preview(engine))["undo"]["hand"]["changed"] is True
