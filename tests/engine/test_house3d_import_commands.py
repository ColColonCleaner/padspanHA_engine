# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Live Aboard P7: the rules of the import preview (ws_house3d_import.house3d_import_preview), on the engine.

The cases came from the legacy file tests/test_house3d_import.py. Each one reads the candidates that the command's
two readers give (preview for a .sh3d, preview_roomplan for a RoomPlan scan) as the legacy case did, and keeps its
legacy name, its docstring and each assertion. The legacy cases of the command itself (the gates, the upload's limits,
what cannot be read, and that it writes nothing) are in tests/engine/test_ws_house3d_import.py, and the cases of the
words that a tool moved are in tests/engine/test_house3d_import.py.

What stays in the legacy file: the command's access rule, schema and registration.
"""
from __future__ import annotations

import math
import re

import pytest

from padspan_engine import house3d_store as HS
from padspan_engine import ws_house3d_import as WI
from tests.engine.test_sh3d_furniture import _FURNISHED, _ROOMS, _home, _make_sh3d

_PIECE_KEYS = {"id", "recipe", "origin", "label", "library_id", "submission_id", "floor_id", "x_m", "y_m", "z_m",
               "rotation", "entity_id", "entity_reg_id"}


# ═══ the candidates ══════════════════════════════════════════════════════════

def test_pieces_are_the_3d_files_own_shape_kind_and_size_only():
    out = WI.preview(_make_sh3d(_home(_ROOMS + _FURNISHED)))
    assert {lv["id"] for lv in out["levels"]} == {"lvl0", "lvl1"}
    ids = list(out["pieces"])
    assert len(set(ids)) == 5 and all(re.fullmatch(r"fur_[0-9a-f]{8}", i) for i in ids)
    for pid, pc in out["pieces"].items():
        assert set(pc) == _PIECE_KEYS and pc["id"] == pid
        assert pc["origin"] == "import" and pc["floor_id"] is None
        assert pc["library_id"] is None and pc["submission_id"] is None
        assert pc["entity_id"] is None and pc["entity_reg_id"] is None
        assert set(pc["recipe"]) == {"kind", "params", "colors", "width_m", "depth_m", "height_m"}
        assert pc["recipe"]["params"] == {} and pc["recipe"]["colors"] == []
        assert 0.0 <= pc["rotation"] < 360.0 and 0.0 <= pc["z_m"] <= 20.0
    by = {pc["label"]: pc for pc in out["pieces"].values()}
    sofa = by["Corner sofa"]
    assert sofa["recipe"] == {"kind": "sofa", "params": {}, "colors": [], "width_m": 2.2, "depth_m": 0.9,
                              "height_m": 0.8}
    assert (sofa["x_m"], sofa["y_m"], sofa["z_m"], sofa["rotation"]) == (2.0, 1.5, 0.0, 180.0)
    assert by["Ceiling light"]["recipe"]["kind"] == "lamp" and by["Ceiling light"]["z_m"] == 2.4
    odd = by["Thingamajig"]
    assert odd["recipe"]["kind"] == "other" and odd["recipe"]["width_m"] == 0.4 and odd["rotation"] == 270.0
    assert (by["Table"]["recipe"]["kind"], by["Chair"]["recipe"]["kind"]) == ("table", "chair")


def test_doors_and_windows_are_the_editors_own_added_openings():
    out = WI.preview(_make_sh3d(_home(_ROOMS + _FURNISHED)))
    ops = out["openings"]
    assert len(ops) == 2
    door_id = next(k for k, v in ops.items() if v["kind"] == "door")
    win_id = next(k for k, v in ops.items() if v["kind"] == "window")
    assert re.fullmatch(r"door_[0-9a-f]{8}", door_id) and re.fullmatch(r"win_[0-9a-f]{8}", win_id)
    door, win = ops[door_id], ops[win_id]
    # The front door: 91.5 cm wide at (250, 400), angle 0 — along +x.
    assert door == {"kind": "door", "floor_id": None, "a_m": [2.042, 4.0], "b_m": [2.958, 4.0], "head_m": 2.08,
                    "hinge": "left", "swing": "in"}
    # The window: 120 cm at (0, 150), a quarter turn — along +y; sill 0.9, head 2.1.
    assert win == {"kind": "window", "floor_id": None, "a_m": [0.0, 0.9], "b_m": [0.0, 2.1], "sill_m": 0.9,
                   "head_m": 2.1}
    assert set(door) == set(HS._ADDED_KEYS["door"]) and set(win) == set(HS._ADDED_KEYS["window"])


def test_given_a_floor_the_openings_pass_the_servers_own_check():
    out = WI.preview(_make_sh3d(_home(_ROOMS + _FURNISHED)))
    changes = {"openings": {k: {**v, "floor_id": "main"} for k, v in out["openings"].items()}}
    saved = HS.apply_edit(HS.empty(), changes)
    assert set(saved["openings"]) == set(out["openings"])


def test_too_narrow_for_a_door_or_a_window_is_left_out_with_its_reason():
    body = """<doorOrWindow name="Cupboard door" x="0" y="0" width="50" depth="2" height="200"/>
      <doorOrWindow name="Slit window" x="0" y="0" width="20" depth="10" height="100" elevation="120"/>
      <doorOrWindow name="Door" x="0" y="0" width="60" depth="10" height="200"/>"""
    out = WI.preview(_make_sh3d(_home(body)))
    assert [v["kind"] for v in out["openings"].values()] == ["door"]
    assert out["report"]["skipped"] == [
        {"name": "Cupboard door", "why": "narrower than a door can be (0.6 m)"},
        {"name": "Slit window", "why": "narrower than a window can be (0.3 m)"}]


def test_the_report_says_what_mapped_to_what_and_what_was_left_out():
    body = _ROOMS + _FURNISHED + '<pieceOfFurniture name="Broken" x="1" y="1" width="0" depth="1" height="1"/>'
    out = WI.preview(_make_sh3d(_home(body)))
    rep = out["report"]
    assert set(rep["pieces"]) == set(out["pieces"]) and set(rep["openings"]) == set(out["openings"])
    by = {r["name"]: r for r in rep["pieces"].values()}
    assert by["Corner sofa"] == {"name": "Corner sofa", "level_id": "lvl0", "word": "sofa", "kind": "sofa"}
    assert by["Thingamajig"] == {"name": "Thingamajig", "level_id": "lvl1", "word": None, "kind": "other"}
    assert by["Table"]["level_id"] == "lvl1" and by["Chair"]["level_id"] == "lvl0"
    door = next(r for r in rep["openings"].values() if r["kind"] == "door")
    assert door == {"name": "Front door", "level_id": "lvl0", "word": "door", "kind": "door", "width_m": 0.915}
    assert rep["skipped"] == [{"name": "Broken", "why": "it has no size"}] and rep["warnings"] == []


def test_a_piece_below_its_floor_or_far_above_is_kept_within_the_files_range():
    body = """<pieceOfFurniture name="Sunk" x="0" y="0" width="10" depth="10" height="10" elevation="-30"/>
      <pieceOfFurniture name="Sky" x="0" y="0" width="10" depth="10" height="10" elevation="9000"/>"""
    out = WI.preview(_make_sh3d(_home(body)))
    assert sorted(pc["z_m"] for pc in out["pieces"].values()) == [0.0, 20.0]


def test_ids_are_unique_across_pieces_and_openings_even_on_a_collision(monkeypatch):
    seq = iter(["aaaaaaaa", "aaaaaaaa", "bbbbbbbb", "cccccccc", "cccccccc", "dddddddd"])
    monkeypatch.setattr(WI.secrets, "token_hex", lambda n: next(seq))
    body = """<pieceOfFurniture name="A" x="0" y="0" width="10" depth="10" height="10"/>
      <pieceOfFurniture name="B" x="0" y="0" width="10" depth="10" height="10"/>
      <doorOrWindow name="Door" x="0" y="0" width="80" depth="10" height="200"/>
      <doorOrWindow name="Door" x="1" y="0" width="80" depth="10" height="200"/>"""
    out = WI.preview(_make_sh3d(_home(body)))
    assert list(out["pieces"]) == ["fur_aaaaaaaa", "fur_bbbbbbbb"]
    assert list(out["openings"]) == ["door_cccccccc", "door_dddddddd"]


def test_a_rotated_opening_keeps_its_width_and_middle():
    body = '<doorOrWindow name="Window" x="300" y="200" width="150" depth="10" height="100" elevation="100" angle="0.5"/>'
    win = next(iter(WI.preview(_make_sh3d(_home(body)))["openings"].values()))
    a, b = win["a_m"], win["b_m"]
    assert math.dist(a, b) == pytest.approx(1.5, abs=0.002)
    assert [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2] == pytest.approx([3.0, 2.0], abs=0.001)
    assert math.atan2(b[1] - a[1], b[0] - a[0]) == pytest.approx(0.5, abs=0.002)


def test_sweet_home_3ds_own_staircase_mark_decides_and_a_mirror_turns_it_right():
    body = ('<pieceOfFurniture name="Escalier droit" x="100" y="100" width="90" depth="300" height="270" '
            'staircaseCutOutShape="M0,0 L90,0 L90,300 L0,300 z" modelMirrored="true"/>'
            '<pieceOfFurniture name="Thing" x="0" y="0" width="10" depth="10" height="10"/>')
    out = WI.preview(_make_sh3d(_home(body)))
    by = {p["label"]: p for p in out["pieces"].values()}
    st = by["Escalier droit"]["recipe"]
    assert st["kind"] == "stairs" and st["params"] == {"shape": "straight", "turn": "right", "style": "closed"}
    assert by["Thing"]["recipe"]["kind"] == "other" and by["Thing"]["recipe"]["params"] == {}


def test_a_roomplan_scans_furniture_and_stairs_come_in_as_candidates():
    """The 3D Import reads a RoomPlan scan too (0.38.184): its objects by
    category, a scan's stairs as stairs with the run along the long side."""
    from tests.engine.test_roomplan_import import _bytes, _room, _wall_tf
    room = _room()
    room["objects"].append({"identifier": "33333333-3333-3333-3333-333333333333", "category": {"stairs": {}},
                            "confidence": {"high": {}}, "dimensions": [3.2, 2.6, 1.0],
                            "transform": _wall_tf(1.0, 1.0, 0, cy=1.3), "parentIdentifier": None,
                            "attributes": {}, "story": 0})
    room["objects"].append({"identifier": "44444444-4444-4444-4444-444444444444", "category": {"refrigerator": {}},
                            "confidence": {"high": {}}, "dimensions": [0.7, 1.8, 0.7],
                            "transform": _wall_tf(3.0, 2.5, 0, cy=0.9), "parentIdentifier": None,
                            "attributes": {}, "story": 0})
    out = WI.preview_roomplan(_bytes(room))
    by = {p["label"]: p for p in out["pieces"].values()}
    assert set(by) == {"Table", "Stairs", "Refrigerator"}
    st = by["Stairs"]
    assert st["recipe"]["kind"] == "stairs" and st["recipe"]["params"]["shape"] == "straight"
    assert (st["recipe"]["width_m"], st["recipe"]["depth_m"]) == (1.0, 3.2) and st["rotation"] == 90.0
    assert (st["x_m"], st["y_m"]) == (1.0, 1.0)
    assert by["Table"]["recipe"]["kind"] == "table" and by["Refrigerator"]["recipe"]["kind"] == "other"
    assert {r["kind"] for r in out["report"]["pieces"].values()} == {"table", "stairs", "other"}


# ═══ a scan's doors, windows and openings (item 25) ══════════════════════════
# They used to be dropped ("the scan's openings carry no heights"): a scan's door, window or opening now comes in as
# Live Aboard's own added opening, its heights measured from the scan's floor, for the preview to put on the house's
# walls. _scanned_room: its zero 1.4 m above the floor, as a real scan's is (the phone's height).

@pytest.mark.parametrize("fmt", ["json", "usdz"])
def test_a_scans_doors_windows_and_openings_come_in_with_their_heights(fmt):
    from tests.engine.test_roomplan_import import _bytes, _scanned_room, _usdz
    room = _scanned_room()
    out = WI.preview_roomplan(_bytes(room) if fmt == "json" else _usdz(room))
    ops, rep = out["openings"], out["report"]["openings"]
    by = {rep[k]["name"]: (k, v) for k, v in ops.items()}
    assert set(by) == {"Door", "Window", "Doorway", "Wall opening"} and set(rep) == set(ops)
    door_id, door = by["Door"]
    assert re.fullmatch(r"door_[0-9a-f]{8}", door_id)
    assert door == {"kind": "door", "floor_id": None, "a_m": [0.55, 0.0], "b_m": [1.45, 0.0], "head_m": 2.0,
                    "hinge": "left", "swing": "in"}
    win_id, win = by["Window"]
    assert re.fullmatch(r"win_[0-9a-f]{8}", win_id)
    assert win == {"kind": "window", "floor_id": None, "a_m": [4.0, 0.4], "b_m": [4.0, 1.6], "sill_m": 1.0, "head_m": 2.0}
    # A plain opening down to the floor: a doorway (no door in it).
    way_id, way = by["Doorway"]
    assert re.fullmatch(r"doorway_[0-9a-f]{8}", way_id)
    assert way == {"kind": "doorway", "floor_id": None, "a_m": [3.0, 3.0], "b_m": [2.0, 3.0], "head_m": 2.1}
    # One with a sill (a pass-through): the one kind with a sill the 3D file keeps, a window.
    hole_id, hole = by["Wall opening"]
    assert re.fullmatch(r"win_[0-9a-f]{8}", hole_id)
    assert hole == {"kind": "window", "floor_id": None, "a_m": [0.0, 2.2], "b_m": [0.0, 0.8], "sill_m": 1.05, "head_m": 1.95}
    assert rep[way_id] == {"name": "Doorway", "level_id": "roomplan", "word": "opening", "kind": "doorway", "width_m": 1.0}
    assert rep[door_id]["word"] == "door" and rep[hole_id]["kind"] == "window" and rep[hole_id]["width_m"] == 1.4
    for k, v in ops.items():
        assert set(v) == set(HS._ADDED_KEYS[v["kind"]]), k
    assert out["report"]["skipped"] == []


def test_given_a_floor_a_scans_openings_pass_the_servers_own_check():
    from tests.engine.test_roomplan_import import _bytes, _scanned_room
    out = WI.preview_roomplan(_bytes(_scanned_room()))
    changes = {"openings": {k: {**v, "floor_id": "main"} for k, v in out["openings"].items()}}
    assert set(HS.apply_edit(HS.empty(), changes)["openings"]) == set(out["openings"]) and len(out["openings"]) == 4


def test_a_scans_opening_too_narrow_or_with_no_floor_to_measure_from_is_left_out_with_its_reason():
    from tests.engine.test_roomplan_import import _bytes, _room, _surface, _wall_tf
    room = _room()
    room["doors"].append(_surface({"door": {"isOpen": False}}, _wall_tf(3.0, 0.0, 0, cy=1.0), [0.5, 2.0, 0]))
    room["openings"] = [_surface({"opening": {}}, _wall_tf(2.0, 3.0, 180, cy=1.0), [0.4, 2.0, 0])]
    out = WI.preview_roomplan(_bytes(room))
    assert sorted(v["kind"] for v in out["openings"].values()) == ["door", "window"]
    assert out["report"]["skipped"] == [{"name": "Door", "why": "narrower than a door can be (0.6 m)"},
                                        {"name": "Wall opening", "why": "narrower than a doorway can be (0.6 m)"}]
    bare = _room(floors=False)
    bare["walls"] = []
    out = WI.preview_roomplan(_bytes(bare))
    assert out["openings"] == {} and len(out["pieces"]) == 1
    assert {s["why"] for s in out["report"]["skipped"]} == {"the scan shows no floor to measure its height from"}
