# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A plan to scale from a room scan or from a plan file of another app: the command maps_scan_create in the engine
(ws_maps.py). The cases of this file came from the legacy file tests/test_plan_file_import.py. The cases of the
legacy files tests/test_scale_nudge.py and tests/test_telemetry_optin_features.py, and the new cases, are in
test_ws_maps_scan_create_part2.py.

The legacy house was the synthetic house of tests/test_plan_build_scale.py through the helper `_house` of
tests/test_scale_nudge.py: a plan "n1" that waits for its scale, and the maps folder in `tmp_path`. The port runs on
the engine's house (ws_fabric_commands.py) with the same plan "n1" put into the real maps store (`scan_house`). The
maps store keeps its pictures in the engine's own data folder. A legacy case that gave the model store other rooms
with `monkeypatch.setattr(mdl, "room_geometry_m", ...)` does the same on the engine's model store. Each file of a
case is made by the helpers of tests/engine/test_plan_file_import.py and tests/engine/test_roomplan_import.py, which
are the legacy helpers of the same names, byte for byte. The field `name` of the command is the name of the
argument of `call`, so each call goes through `scan`, which gives the bridge's default of an empty name.

The case of the furniture layer runs the command and notes the thread that guesses the furniture.
"""
from __future__ import annotations

import base64
import math
import random
import threading
import time
from typing import Any

import pytest

from padspan_engine import commands
from padspan_engine import plan_file_import as PF
from padspan_engine import roomplan_import as RP
from padspan_engine import ws_house3d_import as HI
from padspan_engine import ws_maps as WM

from tests.engine.test_plan_file_import import DXF_HOUSE, EFP, _dxf, _ln, _lw, _room_dxf, _scan_dxf, _text
from tests.engine.test_roomplan_import import _bytes, _room
from tests.engine.ws_maps_commands import SCAN_CREATE, house, maps, model, opened, put_map  # noqa: F401

_N1 = {"id": "n1", "name": "New plan", "floor_id": "main", "image": {"filename": "n1.png", "width": 1000, "height": 800},
       "scale_nudge": True}
_ROOM_4x3 = {"Study": [[0, 0], [4, 0], [4, 3], [0, 3]]}


def scan_house(engine) -> tuple[Any, Any]:
    """The legacy house's plan "n1", which waits for its scale. Gives the maps store and the model store."""
    put_map(engine, _N1)
    return maps(engine), model(engine)


async def scan(engine, **msg: Any) -> dict:
    """The command's result, or {"error": code, "message": sentence} for a refusal. The name defaults to the empty
    name, as the bridge's schema gives it."""
    reply = await commands.run(engine, SCAN_CREATE, {"name": "", **msg})
    if not reply.ok:
        return {"error": reply.code, "message": reply.error}
    return reply.result


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def rooms_are(monkeypatch, mdl, rooms: dict) -> None:
    """The model store's rooms, as a legacy case gave them."""
    monkeypatch.setattr(mdl, "room_geometry_m", lambda: rooms)


def _o(w, d, at=(0.0, 0.0), turn=0.0):
    return {"category": None, "center_m": list(at), "size_m": [w, d], "height_m": None, "angle_deg": turn}


async def test_the_scan_path_refuses_by_the_same_limit(house) -> None:
    """Port of tests/test_plan_file_import.py::test_the_scan_path_refuses_by_the_same_limit."""
    assert WM.SCAN_MAX_WALLS is PF.MAX_WALLS and WM.SCAN_WORDS["too_big"] is PF.TOO_BIG, "one limit, one sentence, shared"
    ms, mdl = scan_house(house)
    n = len(ms.list_maps())
    over = [_ln("WALLS", (k * 10, 0), (k * 10 + 5, 1000)) for k in range(PF.MAX_WALLS + 1)]
    out = await scan(house, floor_id="main", file_base64=b64(_dxf(over, units=4)), name="")
    assert out == {"ok": False, "code": "too_large", "message": PF.TOO_BIG} and len(ms.list_maps()) == n


async def test_a_plan_file_becomes_a_plan_to_scale_with_its_rooms_to_link(house) -> None:
    """Port of tests/test_plan_file_import.py::test_a_plan_file_becomes_a_plan_to_scale_with_its_rooms_to_link."""
    ms, mdl = scan_house(house)
    out = await scan(house, floor_id="main", file_base64=b64(_dxf(DXF_HOUSE)), name="")
    m = out["map"]
    assert out["ok"] is True and out["file"] == "dxf" and out["rooms"] == 2 and out["scale"] == "file"
    assert m["kind"] == "scan" and m["name"] == "DXF plan" and m["scan"]["source"] == "dxf"
    assert {s["what"] for s in out["skipped"]} == {"small_shapes", "thin_shapes", "curves", "annotations", "other"} and m["scan"]["skipped"] == out["skipped"]
    assert [r["name"] for r in m["scan"]["rooms"]] == ["Kitchen", "Living room"]
    t = mdl.map_transform(m["id"])
    # The drawing is 9 m across (the polyline runs to 9 m) and 5.3 m down (the line's 5 m up, the outline 0.3 m
    # below), with half a metre round it.
    assert (t["scale_x_m"], t["scale_y_m"]) == (10.0, 6.3) and t["reference_measurements"][0]["source"] == "scan"
    # The Kitchen's outline on the picture is 4 m of the 10 across.
    k = m["scan"]["rooms"][0]["points"]
    assert round((max(p[0] for p in k) - min(p[0] for p in k)) * t["scale_x_m"], 2) == 4.0


async def test_a_file_with_several_floors_asks_and_a_typed_width_scales_one_with_no_unit(house) -> None:
    """Port of tests/test_plan_file_import.py::test_a_file_with_several_floors_asks_and_a_typed_width_scales_one_with_no_unit."""
    ms, mdl = scan_house(house)
    n = len(ms.list_maps())
    out = await scan(house, floor_id="upstairs", file_base64=b64(EFP.encode()), across="8 m", name="")
    assert out["ok"] is False and out["code"] == "pick_level" and out["levels"] == [{"id": "ground", "name": "Ground"}, {"id": "upper", "name": "Upper"}]
    assert len(ms.list_maps()) == n, "nothing written"
    assert (await scan(house, floor_id="main", file_base64=b64(EFP.encode()), across="lots", name=""))["code"] == "need_size"
    out = await scan(house, floor_id="main", file_base64=b64(EFP.encode()), across="8 m", level="ground", name="")
    assert out["ok"] is True and out["file"] == "easy_floorplan" and out["scale"] == "typed" and out["map"]["name"] == "Easy Floorplan plan"
    t = mdl.map_transform(out["map"]["id"])
    assert (t["scale_x_m"], t["scale_y_m"]) == (9.0, 5.0), "8 m of walls, half a metre round"
    unit = _dxf([_lw([(0, 0), (40, 0), (40, 30), (0, 30)])], units=0)
    assert (await scan(house, floor_id="main", file_base64=b64(unit), name=""))["code"] == "need_size"
    assert (await scan(house, floor_id="main", file_base64=b64(unit), across="4 m", name=""))["ok"] is True


async def test_a_scan_dxf_is_placed_in_the_drawn_room_its_walls_run_round(house, monkeypatch) -> None:
    """Port of tests/test_plan_file_import.py::test_a_scan_dxf_is_placed_in_the_drawn_room_its_walls_run_round. The
    room its walls run round is the scan's one room, so autoplace lays it over the drawn room of that shape."""
    ms, mdl = scan_house(house)
    rooms = {"Spare room": {"floor_id": "main", "points_m": [[20, 13.5], [24, 13.5], [24.01, 10.5], [21.5, 10.5], [21.5, 10], [20, 10]]},
             "Hall": {"floor_id": "main", "points_m": [[24, 10], [26, 10], [26, 18], [24, 18]]}}
    rooms_are(monkeypatch, mdl, rooms)
    out = await scan(house, floor_id="main", file_base64=b64(_dxf(_scan_dxf())), name="")
    assert out["ok"] is True and out["file"] == "dxf" and out["walls"] == 6 and out["rooms"] == 1
    assert out["skipped"] == [{"what": "annotations", "n": 2}]
    # Its furniture for the 3D view (2026-12-20): kinds and heights guessed from the footprints, each saying so. The
    # bed's pillow and the line across it are the bed's, not pieces of their own.
    got = sorted((f["label"], f["recipe"]["kind"], f["recipe"]["height_m"], f.get("height_guessed")) for f in out["map"]["scan"]["furniture"])
    assert got == [("Bed", "bed", 0.55, True), ("Chair", "chair", 0.85, True)], got
    assert out["placed"]["fit"] is True and out["placed"]["room"] == "Spare room", out["placed"]
    assert out["map"]["scan"]["room_pick"] is None, "nothing picked: said so on the record"


async def test_which_room_is_this_is_a_room_drawn_on_the_floor_kept_on_the_record(house, monkeypatch) -> None:
    """Port of tests/test_plan_file_import.py::test_which_room_is_this_is_a_room_drawn_on_the_floor_kept_on_the_record.
    The request's `room` is a key of the model's room_geometry_m drawn on the scan's floor, kept as scan.room_pick.
    Any other is refused plainly with nothing written."""
    ms, mdl = scan_house(house)
    rooms = {"Spare room": {"floor_id": "main", "points_m": [[20, 13.5], [24, 13.5], [24, 10], [20, 10]]},
             "Loft": {"floor_id": "upstairs", "points_m": [[0, 0], [4, 0], [4, 4], [0, 4]]},
             "Hall": {"floor_id": "main", "points_m": []}}
    rooms_are(monkeypatch, mdl, rooms)
    n = len(ms.list_maps())
    for room in ("Nowhere", "Loft", "Hall"):                   # no such room, on another floor, not drawn
        out = await scan(house, floor_id="main", file_base64=b64(_dxf(_scan_dxf())), name="", room=room)
        assert out == {"ok": False, "code": "unknown_room", "message": WM.SCAN_WORDS["room"]} and len(ms.list_maps()) == n, room
    out = await scan(house, floor_id="main", file_base64=b64(_dxf(_scan_dxf())), name="", room="Spare room")
    assert out["ok"] is True and out["map"]["scan"]["room_pick"] == "Spare room"
    assert ms.get_map(out["map"]["id"])["scan"]["room_pick"] == "Spare room", "kept on the map's record"


async def test_a_scan_dxf_goes_into_the_room_picked_even_drawn_too_big_with_the_size_gap_said(house, monkeypatch) -> None:
    """Port of tests/test_plan_file_import.py::test_a_scan_dxf_goes_into_the_room_picked_even_drawn_too_big_with_the_size_gap_said.
    A scan of a spare bedroom onto a SpareBedroom drawn about 14 % and 33 % too big, beside an Office of exactly the
    scan's shape: picked, it goes into SpareBedroom, centred, the ratios said."""
    ms, mdl = scan_house(house)
    shape = [[0.0, 0.0], [4.0, 0.0], [4.01, -3.0], [1.5, -3.0], [1.5, -3.5], [0.0, -3.5]]        # its walls' outline
    cx, cy = RP._centroid(shape)  # noqa: SLF001
    big = [[20 + (x - cx) * 1.14, 10 + (y - cy) * 1.33] for x, y in shape]
    rooms = {"SpareBedroom": {"floor_id": "main", "points_m": big},
             "Office": {"floor_id": "main", "points_m": [[x + 40, y + 10] for x, y in shape]}}
    rooms_are(monkeypatch, mdl, rooms)
    left = await scan(house, floor_id="main", file_base64=b64(_dxf(_scan_dxf())), name="")
    assert left["placed"]["room"] == "Office" and left["placed"]["picked"] is False, "left to PadSpan: the room of its size"
    out = await scan(house, floor_id="main", file_base64=b64(_dxf(_scan_dxf())), name="", room="SpareBedroom")
    p = out["placed"]
    assert p["fit"] is True and p["room"] == "SpareBedroom" and p["picked"] is True and out["map"]["scan"]["room_pick"] == "SpareBedroom", p
    assert p["size_ratio_x"] == pytest.approx(1.14, abs=0.02) and p["size_ratio_y"] == pytest.approx(1.33, abs=0.02) and 0 < p["fit_score"] < 1, p
    kept = ms.get_map(out["map"]["id"])["scan"]["placed"]
    assert kept == p and out["map"]["scan"]["placed"] == p, "the answer's placed kept on the record, same keys (scan.placed)"
    assert ms.get_map(left["map"]["id"])["scan"]["placed"] == left["placed"], "an unpicked placement kept too"
    t = mdl.map_transform(out["map"]["id"])
    c, s = math.cos(t["rotation_rad"]), math.sin(t["rotation_rad"])
    frame = RP.plan_frame(PF.parse_plan_file(_dxf(_scan_dxf())))
    pts = [[q[0] * frame["across_m"], q[1] * frame["down_m"]] for q in out["map"]["scan"]["rooms"][0]["points"]]
    land = [[t["origin_x_m"] + x * c - y * s, t["origin_y_m"] + x * s + y * c] for x, y in pts]
    assert math.dist(RP._centroid(land), RP._centroid(big)) < 0.1, "centred on the room"  # noqa: SLF001


async def test_which_room_is_asked_from_the_scans_label_or_a_near_tie_and_never_answered_for_the_person(house, monkeypatch) -> None:
    """Port of tests/test_plan_file_import.py::test_which_room_is_asked_from_the_scans_label_or_a_near_tie_and_never_answered_for_the_person."""
    ms, mdl = scan_house(house)
    bedroom = b64(_bytes(_room(0.0, 0.0, 4.0, 3.0, sections=[{"label": "bedroom", "center": [2.0, 0.7, 1.5], "story": 0}])))
    sq = lambda x0, w=4.0, d=3.0: {"floor_id": "main", "points_m": [[x0, 0], [x0 + w, 0], [x0 + w, d], [x0, d]]}  # noqa: E731
    n = len(ms.list_maps())
    # The scan says "bedroom". The floor's bedroom is drawn far bigger, so nothing places it: asked, nothing written.
    rooms_are(monkeypatch, mdl, {"SpareBedroom": sq(0, 7, 6), "Kitchen": sq(10, 2, 2)})
    out = await scan(house, floor_id="main", file_base64=bedroom, name="", ask_room=True)
    assert out == {"ok": False, "code": "which_room", "message": WM.SCAN_WORDS["which_room"], "suggest": ["SpareBedroom"],
                   "suggested": "SpareBedroom"} and len(ms.list_maps()) == n, out
    # Answered (a room, or "let PadSpan work it out": sent without ask_room): drawn. The suggestion is said, never taken.
    out = await scan(house, floor_id="main", file_base64=bedroom, name="")
    assert out["ok"] is True and out["suggest"] == ["SpareBedroom"] and out["map"]["scan"]["room_pick"] is None and out["placed"]["fit"] is False
    out = await scan(house, floor_id="main", file_base64=bedroom, name="", room="SpareBedroom", ask_room=True)
    assert out["ok"] is True and out["placed"]["room"] == "SpareBedroom" and out["placed"]["picked"] is True
    # Placed with confidence in a room its label does not point to (a 3 x 3 m Kitchen covers it 0.75): asked.
    rooms_are(monkeypatch, mdl, {"SpareBedroom": sq(0, 7, 6), "Kitchen": sq(10, 3, 3)})
    out = await scan(house, floor_id="main", file_base64=bedroom, name="", ask_room=True)
    assert out["code"] == "which_room" and out["suggested"] == "SpareBedroom" and "near_tie" not in out
    # Placed in the very room its label points to: nothing to ask.
    rooms_are(monkeypatch, mdl, {"Bedroom": sq(0), "Kitchen": sq(10, 3, 3)})
    out = await scan(house, floor_id="main", file_base64=bedroom, name="", ask_room=True)
    assert out["ok"] is True and out["placed"]["room"] == "Bedroom" and out["placed"]["picked"] is False
    # Two rooms alike: a near tie, asked with both named. Drawn without asking, it says so and is not placed.
    plain = b64(_bytes(_room(0.0, 0.0, 4.0, 3.0, sections=[])))
    rooms_are(monkeypatch, mdl, {"Bed 1": sq(0), "Bed 2": sq(10)})
    out = await scan(house, floor_id="main", file_base64=plain, name="", ask_room=True)
    assert out["code"] == "which_room" and sorted(out["near_tie"]) == ["Bed 1", "Bed 2"] and out["suggest"] == [], out
    out = await scan(house, floor_id="main", file_base64=plain, name="")
    assert out["ok"] is True and out["placed"] == {"fit": False, "room": None, "picked": False, "near_tie": True}
    # OpenPlan3D's DXF names no room (its texts are dimensions): nothing to suggest, nothing asked.
    rooms_are(monkeypatch, mdl, {"Bedroom": sq(0, 7, 6)})
    out = await scan(house, floor_id="main", file_base64=b64(_dxf(_scan_dxf())), name="", ask_room=True)
    assert out["ok"] is True and "suggest" not in out


async def test_a_scan_of_several_rooms_is_never_asked_which_room_and_a_room_picked_for_it_is_refused(house, monkeypatch) -> None:
    """Port of tests/test_plan_file_import.py::test_a_scan_of_several_rooms_is_never_asked_which_room_and_a_room_picked_for_it_is_refused.
    Only a scan of one room is asked "Which room is this?" or put into a room picked. One of several is refused with
    a room, nothing written, and placed by autoplace among the floor's rooms without one."""
    ms, mdl = scan_house(house)
    sq = lambda x0, w=4.0, d=3.0: {"floor_id": "main", "points_m": [[x0, 0], [x0 + w, 0], [x0 + w, d], [x0, d]]}  # noqa: E731
    # The same two rooms twice on the floor: it fits both places alike (a near tie with no one room to name).
    rooms_are(monkeypatch, mdl, {"Kitchen": sq(0), "Living room": sq(4), "Kitchen 2": sq(20), "Living room 2": sq(24)})
    two = b64(_dxf([_lw([(0, 0), (4, 0), (4, 3), (0, 3)]), _lw([(4, 0), (8, 0), (8, 3), (4, 3)]),
                    _text(2, 1.5, "Kitchen"), _text(6, 1.5, "Living room")], units=6))
    frame = RP.plan_frame(PF.parse_plan_file(base64.b64decode(two)))
    assert len(frame["rooms"]) == 2 and RP.one_room(frame) is False
    assert RP.autoplace(frame, {k: v["points_m"] for k, v in {"Kitchen": sq(0)}.items()}, room="Kitchen") is None
    n = len(ms.list_maps())
    out = await scan(house, floor_id="main", file_base64=two, name="", room="Kitchen", ask_room=True)
    assert out == {"ok": False, "code": "several_rooms", "message": WM.SCAN_WORDS["several_rooms"]} and len(ms.list_maps()) == n, out
    out = await scan(house, floor_id="main", file_base64=two, name="", ask_room=True)
    assert out["ok"] is True and out["placed"] == {"fit": False, "room": None, "picked": False, "near_tie": True}, out.get("placed")
    assert "suggest" not in out and out["map"]["scan"]["room_pick"] is None, "its labels name rooms, but it is of two"
    # A scan with no room outline is of one room when its walls enclose no more than a room: picked, it goes there.
    walls_only = {"walls": [[[0, 0], [5, 0]], [[5, 0], [5, 4]], [[5, 4], [0, 4]], [[0, 4], [0, 0]]], "rooms": [], "openings": []}
    big = {"walls": [[[0, 0], [20, 0]], [[20, 0], [20, 9]], [[20, 9], [0, 9]], [[0, 9], [0, 0]], [[10, 0], [10, 9]]], "rooms": [], "openings": []}
    assert RP.one_room(walls_only) is True and RP.one_room(big) is False
    assert RP.autoplace(walls_only, {"Den": sq(0, 5.5, 4.4)["points_m"]}, room="Den")["picked"] is True
    assert RP.autoplace(big, {"Den": sq(0, 5.5, 4.4)["points_m"]}, room="Den") is None


async def test_a_floor_whose_rooms_have_no_outline_still_says_the_scan_was_not_placed(house, monkeypatch) -> None:
    """Port of tests/test_plan_file_import.py::test_a_floor_whose_rooms_have_no_outline_still_says_the_scan_was_not_placed."""
    ms, mdl = scan_house(house)
    rooms_are(monkeypatch, mdl, {"Hall": {"floor_id": "main", "points_m": []},
                                 "Round room": {"floor_id": "main", "points_m": [[1, 1], [2, 2]]},
                                 "Loft": {"floor_id": "upstairs", "points_m": [[0, 0], [4, 0], [4, 3], [0, 3]]}})
    out = await scan(house, floor_id="main", file_base64=b64(_dxf(_scan_dxf())), name="")
    assert out["ok"] is True and out["placed"] == {"fit": False, "room": None, "picked": False}, out.get("placed")
    out = await scan(house, floor_id="basement", file_base64=b64(_dxf(_scan_dxf())), name="")
    assert out["ok"] is True and "placed" not in out, "a floor with no rooms at all: nothing to place among"


async def test_a_big_furniture_layer_is_guessed_quickly_and_off_the_event_loop(house, monkeypatch) -> None:
    """Port of tests/test_plan_file_import.py::test_a_big_furniture_layer_is_guessed_quickly_and_off_the_event_loop.
    Every piece was compared with every other on the event loop. Now at most SCAN_GUESS_MAX, each compared only with
    those near it. The command guesses the furniture once, on a worker thread and never on the loop's thread. The
    wrapper notes the thread and runs the real function."""
    rnd = random.Random(1)
    cases = [[{**_o(rnd.uniform(0.3, 2.2), rnd.uniform(0.3, 2.2), (rnd.uniform(0, 60), rnd.uniform(0, 60)), rnd.choice([0, 90, 33]))} for _ in range(2000)],
             [_o(1.6, 2.0, (i * 2.5, 0)) for i in range(500)] + [_o(0.5, 0.5, (i * 0.9, 5)) for i in range(1500)],
             [_o(30, 30, (i * 0.01, 0)) for i in range(2000)]]
    for objs in cases:
        t0 = time.perf_counter()
        HI.scan_furniture({"across_m": 200.0, "down_m": 200.0, "objects": objs})
        assert time.perf_counter() - t0 < 2.0
    assert len(HI.guess_scan_furniture(cases[1])) <= HI.SCAN_GUESS_MAX
    threads: list[int] = []
    real = HI.scan_furniture

    def _noted(frame):
        threads.append(threading.get_ident())
        return real(frame)

    monkeypatch.setattr(HI, "scan_furniture", _noted)
    scan_house(house)
    out = await scan(house, floor_id="main", file_base64=b64(_bytes(_room(0.0, 0.0, 4.0, 3.0))))
    assert out["ok"] is True and len(out["map"]["scan"]["furniture"]) == 1
    assert len(threads) == 1 and threads[0] != threading.get_ident(), "guessed once, on a worker thread"


async def test_a_unit_slip_is_asked_and_read_in_that_unit_only_on_the_press(house, monkeypatch) -> None:
    """Port of tests/test_plan_file_import.py::test_a_unit_slip_is_asked_and_read_in_that_unit_only_on_the_press."""
    ms, mdl = scan_house(house)
    rooms_are(monkeypatch, mdl, {"Study": {"floor_id": "main", "points_m": _ROOM_4x3["Study"]}})
    feet = b64(_room_dxf(4 / 0.3048, 3 / 0.3048, 6))
    n = len(ms.list_maps())
    out = await scan(house, floor_id="main", file_base64=feet, name="", ask_unit=True, ask_room=True)
    assert out == {"ok": False, "code": "unit_slip", "message": WM.SCAN_WORDS["unit_ft"], "unit_slip": "ft"} and len(ms.list_maps()) == n
    kept = await scan(house, floor_id="main", file_base64=feet, name="")
    assert kept["ok"] is True and kept["unit_slip"] == "ft", "drawn as it is when asked not to ask, and said"
    fixed = await scan(house, floor_id="main", file_base64=feet, name="", ask_unit=True, unit_fix="ft")
    t = mdl.map_transform(fixed["map"]["id"])
    assert fixed["ok"] is True and "unit_slip" not in fixed and (t["scale_x_m"], t["scale_y_m"]) == (5.0, 4.0), "4 x 3 m and half a metre round"
    assert fixed["placed"]["room"] == "Study"
    # In inches, a floor too big for a house: refused, and said why it may be. Read in inches, drawn.
    inch = 1 / 0.0254
    big = b64(_dxf([_lw([(0, 0), (12 * inch, 0), (12 * inch, 9 * inch), (0, 9 * inch)]), _lw([(0, 0), (6 * inch, 0), (6 * inch, 9 * inch), (0, 9 * inch)])], units=6))
    out = await scan(house, floor_id="main", file_base64=big, name="", ask_unit=True)
    assert out == {"ok": False, "code": "too_large", "message": WM.SCAN_WORDS["too_big"], "unit_slip": "in"}
    assert (await scan(house, floor_id="main", file_base64=big, name="", unit_fix="in"))["ok"] is True
