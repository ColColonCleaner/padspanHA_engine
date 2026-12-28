# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A plan to scale from a room scan or from a plan file of another app: the command maps_scan_create in the engine
(ws_maps.py), second part. The cases of the legacy file tests/test_plan_file_import.py are in
test_ws_maps_scan_create.py, with the house and the helpers that both files use.

Four cases came from the legacy file tests/test_scale_nudge.py, on the same legacy house as the first file. The
port of the case of a scan's places on its picture runs each change of the picture in the engine's maps store. The legacy case of the scan's furniture moved a plan in the model store's
data, and its port moves it in the engine's model store the same way.

One case came from the legacy file tests/test_telemetry_optin_features.py. The legacy case counted each event in
the counters of the bridge's telemetry module. Its port reads the engine's counts (`counting`), which the bridge
takes for the report.

The other cases are new, and each docstring says so. Areas of Home Assistant reach the engine as the input `areas`.
"""
from __future__ import annotations

import base64
import json
import math
from types import SimpleNamespace

import pytest

from padspan_engine import ha_views
from padspan_engine import maps_store as MS
from padspan_engine import plan_file_import as PF
from padspan_engine import roomplan_import as RP
from padspan_engine import ws_house3d_import as HI
from padspan_engine import ws_maps as WM
from padspan_engine.const import DATA_HOUSE3D, DATA_MAPS, DATA_SETTINGS, DOMAIN, NOT_LOADED_MESSAGE

from tests.engine.test_plan_file_import import DXF_HOUSE, EFP, _dxf, _ln, _lw, _scan_dxf
from tests.engine.test_roomplan_import import _bytes, _floor, _room, _usdz
from tests.engine.test_ws_maps_scan_create import b64, rooms_are, scan, scan_house
from tests.engine.ws_maps_commands import counting, house, maps, model, opened  # noqa: F401


# ═══ tests/test_scale_nudge.py ═══════════════════════════════════════════════

async def test_a_room_scan_becomes_a_plan_to_scale_with_nothing_to_measure(house) -> None:
    """Port of tests/test_scale_nudge.py::test_a_room_scan_becomes_a_plan_to_scale_with_nothing_to_measure."""
    ms, mdl = scan_house(house)
    raw = b64(_usdz(_room(0.0, 0.0, 4.0, 3.0)))
    assert (await scan(house, floor_id="__outside__", file_base64=raw))["code"] == "outdoor"
    assert (await scan(house, floor_id="main", file_base64=base64.b64encode(b"not a scan").decode()))["code"] == "unreadable"
    n = len(ms.list_maps())
    out = await scan(house, floor_id="main", file_base64=raw, name="")
    m = out["map"]
    assert out["ok"] is True and (out["rooms"], out["walls"], out["heights_m"]) == (1, 4, [2.5]) and len(ms.list_maps()) == n + 1
    assert m["kind"] == "scan" and m["name"] == "Room scan" and (m["image"]["width"], m["image"]["height"]) == (500, 400)
    assert m["scan"]["rooms"][0]["name"] == "Kitchen" and all(0 <= v <= 1 for p in m["scan"]["rooms"][0]["points"] for v in p)
    # The walls' ends are kept as the corners a drawn room lands on, and the room's outline has its corners on them.
    ends = {tuple(c) for c in m["scan"]["corners"]}
    assert len(ends) == 4 and all(tuple(p) in ends for p in m["scan"]["rooms"][0]["points"]), m["scan"]
    t = mdl.map_transform(m["id"])
    assert (t["scale_x_m"], t["scale_y_m"]) == (5.0, 4.0) and t["reference_measurements"][0]["source"] == "scan"
    assert (ms.maps_dir / m["image"]["filename"]).read_bytes()[:4] == bytes([0x89, 0x50, 0x4E, 0x47])


async def test_a_scans_furniture_is_kept_with_its_plan_and_follows_it(house) -> None:
    """Port of tests/test_scale_nudge.py::test_a_scans_furniture_is_kept_with_its_plan_and_follows_it. The furniture
    a scan saw, as an option to draw, never part of the 3D file."""
    ms, mdl = scan_house(house)
    assert HI.scan_pieces(house) == {}, "no scanned plan, nothing"
    doc = _room(0.0, 0.0, 4.0, 3.0)
    doc["objects"].append({**doc["objects"][0], "category": {"stairs": {}}})          # a scan's stairs are for Furnish, not a guide
    m = (await scan(house, floor_id="main", file_base64=b64(_bytes(doc)), name=""))["map"]
    kept = m["scan"]["furniture"]
    assert len(kept) == 1 and kept[0]["recipe"]["kind"] == "table" and kept[0]["at"] == [0.5, 0.5] and kept[0]["label"] == "Table"
    assert (kept[0]["recipe"]["width_m"], kept[0]["recipe"]["depth_m"], kept[0]["recipe"]["height_m"]) == (1.2, 0.8, 0.75)
    got = HI.scan_pieces(house)
    pid = f"scan_{m['id']}_0"
    assert list(got) == [pid] and (got[pid]["x_m"], got[pid]["y_m"], got[pid]["floor_id"], got[pid]["origin"]) == (2.5, 2.0, "main", "scan")
    # The plan moved: its furniture with it, worked out at the read.
    mdl.data["map_transforms"][m["id"]].update(origin_x_m=10.0, origin_y_m=-4.0)      # as 3D Stack's Save Alignment leaves it
    assert (HI.scan_pieces(house)[pid]["x_m"], HI.scan_pieces(house)[pid]["y_m"]) == (12.5, -2.0)
    assert HI.SCAN_FURNITURE_MAX == 150 and len(HI.scan_furniture({"across_m": 5.0, "down_m": 4.0, "objects": [
        {"category": "chair", "center_m": [1, 1], "size_m": [0.5, 0.5], "height_m": 0.9, "angle_deg": 0}] * 400})) == 150


async def test_a_scans_places_on_its_picture_go_when_the_picture_is_changed_and_a_scan_too_big_is_refused(house) -> None:
    """Port of tests/test_scale_nudge.py::test_a_scans_places_on_its_picture_go_when_the_picture_is_changed_and_a_scan_too_big_is_refused.
    An extend to the left left a table 1.25 m off, and a wall at 1e15 m never returned."""
    m = {"id": "s1", "kind": "scan", "scan": {"furniture": [{"at": [0.5, 0.5]}], "rooms": [{"name": "A"}], "corners": [[0.1, 0.1]], "heights_m": [2.5]}}
    MS._scan_stale(m)  # noqa: SLF001
    assert m["scan"] == {"heights_m": [2.5]}
    MS._scan_stale({"id": "p"})                                           # a plan that is no scan: nothing to do  # noqa: SLF001
    ms, mdl = scan_house(house)
    # A new picture, an extension and its undo, each on a plan that holds the places of a scan.
    plan = (await scan(house, floor_id="main", file_base64=b64(_bytes(_room(0.0, 0.0, 4.0, 3.0)))))["map"]
    places = {k: plan["scan"][k] for k in ("furniture", "rooms", "corners")}
    assert all(places.values()), "the scan holds each kind of place"
    png, w, h = MS.blank_plan_png(2.0, 2.0)
    for change in (lambda: ms.async_replace_image(plan["id"], base64.b64encode(png).decode(), w, h),
                   lambda: ms.async_extend_canvas(plan["id"], 0.2, 0.0, 0.0, 0.0, model_store=mdl),
                   lambda: ms.async_revert_extend(plan["id"], model_store=mdl)):
        ms.get_map(plan["id"])["scan"].update(json.loads(json.dumps(places)))
        assert await change() is not None
        kept = ms.get_map(plan["id"])["scan"]
        assert not set(places) & set(kept) and kept["heights_m"] == [2.5], kept
    far = _room(0.0, 0.0, 4.0, 3.0)
    far["walls"][0]["transform"][12] = 1e9                                # one wall a million kilometres off
    n = len(ms.list_maps())
    out = await scan(house, floor_id="main", file_base64=b64(_bytes(far)), name="")
    assert out["ok"] is False and out["code"] == "too_large" and len(ms.list_maps()) == n
    assert HI.scan_pieces(house) == {}


async def test_a_scan_is_placed_among_the_floors_rooms_and_nothing_else_moves(house, monkeypatch) -> None:
    """Port of tests/test_scale_nudge.py::test_a_scan_is_placed_among_the_floors_rooms_and_nothing_else_moves."""
    ms, mdl = scan_house(house)
    raw = b64(_bytes(_room(0.0, 0.0, 4.0, 3.0)))
    # No room drawn on the floor: the plan starts where every new plan does, and nothing is said of placing.
    rooms_are(monkeypatch, mdl, {})
    out = await scan(house, floor_id="main", file_base64=raw, name="")
    assert out["ok"] is True and "placed" not in out
    # A room of its shape on the floor, elsewhere in the house, and one on another floor that must not be looked at.
    rooms = {"Kitchen": {"floor_id": "main", "points_m": [[20, 10], [24, 10], [24, 13], [20, 13]]},
             "Loft": {"floor_id": "upper", "points_m": [[0, 0], [4, 0], [4, 3], [0, 3]]},
             "Hall": {"floor_id": "main", "points_m": [[24, 10], [26, 10], [26, 18], [24, 18]]}}
    rooms_are(monkeypatch, mdl, rooms)
    before = json.dumps({k: v for k, v in mdl.data.get("map_transforms", {}).items()}, sort_keys=True)
    out = await scan(house, floor_id="main", file_base64=raw, name="")
    p, m = out["placed"], out["map"]
    assert p["fit"] is True and p["room"] == "Kitchen" and p["score"] >= 0.9 and sorted(p["size_scan_m"]) == sorted(p["size_room_m"]) == [3.0, 4.0] and p["picked"] is False
    t = mdl.map_transform(m["id"])
    c, s = math.cos(t["rotation_rad"]), math.sin(t["rotation_rad"])
    mid = [t["origin_x_m"] + 2.5 * c - 2.0 * s, t["origin_y_m"] + 2.5 * s + 2.0 * c]       # the plan's middle (5 x 4 m), in the house
    assert math.dist(mid, [22.0, 11.5]) < 0.15, (t, mid)
    after = {k: v for k, v in mdl.data.get("map_transforms", {}).items() if k != m["id"]}
    assert json.dumps(after, sort_keys=True) == before, "no other plan moved"
    # A floor whose rooms it fits none of: saved, said not placed, left where a new plan starts.
    rooms_are(monkeypatch, mdl, {"Hall": rooms["Hall"]})
    out = await scan(house, floor_id="main", file_base64=raw, name="")
    assert out["ok"] is True and out["placed"] == {"fit": False, "room": None, "picked": False}


# ═══ tests/test_telemetry_optin_features.py ══════════════════════════════════

async def test_a_dxf_scan_that_brought_guessed_boxes_is_counted_when_saved(house, monkeypatch) -> None:
    """Port of tests/test_telemetry_optin_features.py::test_a_dxf_scan_that_brought_guessed_boxes_is_counted_when_saved."""
    ms, mdl = scan_house(house)
    counts = counting(house)
    rooms = {"Spare room": {"floor_id": "main", "points_m": [[20, 13.5], [24, 13.5], [24.01, 10.5], [21.5, 10.5], [21.5, 10], [20, 10]]}}
    rooms_are(monkeypatch, mdl, rooms)
    raw = base64.b64encode(_dxf(_scan_dxf())).decode("ascii")
    assert (await scan(house, floor_id="main", file_base64=raw, name="", room="Nowhere"))["code"] == "unknown_room"
    assert {k[len("scan_guess:"):]: v for k, v in counts.items() if k.startswith("scan_guess:")} == {}, "nothing saved, nothing counted"
    out = await scan(house, floor_id="main", file_base64=raw, name="")
    assert out["ok"] is True
    assert {k[len("scan_guess:"):]: v for k, v in counts.items() if k.startswith("scan_guess:")} == {"scan": 1, "bed": 1, "chair": 1}, counts


# ═══ new cases ═══════════════════════════════════════════════════════════════

async def test_with_no_maps_store_the_command_is_refused(house) -> None:
    """New. With no maps store the command is refused with the sentence of a store that is not loaded."""
    house.data[DOMAIN].pop(DATA_MAPS)
    assert await scan(house, floor_id="main", file_base64=b64(_dxf(DXF_HOUSE))) == {"error": "no_maps_store", "message": NOT_LOADED_MESSAGE}


async def test_a_file_too_large_or_a_width_out_of_range_is_answered_and_nothing_is_written(house, monkeypatch) -> None:
    """New. A file over SCAN_MAX_B64 characters of base64, and a typed width of zero or over SCAN_MAX_M, each answer
    ok false with their sentence, and nothing is read or written."""
    ms, mdl = scan_house(house)
    n = len(ms.list_maps())
    read: list = []
    monkeypatch.setattr(PF, "parse_plan_file", lambda *a, **k: read.append(a))
    over = "A" * (WM.SCAN_MAX_B64 + 1)
    assert await scan(house, floor_id="main", file_base64=over) == {"ok": False, "code": "too_large", "message": WM.SCAN_WORDS["too_large"]}
    width = {"ok": False, "code": "need_size", "message": WM.SCAN_WORDS["width"]}
    for typed in ("0 m", "201 m"):
        assert await scan(house, floor_id="main", file_base64=b64(EFP.encode()), across=typed) == width, typed
    assert read == [] and len(ms.list_maps()) == n
    monkeypatch.undo()
    out = await scan(house, floor_id="main", file_base64=b64(EFP.encode()), across="200 m", level="ground")
    assert out["ok"] is False and out["code"] == "too_large", "200 m of walls and half a metre round is past the limit"
    out = await scan(house, floor_id="main", file_base64=b64(EFP.encode()), across="199 m", level="ground")
    assert out["ok"] is True and model(house).map_transform(out["map"]["id"])["scale_x_m"] == 200.0, "the limit itself"


async def test_a_width_with_no_unit_is_feet_with_the_setting_on(house) -> None:
    """New. With the setting units_feet on, a typed width with no unit is read in feet (plan_ai_write.feet_on)."""
    ms, mdl = scan_house(house)
    house.data[DOMAIN][DATA_SETTINGS].data["units_feet"] = True
    out = await scan(house, floor_id="main", file_base64=b64(EFP.encode()), across="20", level="ground")
    t = mdl.map_transform(out["map"]["id"])
    assert out["ok"] is True and t["scale_x_m"] == pytest.approx(20 * 0.3048 + 1, abs=0.01), t


async def test_an_easy_floorplan_room_linked_to_an_area_takes_the_areas_name(house) -> None:
    """New. The file's room linked to the area "kitchen" is named as Home Assistant names that area. With no such
    area, the file's own name stays."""
    ms, mdl = scan_house(house)
    out = await scan(house, floor_id="main", file_base64=b64(EFP.encode()), across="8 m", level="ground")
    assert [r["name"] for r in out["map"]["scan"]["rooms"]] == ["Cooking", "Lounge"]
    ha_views.apply_input(house, "areas", {"areas": [{"id": "kitchen", "name": "Galley"}, {"id": "den", "name": "Den"}], "floors": []})
    out = await scan(house, floor_id="main", file_base64=b64(EFP.encode()), across="8 m", level="ground")
    assert [r["name"] for r in out["map"]["scan"]["rooms"]] == ["Galley", "Lounge"] and out["named"] is True


async def test_a_file_with_no_walls_is_empty_and_writes_nothing(house) -> None:
    """New. A scan whose walls and floors are gone reads, and has nothing to draw: the answer is empty, and no plan
    is made."""
    ms, mdl = scan_house(house)
    doc = _room()
    doc["walls"], doc["floors"] = [], []
    n = len(ms.list_maps())
    assert await scan(house, floor_id="main", file_base64=b64(_bytes(doc))) == {"ok": False, "code": "empty", "message": WM.SCAN_WORDS["empty"]}
    assert len(ms.list_maps()) == n


async def test_a_file_that_asks_for_its_width_says_why(house) -> None:
    """New. A DXF with no unit is refused with the reader's code, sentence and reason, and no levels."""
    scan_house(house)
    unit = _dxf([_lw([(0, 0), (40, 0), (40, 30), (0, 30)])], units=0)
    with pytest.raises(PF.PlanFileError) as err:
        PF.parse_plan_file(unit)
    out = await scan(house, floor_id="main", file_base64=b64(unit))
    assert out == {"ok": False, "code": "need_size", "message": str(err.value), "why": "dxf_no_unit"}


async def test_a_reader_that_refuses_or_fails_is_answered_and_nothing_is_written(house, monkeypatch) -> None:
    """New. A refusal of the room scan's reader is answered with its own code and sentence. Any other fault of the
    reading is answered as a file that could not be read. No plan is made in either case."""
    ms, mdl = scan_house(house)
    n = len(ms.list_maps())

    def refuse(*a, **k):
        raise RP.RoomPlanParseError("Not a scan of a room.", "not_scan")

    def fail(*a, **k):
        raise ValueError("a fault of the reader")

    monkeypatch.setattr(PF, "parse_plan_file", refuse)
    assert await scan(house, floor_id="main", file_base64=b64(b"x")) == {"ok": False, "code": "not_scan", "message": "Not a scan of a room."}
    monkeypatch.setattr(PF, "parse_plan_file", fail)
    assert await scan(house, floor_id="main", file_base64=b64(b"x")) == {"ok": False, "code": "unreadable", "message": "This file could not be read."}
    assert len(ms.list_maps()) == n


async def test_a_name_is_kept_and_the_answer_and_the_record_say_what_the_file_gave(house) -> None:
    """New. A typed name is the plan's name. The answer says the file's kind, its warnings, whether its rooms are
    named, and its scale. The record keeps the walls' ends, the heights, the source, what was left out and the room
    picked."""
    ms, mdl = scan_house(house)
    raw = _dxf(_scan_dxf())
    parsed = PF.parse_plan_file(raw)
    out = await scan(house, floor_id="main", file_base64=b64(raw), name="  Den  ")
    m = out["map"]
    assert out["ok"] is True and m["name"] == "Den" and m["floor_id"] == "main" and m["image"]["filename"]
    assert out["warnings"] == parsed["warnings"] and out["warnings"], out["warnings"]
    assert out["named"] is False and out["file"] == "dxf" and out["scale"] == "file" and "unit_slip" not in out
    rec = ms.get_map(m["id"])["scan"]
    frame = RP.plan_frame(parsed)
    ends = {(round(e[0] / frame["across_m"], 4), round(e[1] / frame["down_m"], 4)) for w in frame["walls"] for e in w}
    assert {tuple(c) for c in rec["corners"]} == ends and len(rec["corners"]) == len(ends)
    assert rec["heights_m"] == [] and rec["source"] == "dxf" and rec["skipped"] == parsed["skipped"] and rec["room_pick"] is None
    assert rec["placed"] is None and "placed" not in out, "a floor with no rooms: placed is None on the record"
    named = await scan(house, floor_id="main", file_base64=b64(_dxf(DXF_HOUSE)))
    assert named["named"] is True and named["map"]["name"] == "DXF plan"


async def test_the_scale_is_measured_across_the_whole_picture(house) -> None:
    """New. The plan's scale is written as one measurement across the middle of the picture, its length the frame's
    width, with the picture's pixels per metre, on the plan's floor."""
    ms, mdl = scan_house(house)
    raw = _bytes(_room(0.0, 0.0, 4.0, 3.0))
    out = await scan(house, floor_id="upstairs", file_base64=b64(raw))
    t = mdl.map_transform(out["map"]["id"])
    [ref] = t["reference_measurements"]
    assert (ref["p1"], ref["p2"], ref["distance_m"], ref["angle_deg"], ref["source"]) == ([0.0, 0.5], [1.0, 0.5], 5.0, 0, "scan")
    assert ref["px_per_meter"] == round(out["map"]["image"]["width"] / 5.0 * 100) / 100 and len(ref["date"]) == 10
    assert (t["scale_x_m"], t["scale_y_m"], t["floor_id"]) == (5.0, 4.0, "upstairs")


async def test_a_unit_slip_without_ask_unit_or_with_no_slip_is_drawn(house, monkeypatch) -> None:
    """New. ask_unit asks only when the file has a slip: a file with none is drawn as it is."""
    ms, mdl = scan_house(house)
    rooms_are(monkeypatch, mdl, {"Study": {"floor_id": "main", "points_m": [[0, 0], [4, 0], [4, 3], [0, 3]]}})
    out = await scan(house, floor_id="main", file_base64=b64(_bytes(_room(0.0, 0.0, 4.0, 3.0))), ask_unit=True)
    assert out["ok"] is True and "unit_slip" not in out


async def test_the_3d_houses_openings_on_the_floor_are_the_doors_autoplace_reads(house, monkeypatch) -> None:
    """New. The 3D house's openings on the scan's floor, each with both ends, reach autoplace as its doors. An
    opening of another floor, or with an end missing, does not."""
    ms, mdl = scan_house(house)
    rooms_are(monkeypatch, mdl, {"Kitchen": {"floor_id": "main", "points_m": [[20, 10], [24, 10], [24, 13], [20, 13]]}})
    house.data[DOMAIN][DATA_HOUSE3D] = SimpleNamespace(data={"openings": {
        "o1": {"floor_id": "main", "a_m": [20, 11], "b_m": [20, 12]},
        "o2": {"a_m": [22, 10], "b_m": [23, 10]},                         # no floor: the main floor
        "o3": {"floor_id": "upper", "a_m": [1, 1], "b_m": [2, 1]},
        "o4": {"floor_id": "main", "a_m": [1, 1]},
        "o5": "not an opening"}})
    seen: list = []
    real = RP.autoplace

    def spy(frame, rooms, openings=None, **kw):
        seen.append(openings)
        return real(frame, rooms, openings, **kw)

    monkeypatch.setattr(RP, "autoplace", spy)
    out = await scan(house, floor_id="main", file_base64=b64(_bytes(_room(0.0, 0.0, 4.0, 3.0))))
    assert out["ok"] is True and seen == [[[[20, 11], [20, 12]], [[22, 10], [23, 10]]]], seen
    house.data[DOMAIN][DATA_HOUSE3D] = SimpleNamespace(data={})
    await scan(house, floor_id="main", file_base64=b64(_bytes(_room(0.0, 0.0, 4.0, 3.0))))
    assert seen[-1] is None, "no opening: autoplace gets None"


async def test_a_file_the_reader_takes_with_more_walls_than_the_limit_is_too_big(house) -> None:
    """New. A DXF whose lines are on the layer "0", one more than SCAN_MAX_WALLS, is read whole by the reader. The
    command then refuses it by its own limit of walls, and no plan is made."""
    ms, mdl = scan_house(house)
    raw = _dxf([_ln("0", (k * 10, 0), (k * 10 + 5, 1000)) for k in range(WM.SCAN_MAX_WALLS + 1)], units=4)
    assert len(PF.parse_plan_file(raw)["walls"]) == WM.SCAN_MAX_WALLS + 1, "the reader does not refuse it"
    n = len(ms.list_maps())
    out = await scan(house, floor_id="main", file_base64=b64(raw))
    assert out["ok"] is False and out["code"] == "too_large" and out["message"] == WM.SCAN_WORDS["too_big"], out
    assert len(ms.list_maps()) == n


async def test_a_room_corner_near_a_wall_end_is_put_on_it_and_one_further_off_is_not(house) -> None:
    """New. A scan's floor outline that runs 0.18 m outside its walls on each side has each corner within
    SCAN_CORNER_M of a wall end, so the record's room has its corners on the wall ends. An outline 0.3 m outside is
    further off than SCAN_CORNER_M, and its corners stay where the scan put them."""
    scan_house(house)
    for grow, on_ends in ((0.18, True), (0.3, False)):
        doc = _room()
        doc["floors"] = [_floor(-grow, -grow, 4 + 2 * grow, 3 + 2 * grow)]
        rec = (await scan(house, floor_id="main", file_base64=b64(_bytes(doc))))["map"]["scan"]
        ends = {tuple(c) for c in rec["corners"]}
        points = [tuple(p) for p in rec["rooms"][0]["points"]]
        assert len(points) == 4 and all((p in ends) is on_ends for p in points), (grow, points, ends)
