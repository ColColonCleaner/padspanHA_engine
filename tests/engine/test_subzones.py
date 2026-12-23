# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Sub-zones (subzones.py, ws_subzones.py): named areas inside a room.

What must hold: off by default, and while off, or on with none added, no
entity is created, no file is read or written and the coordinator's objects
(the positions) are exactly what they were; membership enters only enter_m
inside the edge and leaves only leave_m outside it, each after dwell_s, so a
position jittering on the edge never flaps; away, another floor or no
position counts as out; the admin commands refuse while off; removing one
takes its two entities out of HA's registry; a sub-zone can be made from a
Live Aboard piece's footprint; backups carry the file only once it exists;
positioning never reads any of it.
"""

from __future__ import annotations
import copy

import pytest

from padspan_engine import subzones as SZ


def _tag(x, y, floor="main", label="Alex", **kw):
    return {"kind": "private_ble", "user_label": label, "x_m": x, "y_m": y, "floor_id": floor, "age_s": 1.0, **kw}


BED = {"id": "sz_1", "name": "Bed", "floor_id": "main", "type": "poly",
       "points_m": [[0, 0], [2, 0], [2, 2], [0, 2]], "enter_m": 0.1, "leave_m": 0.3, "dwell_s": 5.0}


def test_evaluate_does_not_touch_objects():
    objs = {"irk:a": _tag(1, 1)}
    before = copy.deepcopy(objs)
    SZ.SubzoneTracker().evaluate({"sz_1": BED}, objs, 0.0, 300.0)
    assert objs == before


# ── Geometry ──────────────────────────────────────────────────────────────────

def test_depth_poly_and_circle():
    assert SZ.depth_m(BED, 1, 1) == pytest.approx(1.0)
    assert SZ.depth_m(BED, 1, 0.2) == pytest.approx(0.2)
    assert SZ.depth_m(BED, 3, 1) == pytest.approx(-1.0)
    circ = {"type": "circle", "cx_m": 0, "cy_m": 0, "r_m": 1}
    assert SZ.depth_m(circ, 0.5, 0) == pytest.approx(0.5)
    assert SZ.depth_m(circ, 2, 0) == pytest.approx(-1.0)


def test_piece_footprint_turned():
    piece = {"x_m": 5, "y_m": 5, "rotation": 90, "recipe": {"width_m": 2, "depth_m": 1}}
    pts = SZ.piece_footprint(piece)
    xs, ys = sorted(p[0] for p in pts), sorted(p[1] for p in pts)
    assert xs[0] == pytest.approx(4.5) and xs[-1] == pytest.approx(5.5)   # turned: depth across x
    assert ys[0] == pytest.approx(4.0) and ys[-1] == pytest.approx(6.0)


def test_piece_footprint_of_a_sectional_sofa_is_its_l_or_u():
    """A sectional sofa (2026-11-30) makes a sub-zone of the L or U it is, as
    live_aboard_pieces.js outlineOf draws it; a straight one, or one with no
    room to be an L, its four corners."""
    def sofa(sectional, w=3.0, d=2.0, rotation=0):
        return {"x_m": 5, "y_m": 5, "rotation": rotation, "recipe": {
            "kind": "sofa", "params": {"sectional": sectional, "run_d_m": 0.9, "return_w_m": 0.9}, "width_m": w, "depth_m": d}}
    assert SZ.piece_footprint(sofa("l_left")) == [[3.5, 4.0], [6.5, 4.0], [6.5, 4.9], [4.4, 4.9], [4.4, 6.0], [3.5, 6.0]]
    assert SZ.piece_footprint(sofa("l_right")) == [[3.5, 4.0], [6.5, 4.0], [6.5, 6.0], [5.6, 6.0], [5.6, 4.9], [3.5, 4.9]]
    assert len(SZ.piece_footprint(sofa("u"))) == 8
    assert len(SZ.piece_footprint(sofa("straight"))) == 4 and len(SZ.piece_footprint(sofa("l_left", d=1.0))) == 4
    assert len(SZ.piece_footprint({"x_m": 0, "y_m": 0, "recipe": {"kind": "sofa", "width_m": 2, "depth_m": 0.9}})) == 4
    # Kept as a sub-zone: a polygon like any other.
    z = SZ.normalise_zone("sz_l", {"name": "Sofa", "floor_id": "main", "type": "poly", "points_m": SZ.piece_footprint(sofa("u"))})
    assert len(z["points_m"]) == 8
    assert SZ.depth_m(z, 5, 5.6) < 0 and SZ.depth_m(z, 5, 4.4) > 0      # the middle in front of the run is out, the run in


def test_normalise_rejects_and_drops():
    with pytest.raises(SZ.ZoneError):
        SZ.normalise_zone("sz_x", {"name": "", "floor_id": "main", "type": "poly", "points_m": BED["points_m"]})
    with pytest.raises(SZ.ZoneError):
        SZ.normalise_zone("sz_x", {"name": "Bed", "floor_id": "main", "type": "poly", "points_m": [[0, 0], [1, 1]]})
    with pytest.raises(SZ.ZoneError):
        SZ.normalise_zone("sz_x", {**BED, "dwell_s": -1})
    data = SZ._normalise_data({"zones": {"sz_1": BED, "sz_bad": {"name": "x"}}})
    assert list(data["zones"]) == ["sz_1"]


# ── Hysteresis and dwell ─────────────────────────────────────────────────────

def test_enter_needs_margin_and_dwell():
    t = SZ.SubzoneTracker()
    z = {"sz_1": BED}
    assert t.evaluate(z, {"k": _tag(1, 0.05)}, 0, 300) == {"sz_1": []}     # inside but not enter_m in
    for now in (10, 12, 14.9):
        assert t.evaluate(z, {"k": _tag(1, 1)}, now, 300) == {"sz_1": []}  # not dwelt yet
    assert t.evaluate(z, {"k": _tag(1, 1)}, 15, 300) == {"sz_1": ["Alex"]}


def test_edge_jitter_never_flaps():
    t = SZ.SubzoneTracker()
    z = {"sz_1": BED}
    t.evaluate(z, {"k": _tag(1, 1)}, 0, 300)
    t.evaluate(z, {"k": _tag(1, 1)}, 5, 300)
    seen = []
    for i in range(40):     # wobbling 0.25 m either side of the edge, every second
        x = 2.25 if i % 2 else 1.75
        seen.append(t.evaluate(z, {"k": _tag(x, 1)}, 6 + i, 300)["sz_1"])
    assert all(s == ["Alex"] for s in seen)


def test_leave_needs_margin_and_dwell():
    t = SZ.SubzoneTracker()
    z = {"sz_1": BED}
    t.evaluate(z, {"k": _tag(1, 1)}, 0, 300)
    t.evaluate(z, {"k": _tag(1, 1)}, 5, 300)
    assert t.evaluate(z, {"k": _tag(2.5, 1)}, 6, 300) == {"sz_1": ["Alex"]}
    assert t.evaluate(z, {"k": _tag(2.5, 1)}, 10.9, 300) == {"sz_1": ["Alex"]}
    assert t.evaluate(z, {"k": _tag(2.5, 1)}, 11, 300) == {"sz_1": []}


@pytest.mark.parametrize("obj", [
    _tag(1, 1, floor="upstairs"), _tag(1, 1, age_s=900.0), _tag(None, None), _tag(1, 1, outside=True), None,
])
def test_away_other_floor_or_no_position_leaves(obj):
    t = SZ.SubzoneTracker()
    z = {"sz_1": BED}
    t.evaluate(z, {"k": _tag(1, 1)}, 0, 300)
    t.evaluate(z, {"k": _tag(1, 1)}, 5, 300)
    objs = {"k": obj} if obj is not None else {}
    assert t.evaluate(z, objs, 6, 300) == {"sz_1": ["Alex"]}
    assert t.evaluate(z, objs, 11, 300) == {"sz_1": []}


def test_unlabelled_ignored():
    t = SZ.SubzoneTracker()
    z = {"sz_1": {**BED, "dwell_s": 0.0}}
    assert t.evaluate(z, {"k": _tag(1, 1, label="")}, 0, 300) == {"sz_1": []}
    assert t.evaluate(z, {"k": {**_tag(1, 1), "kind": "entity"}}, 0, 300) == {"sz_1": []}


# ── A sub-zone's presence sensor: Bluetooth says who, the sensor says when ──

SOFA = {**BED, "id": "sz_2", "name": "Sofa", "room": "Living", "sensor": "binary_sensor.fp2_sofa"}


def test_sensor_optional_and_must_be_a_binary_sensor():
    assert SZ.normalise_zone("sz_1", BED)["sensor"] is None
    assert SZ.normalise_zone("sz_2", SOFA)["sensor"] == "binary_sensor.fp2_sofa"
    for bad in ("light.sofa", "binary_sensor.Sofa", "binary_sensor.x; drop"):
        with pytest.raises(SZ.ZoneError):
            SZ.normalise_zone("sz_2", {**SOFA, "sensor": bad})


def test_sensor_on_adds_tags_in_its_room_only():
    objs = {"a": _tag(5, 5, room="Living"),                      # in the room, position not on the sofa yet
            "b": _tag(5, 5, label="Sam", room="Kitchen"),        # another room
            "c": _tag(5, 5, label="Jo", room="Living", floor="up"),   # another floor
            "d": _tag(5, 5, label="Old", room="Living", age_s=9999.0),  # away
            "e": {"kind": "ble", "room": "Living", "x_m": 5, "y_m": 5, "floor_id": "main"}}  # no label
    zones = {"sz_2": SZ.normalise_zone("sz_2", SOFA)}
    assert SZ.sensor_assist(zones, {"sz_2": []}, objs, {"sz_2": True}, 300.0) == {"sz_2": ["Alex"]}
    assert SZ.sensor_assist(zones, {"sz_2": []}, objs, {"sz_2": False}, 300.0) == {"sz_2": []}


def test_sensor_only_adds_never_removes_and_never_touches_positions():
    objs = {"a": _tag(1, 1, room="Living")}
    before = copy.deepcopy(objs)
    zones = {"sz_2": SZ.normalise_zone("sz_2", SOFA), "sz_1": SZ.normalise_zone("sz_1", BED)}
    out = SZ.sensor_assist(zones, {"sz_2": ["Alex"], "sz_1": ["Alex"]}, objs, {"sz_2": False, "sz_1": True}, 300.0)
    assert out == {"sz_2": ["Alex"], "sz_1": ["Alex"]}        # off keeps the positions' answer; no sensor: untouched
    assert objs == before
