"""Plan files from other apps (plan_file_import.py): Easy Floorplan card YAML, DXF and Floorplanner's FML, read into
the room scan's contract and drawn by Mapping → Upload's scan path (ws_maps.ws_maps_scan_create) as a plan to scale
whose rooms are outlines a Home Assistant room can take.

Every file here is small and made for these tests in the structure each format documents (sources in
plan_file_import.py's docstring): a demo house, never anyone's real one. Each format: its rooms, its scale, what was
left out and said, and a malformed file. Then the websocket path: a plan saved to scale with its rooms kept, a file
with several floors asking which, a width typed for a file with no unit, a RoomPlan scan unchanged, and the panel's
words and counters.
"""
from __future__ import annotations
import io
import json
import math
import zipfile

import pytest

from padspan_engine import plan_file_import as PF


def _skipped(parsed: dict) -> dict:
    return {s["what"]: s["n"] for s in parsed["skipped"]}


def _box(points: list) -> tuple[float, float]:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return round(max(xs) - min(xs), 3), round(max(ys) - min(ys), 3)


# ── Easy Floorplan ────────────────────────────────────────────────────────────────────────────────────────────────

EFP = """\
type: custom:easy-floorplan-card
title: Demo house
width: 1000
height: 600
floors:
  - id: ground
    name: Ground
    haFloor: main
    walls:
      - { id: w1, x1: 100, y1: 100, x2: 900, y2: 100 }
      - { id: w2, x1: 900, y1: 100, x2: 900, y2: 500 }
      - { id: w3, x1: 900, y1: 500, x2: 100, y2: 500 }
      - { id: w4, x1: 100, y1: 500, x2: 100, y2: 100 }
      - { id: w5, x1: 500, y1: 100, x2: 500, y2: 500 }
      - { id: broken, x1: 100 }
    openings:
      - { id: d1, type: door, 'x': 500, 'y': 300, length: 80, angle: 90 }
      - { id: win1, type: window, 'x': 300, 'y': 100, length: 120, angle: 0 }
      - { id: sky1, type: skylight, 'x': 700, 'y': 300, length: 100, width: 60, angle: 0 }
    areas:
      - id: a1
        name: Cooking
        haArea: kitchen
        points: [{ 'x': 100, 'y': 100 }, { 'x': 500, 'y': 100 }, { 'x': 500, 'y': 500 }, { 'x': 100, 'y': 500 }]
      - id: a2
        name: Lounge
        points: [{ 'x': 500, 'y': 100 }, { 'x': 900, 'y': 100 }, { 'x': 900, 'y': 500 }, { 'true': 500, 'x': 500 }]
      - id: a3
        name: Nothing
        points: [{ 'x': 1, 'y': 1 }]
    items:
      - { id: i1, entity: light.demo_lamp, 'x': 240, 'y': 200, kind: light }
      - { id: i2, entity: sensor.demo_temperature, 'x': 700, 'y': 380 }
    furniture:
      - { id: f1, type: sofa, 'x': 250, 'y': 420, w: 170, h: 72 }
    texts:
      - { id: t1, 'x': 500, 'y': 60, text: Demo, size: 22 }
  - id: upper
    name: Upper
    walls:
      - { id: u1, x1: 100, y1: 100, x2: 600, y2: 100 }
      - { id: u2, x1: 600, y1: 100, x2: 600, y2: 400 }
"""


def test_easy_floorplan_rooms_walls_doors_and_the_area_link():
    p = PF.parse_plan_file(EFP.encode(), across_m=8.0, floor_id="main", area_names={"kitchen": "Kitchen"})
    assert p["file"] == "easy_floorplan" and p["level"] == "ground" and p["scale"] == "typed"
    # The room linked to a Home Assistant area is named as that area; the other keeps its own name.
    assert [r["name"] for r in p["rooms"]] == ["Kitchen", "Lounge"]
    assert _box(p["rooms"][0]["points_m"]) == (4.0, 4.0), "800 canvas units typed as 8 m: 0.01 m a unit"
    assert len(p["walls"]) == 5 and p["walls"][0] == {"a_m": [1.0, 1.0], "b_m": [9.0, 1.0]}
    kinds = sorted(o["kind"] for o in p["openings"])
    assert kinds == ["door", "window"]
    door = next(o for o in p["openings"] if o["kind"] == "door")
    assert sorted([door["a_m"][1], door["b_m"][1]]) == [2.6, 3.4] and door["a_m"][0] == door["b_m"][0] == 5.0


def test_easy_floorplan_says_what_it_left_out():
    p = PF.parse_plan_file(EFP.encode(), across_m=8.0, floor_id="main")
    assert _skipped(p) == {"devices": 2, "furniture": 1, "annotations": 1, "bad": 2, "other": 1}
    assert [s["what"] for s in p["skipped"]] == [k for k in PF.SKIP_KINDS if k in _skipped(p)], "always in one order"


def test_easy_floorplan_scale_from_the_doors_or_asked_for():
    p = PF.parse_plan_file(EFP.encode(), floor_id="main")
    assert p["scale"] == "doors" and _box(p["rooms"][0]["points_m"]) == (4.25, 4.25), "an 80-unit door taken as 0.85 m"
    no_doors = EFP.replace("type: door", "type: passage")
    with pytest.raises(PF.PlanFileError) as e:
        PF.parse_plan_file(no_doors.encode(), floor_id="main")
    assert e.value.code == "need_size"


def test_easy_floorplan_with_several_floors_asks_which_unless_one_is_linked():
    with pytest.raises(PF.PlanFileError) as e:
        PF.parse_plan_file(EFP.encode(), across_m=8.0, floor_id="upstairs")
    assert e.value.code == "pick_level" and [lv["id"] for lv in e.value.levels] == ["ground", "upper"]
    p = PF.parse_plan_file(EFP.encode(), across_m=5.0, level="upper")
    assert p["level"] == "upper" and not p["rooms"] and len(p["walls"]) == 2
    assert p["warnings"] == ["No rooms with a usable outline were found in this file"]


def test_easy_floorplan_found_in_a_whole_dashboard_and_as_json():
    card = EFP.replace("\n", "\n        ")
    dash = "views:\n  - title: Home\n    cards:\n      - type: entities\n        entities: [light.demo_lamp]\n      - " + card
    assert PF.parse_plan_file(dash.encode(), across_m=8.0, floor_id="main")["level"] == "ground"
    import yaml
    as_json = json.dumps(yaml.safe_load(EFP)).encode()
    assert PF.parse_plan_file(as_json, across_m=8.0, floor_id="main")["file"] == "easy_floorplan"


def test_easy_floorplan_one_floor_at_the_top_level():
    one = "type: custom:easy-floorplan-card\nwalls:\n  - { x1: 0, y1: 0, x2: 400, y2: 0 }\n  - { x1: 400, y1: 0, x2: 400, y2: 300 }\n" \
          "areas:\n  - { name: Den, points: [{x: 0, y: 0}, {x: 400, y: 0}, {x: 400, y: 300}, {x: 0, y: 300}] }\n"
    p = PF.parse_plan_file(one.encode(), across_m=4.0)
    assert p["level"] == "plan" and [r["name"] for r in p["rooms"]] == ["Den"] and _box(p["rooms"][0]["points_m"]) == (4.0, 3.0)


@pytest.mark.parametrize("bad, code", [
    (b"walls: [ {x1: 1", "unreadable"),                         # broken YAML
    (b"not a plan at all", "unreadable"),                       # plain words
    (b"type: entities\nentities: [light.demo_lamp]\n", "not_scan"),  # YAML, but no Easy Floorplan card
    (b"type: custom:easy-floorplan-card\nwalls: []\n", "empty"),
])
def test_easy_floorplan_malformed(bad, code):
    with pytest.raises(PF.PlanFileError) as e:
        PF.parse_plan_file(bad, across_m=8.0)
    assert e.value.code == code


# ── DXF ───────────────────────────────────────────────────────────────────────────────────────────────────────────

def _dxf(entities: list[list], units: int | None = 4) -> bytes:
    """An ASCII DXF: a header with $INSUNITS (None: no header) and these entities, each a list of (code, value)."""
    out = ["999", "demo drawing"]
    if units is not None:
        out += ["0", "SECTION", "2", "HEADER", "9", "$INSUNITS", "70", str(units), "0", "ENDSEC"]
    out += ["0", "SECTION", "2", "ENTITIES"]
    for ent in entities:
        for code, value in ent:
            out += [str(code), str(value)]
    out += ["0", "ENDSEC", "0", "EOF"]
    return ("\r\n".join(out) + "\r\n").encode()


def _lw(points, closed=True, **extra):
    ent = [(0, "LWPOLYLINE"), (8, "ROOMS"), (90, len(points)), (70, 1 if closed else 0)]
    for x, y in points:
        ent += [(10, x), (20, y)]
    return ent + list(extra.items())


def _text(x, y, words, kind="TEXT"):
    return [(0, kind), (8, "NAMES"), (10, x), (20, y), (1, words)]


# Two of its lines are on a layer named WALLS, a tenth of its drawing: it reads as any DXF (plan_file_import._walls_layer),
# closed shapes rooms, lines walls.
DXF_HOUSE = [
    _lw([(0, 0), (4000, 0), (4000, 3000), (0, 3000)]),            # 4 m x 3 m
    _lw([(4000, 0), (7000, 0), (7000, 3000), (4000, 3000)]),      # 3 m x 3 m
    _text(2000, 1500, "Kitchen"), _text(2000, 1200, "12.0 m²"),
    [(0, "MTEXT"), (8, "NAMES"), (10, 5500), (20, 1500), (1, "{\\fArial;Living}\\Proom")],
    [(0, "LINE"), (8, "WALLS"), (10, 0), (20, 3000), (11, 0), (21, 5000)],
    _lw([(100, 100), (400, 100), (400, 400), (100, 400)]),        # 0.09 m²: no room
    _lw([(0, -300), (7000, -300), (7000, -100), (0, -100)]),      # 7 m x 0.2 m: a wall drawn as an outline
    [(0, "CIRCLE"), (8, "FURN"), (10, 1000), (20, 1000), (40, 300)],
    _text(9000, 9000, "Title block"),
    [(0, "POLYLINE"), (8, "WALLS"), (66, 1), (70, 0), (0, "VERTEX"), (10, 7000), (20, 0), (0, "VERTEX"), (10, 9000), (20, 0), (42, 0.5), (0, "SEQEND")],
]


def test_dxf_closed_polylines_are_rooms_named_by_their_text():
    p = PF.parse_plan_file(_dxf(DXF_HOUSE))
    assert p["file"] == "dxf" and p["scale"] == "file"
    assert [r["name"] for r in p["rooms"]] == ["Kitchen", "Living room"]
    assert _box(p["rooms"][0]["points_m"]) == (4.0, 3.0) and _box(p["rooms"][1]["points_m"]) == (3.0, 3.0), "millimetres"
    # Turned over: a DXF's y runs up, a plan's down, so the line drawn upward from the rooms' top runs to y = -5.
    assert {"a_m": [0.0, -3.0], "b_m": [0.0, -5.0]} in p["walls"]
    # The two rooms' shared edge is one wall, not two: 4 + 4 - 1 room edges, the line, the outline's 4, the polyline.
    assert len(p["walls"]) == 7 + 1 + 4 + 1


def test_dxf_says_what_it_left_out():
    p = PF.parse_plan_file(_dxf(DXF_HOUSE))
    assert _skipped(p) == {"small_shapes": 1, "thin_shapes": 1, "curves": 1, "annotations": 1, "other": 1}


@pytest.mark.parametrize("units, per_m", [(6, 1.0), (5, 100.0), (4, 1000.0), (2, 1 / 0.3048), (1, 1 / 0.0254)])
def test_dxf_units_from_the_header(units, per_m):
    w, d = 4 * per_m, 3 * per_m
    p = PF.parse_plan_file(_dxf([_lw([(0, 0), (w, 0), (w, d), (0, d)])], units=units))
    assert _box(p["rooms"][0]["points_m"]) == (4.0, 3.0)


def test_dxf_with_no_unit_asks_for_the_width():
    rooms = [_lw([(0, 0), (40, 0), (40, 30), (0, 30)]), _lw([(40, 0), (100, 0), (100, 30), (40, 30)])]
    for units in (None, 0):
        with pytest.raises(PF.PlanFileError) as e:
            PF.parse_plan_file(_dxf(rooms, units=units))
        assert e.value.code == "need_size"
    p = PF.parse_plan_file(_dxf(rooms, units=0), across_m=10.0)
    assert p["scale"] == "typed" and _box(p["rooms"][0]["points_m"]) == (4.0, 3.0)


@pytest.mark.parametrize("data", [
    b"0\r\nSECTION\r\n2\r\nENTITIES\r\nnot a code\r\nLINE\r\n",      # a value where a group code belongs
    b"AutoCAD Binary DXF\r\n\x1a\x00rest",                         # binary DXF
    b"AC1032\x00\x00rest of a dwg",                                # a DWG
])
def test_dxf_malformed(data):
    with pytest.raises(PF.PlanFileError) as e:
        PF.parse_plan_file(data)
    assert e.value.code == "unreadable" and ("DXF" in str(e.value) or "DWG" in str(e.value))


def test_dxf_with_nothing_to_draw():
    with pytest.raises(PF.PlanFileError) as e:
        PF.parse_plan_file(_dxf([_text(0, 0, "Only words")]))
    assert e.value.code == "empty"


# ── DXF layers that say what they hold (2026-12-18: the first real LiDAR scan, a RoomPlan app's DXF) ──────────────────

@pytest.mark.parametrize("name, role", [
    ("WALLS", "walls"), ("WALL-CENTERLINES", "centerlines"), ("DOORS", "doors"), ("WINDOWS", "windows"),
    ("FURNITURE", "furniture"), ("DIMENSIONS", "annotations"), ("DOORS_HIDDEN", "doors"), ("MEASUREMENTS", "annotations"),
    ("Poly-Walls", "walls"), ("Poly-Doors", "doors"), ("Poly-Openings", "openings"), ("Poly-DimensionsExterior", "annotations"),
    ("A-WALL", "walls"), ("A-WALL-FULL", "walls"), ("A-WALL-CNTR", "centerlines"), ("A-DOOR-IDEN", "doors"),
    ("A-GLAZ", "windows"), ("A-FURN-FREE", "furniture"), ("A-ANNO-DIMS", "annotations"), ("A-WALL-DIMS", "annotations"),
    ("MURS", "walls"), ("FENETRES", "windows"), ("Fenêtres", "windows"), ("MEUBELEN", "furniture"), ("M_B_Wand_TR", "walls"),
    ("0", None), ("PLAN", None), ("ROOMS", None), ("Poly-RoomLabels", None), ("A-AREA-IDEN", None), ("Poly-Compass", None),
])
def test_a_layer_says_what_it_holds_by_the_words_in_its_name(name, role):
    assert PF.layer_role(name) == role


def _ln(layer, a, b):
    return [(0, "LINE"), (8, layer), (10, a[0]), (20, a[1]), (11, b[0]), (21, b[1])]


def _pl(layer, points, closed=False, dashed=False):
    ent = [(0, "LWPOLYLINE"), (8, layer)] + ([(6, "DASHED")] if dashed else []) + [(90, len(points)), (70, 1 if closed else 0)]
    for x, y in points:
        ent += [(10, round(x, 3)), (20, round(y, 3))]
    return ent


def _arc(centre, r, degrees):
    return [(centre[0] + r * math.cos(math.radians(d)), centre[1] + r * math.sin(math.radians(d))) for d in degrees]


def _door(hinge, other, into, swing_degrees):
    """A door as OpenPlan3D draws one: a jamb across the wall at each end, the leaf from the hinge into the room, the
    swing (dashed) from the other jamb to the leaf's end."""
    (hx, hy), (ox, oy), (ix, iy) = hinge, other, into
    width = math.dist(hinge, other)
    jamb = lambda x, y: _pl("DOORS", [(x - 60 * abs(ix), y - 60 * abs(iy)), (x + 60 * abs(ix), y + 60 * abs(iy))])  # noqa: E731
    return [jamb(hx, hy), jamb(ox, oy), _pl("DOORS", [(hx, hy), (hx + ix * width, hy + iy * width)]),
            _pl("DOORS", _arc(hinge, width, swing_degrees), dashed=True)]


def _scan_dxf() -> list[list]:
    """A room scan in OpenPlan3D's DXF (mm, y up, the room above y = 0): each wall whole on WALL-CENTERLINES (the right
    one measured in two, and the short wall of the step at the top left missed, as the first real scan missed one),
    its outline cut at the openings on WALLS, two doors whose swings cross (a point of one on the other's leaf), a
    window (jambs, pane, glass line), a bed and a chair, and the dimensions."""
    c = "WALL-CENTERLINES"
    centre = [_ln(c, (0, 0), (4000, 0)), _ln(c, (4000, 0), (4000, 1600)), _ln(c, (4010, 1500), (4010, 3000)),
              _ln(c, (4000, 3000), (1500, 3000)), _ln(c, (1500, 3500), (0, 3500)), _ln(c, (0, 3500), (0, 0))]
    outline = [_pl("WALLS", [(-60, -60), (700, -60), (700, 60), (-60, 60)], closed=True),
               _pl("WALLS", [(1600, -60), (4060, -60), (4060, 60), (1600, 60)], closed=True),
               _pl("WALLS", [(-60, 1100), (60, 1100), (60, 2000), (-60, 2000)], closed=True)]
    # Door 1 in the bottom wall (0.9 m), opening into the room; door 2 in the left wall, its swing drawn through
    # door 1's leaf (x = 700) at a point of its own: two doors, never one.
    on_leaf = math.degrees(math.asin(700 / 900))
    doors = _door((700, 0), (1600, 0), (0, 1), [0, 15, 30, 45, 60, 75, 90]) + \
        _door((0, 1100), (0, 200), (1, 0), [-90, -75, -60, -90 + on_leaf, -15, 0])
    window = [_pl("WINDOWS", [(-60, 2000), (60, 2000)]), _pl("WINDOWS", [(-60, 3000), (60, 3000)]),
              _pl("WINDOWS", [(60, 2000), (60, 3000), (-60, 3000), (-60, 2000)], closed=True), _pl("WINDOWS", [(0, 2000), (0, 3000)])]
    turn = math.radians(45)
    chair = [(1000 + 300 * (x * math.cos(turn) - y * math.sin(turn)), 2000 + 300 * (x * math.sin(turn) + y * math.cos(turn)))
             for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    furniture = [_pl("FURNITURE", [(2000, 800), (3600, 800), (3600, 2800), (2000, 2800)], closed=True),   # the bed, 1.6 x 2 m
                 _pl("FURNITURE", [(2000, 2400), (3600, 2400)]),                                          # ...a line across it
                 _pl("FURNITURE", [(2200, 2450), (2700, 2450), (2700, 2700), (2200, 2700)], closed=True),  # a pillow on it
                 _pl("FURNITURE", chair, closed=True)]
    dims = [_ln("DIMENSIONS", (0, -300), (4000, -300)), [(0, "TEXT"), (8, "DIMENSIONS"), (10, 2000), (20, -400), (1, "4.00 m")]]
    return centre + outline + doors + window + furniture + dims


def _ends(o: dict) -> set:
    return {tuple(o["a_m"]), tuple(o["b_m"])}


def test_a_scan_dxf_draws_its_walls_whole_and_its_doors_and_windows_as_openings():
    p = PF.parse_plan_file(_dxf(_scan_dxf()))
    # The walls are the six centre lines, as the phone measured them: no door leaf or swing, pane, furniture, dimension
    # or wall outline among them (read as any DXF, every open line here was a wall).
    assert len(p["walls"]) == 6 and {"a_m": [0.0, 0.0], "b_m": [4.0, 0.0]} in p["walls"]
    assert _skipped(p) == {"annotations": 2}, "the dimensions; the wall outlines are the same walls, nothing left out"
    doors = [o for o in p["openings"] if o["kind"] == "door"]
    assert [_ends(o) for o in doors] == [{(0.7, 0.0), (1.6, 0.0)}, {(0.0, -1.1), (0.0, -0.2)}], "two doors on their walls' lines"
    assert [_ends(o) for o in p["openings"] if o["kind"] == "window"] == [{(0.0, -2.0), (0.0, -3.0)}]


def test_a_scan_dxf_with_no_room_outline_has_the_room_its_walls_run_round():
    p = PF.parse_plan_file(_dxf(_scan_dxf()))
    assert len(p["rooms"]) == 1 and p["rooms"][0]["name"] is None
    # A corner where two walls meet; none where the right wall was measured in two; both ends where a short wall is missing.
    assert {tuple(q) for q in p["rooms"][0]["points_m"]} == {(0.0, 0.0), (4.0, 0.0), (4.01, -3.0), (1.5, -3.0), (1.5, -3.5), (0.0, -3.5)}
    assert any("inferred from its walls" in w for w in p["warnings"])
    assert {"a_m": [1.5, -3.0], "b_m": [1.5, -3.5]} not in p["walls"], "the outline is the room's, not a wall the phone never saw"
    # Walls that run round no room (an end over OUTLINE_JOIN_M from the next): no room is made up.
    far = [e for e in _scan_dxf() if dict(e).get(8) != "WALL-CENTERLINES"] + [
        _ln("WALL-CENTERLINES", (0, 0), (4000, 0)), _ln("WALL-CENTERLINES", (4000, 0), (4000, 3000)), _ln("WALL-CENTERLINES", (2000, 3000), (0, 3000))]
    assert PF.parse_plan_file(_dxf(far))["rooms"] == []


def test_a_scan_dxf_keeps_its_furniture_out_of_the_walls_as_boxes():
    p = PF.parse_plan_file(_dxf(_scan_dxf()))
    boxes = sorted((o["center_m"], sorted(o["size_m"])) for o in p["objects"])
    assert boxes == [([1.0, -2.0], [0.6, 0.6]), ([2.45, -2.575], [0.25, 0.5]), ([2.8, -1.8], [1.6, 2.0])], boxes
    chair = next(o for o in p["objects"] if o["center_m"] == [1.0, -2.0])
    assert abs(chair["angle_deg"]) == 45.0 and chair["height_m"] is None and chair["category"] is None


def _polycam_dxf() -> list[list]:
    """A plan in Polycam's DXF (metres): each wall's outline on Poly-Walls (one drawn as a line back to its start),
    a door as its outline in the wall with a line across it at each end, the room as a line round it back to its start
    on Poly-Rooms, named on Poly-RoomLabels, a compass and the dimensions."""
    w = "Poly-Walls"
    walls = [_pl(w, [(-0.05, -0.05), (4.05, -0.05), (4.05, 0.05), (-0.05, 0.05), (-0.05, -0.05)]),
             _pl(w, [(3.95, 0.05), (4.05, 0.05), (4.05, 2.95), (3.95, 2.95)], closed=True),
             _pl(w, [(-0.05, 2.95), (4.05, 2.95), (4.05, 3.05), (-0.05, 3.05)], closed=True),
             _pl(w, [(-0.05, 0.05), (0.05, 0.05), (0.05, 2.95), (-0.05, 2.95)], closed=True)]
    door = [_pl("Poly-Doors", [(1.0, -0.05), (1.9, -0.05), (1.9, 0.05), (1.0, 0.05), (1.0, -0.05)]),
            _pl("Poly-Doors", [(1.0, -0.15), (1.0, 0.15)]), _pl("Poly-Doors", [(1.9, -0.15), (1.9, 0.15)])]
    room = [_pl("Poly-Rooms", [(0, 0), (4, 0), (4, 3), (0, 3), (0, 0)]),
            [(0, "MTEXT"), (8, "Poly-RoomLabels"), (10, 2), (20, 1.5), (1, "Kitchen")]]
    other = [_pl("Poly-Compass", [(6, 4), (6.3, 4.5)]), _ln("Poly-DimensionsExterior", (0, -0.4), (4, -0.4)),
             [(0, "MTEXT"), (8, "Poly-DimensionsExterior"), (10, 2), (20, -0.5), (1, "4.00 m")]]
    return walls + door + room + other


def test_a_plan_with_a_walls_layer_has_those_walls_alone_and_its_rooms_outlines():
    p = PF.parse_plan_file(_dxf(_polycam_dxf(), units=6))
    assert len(p["walls"]) == 16, "the four wall outlines' edges (the one drawn back to its start too), nothing else"
    assert all(abs(abs(q[1]) - 0.05) < 1e-9 or abs(abs(q[1]) - 2.95) < 1e-9 or abs(abs(q[1]) - 3.05) < 1e-9
               or abs(abs(q[0]) - 0.05) < 1e-9 or abs(q[0] - 3.95) < 1e-9 or abs(q[0] - 4.05) < 1e-9
               for wall in p["walls"] for q in (wall["a_m"], wall["b_m"])), "no room edge, compass or dimension line"
    assert [r["name"] for r in p["rooms"]] == ["Kitchen"] and _box(p["rooms"][0]["points_m"]) == (4.0, 3.0)
    assert p["warnings"] == [], "a room drawn in the file: none inferred"
    [door] = p["openings"]
    assert door["kind"] == "door" and sorted([door["a_m"][0], door["b_m"][0]]) == [1.0, 1.9] and abs(door["a_m"][1]) == 0.05
    assert _skipped(p) == {"annotations": 2, "other": 1}, "the dimension and its text; the compass"


def _on_layer(entities: list[list], layer: str) -> list[list]:
    """The same drawing with every entity on `layer`."""
    return [[(c, layer if c == 8 else v) for c, v in e] for e in entities]


def test_a_walls_layer_that_holds_a_little_of_the_drawing_changes_nothing():
    # Review 2026-12-20: one walls-named layer switched a whole DXF to reading by layers (DXF_HOUSE lost 11 of its 13
    # walls; an architect's sheet with an "Exterior walls" layer got junk rooms at a tenth of its scale). A stray wall
    # tag and line, or DXF_HOUSE's own two WALLS lines: read exactly as the same file with its layers named for nothing.
    stray = [[(0, "TEXT"), (8, "A-WALL-IDEN"), (10, 9000), (20, 8000), (1, "W1")], _ln("A-WALL", (0, -1000), (2000, -1000))]
    for ents in (DXF_HOUSE, DXF_HOUSE + stray):
        assert PF.parse_plan_file(_dxf(ents)) == PF.parse_plan_file(_dxf(_on_layer(ents, "PLAN")))
    plain = PF.parse_plan_file(_dxf(DXF_HOUSE))
    assert len(plain["walls"]) == 13 and [r["name"] for r in plain["rooms"]] == ["Kitchen", "Living room"]
    for units in (None, 0):                                    # no unit: the width typed spans the whole drawing, as before
        with pytest.raises(PF.PlanFileError) as e:
            PF.parse_plan_file(_dxf(DXF_HOUSE + stray, units=units))
        assert e.value.code == "need_size"
        assert PF.parse_plan_file(_dxf(DXF_HOUSE + stray, units=units), across_m=9.0) == \
            PF.parse_plan_file(_dxf(_on_layer(DXF_HOUSE + stray, "PLAN"), units=units), across_m=9.0)


def test_a_plan_drawn_on_a_walls_layer_keeps_its_rooms():
    # A plan drawn all on "Walls" (rooms as closed polylines, a wall as a thin outline): the room test runs inside the
    # walls layer, so its rooms are rooms, named, their edges walls, as on any other layer. Only what is too small or
    # too thin to be a room is a wall's lines there (a column, a stub between two openings), not left out.
    walls, plain = PF.parse_plan_file(_dxf(_on_layer(DXF_HOUSE, "Walls"))), PF.parse_plan_file(_dxf(DXF_HOUSE))
    assert walls["rooms"] == plain["rooms"] and [r["name"] for r in walls["rooms"]] == ["Kitchen", "Living room"]
    edge = lambda w: tuple(sorted((tuple(w["a_m"]), tuple(w["b_m"]))))  # noqa: E731
    extra = {edge(w) for w in walls["walls"]} - {edge(w) for w in plain["walls"]}
    assert {edge(w) for w in plain["walls"]} <= {edge(w) for w in walls["walls"]}
    assert extra == {((0.1, -0.4), (0.4, -0.4)), ((0.4, -0.4), (0.4, -0.1)), ((0.1, -0.1), (0.4, -0.1)), ((0.1, -0.4), (0.1, -0.1))}, extra
    assert _skipped(walls) == {"curves": 1, "annotations": 1, "other": 1}


def test_a_layered_file_too_big_for_a_house_is_refused_before_its_openings_and_a_big_one_reads_quickly():
    import time
    def house(n):
        """n x n rooms of 4 m (mm), the walls in 4 m pieces, a door in each upright piece and a box in each room."""
        ents = []
        for i in range(n + 1):
            for j in range(n):
                ents += [_ln("A-WALL", (i * 4000, j * 4000), (i * 4000, j * 4000 + 4000)), _ln("A-WALL", (j * 4000, i * 4000), (j * 4000 + 4000, i * 4000))]
                ents += _door((i * 4000, j * 4000 + 1000), (i * 4000, j * 4000 + 1900), (1, 0), [-90, -60, -30, 0])
        for i in range(n):
            for j in range(n):
                ents.append(_pl("FURNITURE", [(i * 4000 + 1500, j * 4000 + 1500), (i * 4000 + 2500, j * 4000 + 1500), (i * 4000 + 2500, j * 4000 + 2500)], closed=True))
        return [[(c, {"DOORS": "A-DOOR"}.get(v, v) if c == 8 else v) for c, v in e] for e in ents]

    t = time.monotonic()
    with pytest.raises(PF.PlanFileError) as e:
        PF.parse_plan_file(_dxf(house(38) + [_ln("A-WALL", (0, -9000), (k * 10 + 5, -9000 - k)) for k in range(200)]))
    assert e.value.code == "too_large" and str(e.value) == PF.TOO_BIG and time.monotonic() - t < 2.0
    big = _dxf(house(37), units=4)                             # 2,812 walls, 1,406 doors, 1,369 boxes
    t = time.monotonic()
    p = PF.parse_plan_file(big)
    took = time.monotonic() - t
    assert len(p["walls"]) == 2812 and len(p["openings"]) == 1406 and len(p["objects"]) == 1369
    assert took < 2.5, f"{took:.2f} s"
    # The limit counts walls, not lines: rooms drawn on the walls layer share their edges (27 x 27 rooms of 4 m: 2,916
    # lines, 1,512 walls), and 100 short lines more still make a house.
    grid = [_pl("WALLS", [(i * 4000, j * 4000), (i * 4000 + 4000, j * 4000), (i * 4000 + 4000, j * 4000 + 4000), (i * 4000, j * 4000 + 4000)], closed=True)
            for i in range(27) for j in range(27)]
    assert len(PF.parse_plan_file(_dxf(grid + [_ln("WALLS", (0, -5000 - k), (100, -5000 - k)) for k in range(100)], units=4))["walls"]) == 1612


def test_a_layered_file_with_a_point_at_infinity_or_a_sofa_of_hatching_is_too_big_quickly():
    # A point at infinity or not a number: the too-big words, not "could not be read" (the grid's cells can't hold it).
    for v in ("inf", "nan", "-inf"):
        with pytest.raises(PF.PlanFileError) as e:
            PF.parse_plan_file(_dxf([_ln("WALLS", (0, 0), (4, 0)), _ln("WALLS", (4, 0), (v, 3)), _pl("DOORS", [(1, 0), (2, 0)])], units=6))
        assert e.value.code == "too_large" and str(e.value) == PF.TOO_BIG
    # One far beyond any house (1e22 m) goes on to the scan's own size check, without the grid failing on it.
    assert len(PF.parse_plan_file(_dxf([_ln("WALLS", (0, 0), (4, 0)), _ln("WALLS", (4, 0), (1e22, 3)), _pl("DOORS", [(1, 0), (2, 0)])], units=6))["walls"]) == 2
    # A sofa's exploded hatching: thousands of short strokes in 3 x 1 m, none touching the next.
    import random
    import time
    rnd = random.Random(1)
    walls = [_ln("WALLS", a, b) for a, b in (((0, 0), (10000, 0)), ((10000, 0), (10000, 8000)), ((10000, 8000), (0, 8000)), ((0, 8000), (0, 0)))]

    def sofa(n):
        out = []
        for _k in range(n):
            x, y = round(2000 + rnd.random() * 3000, 1), round(2000 + rnd.random() * 1000, 1)
            out.append(_ln("FURNITURE", (x, y), (x + 40, y + 40)))
        return out
    t = time.monotonic()
    with pytest.raises(PF.PlanFileError) as e:
        PF.parse_plan_file(_dxf(walls + sofa(PF.MAX_SYMBOL_LINES + 1), units=4))
    assert e.value.code == "too_large" and str(e.value) == PF.TOO_BIG and time.monotonic() - t < 3.0
    t = time.monotonic()
    p = PF.parse_plan_file(_dxf(walls + sofa(10000), units=4))
    assert len(p["walls"]) == 4 and p["objects"] and time.monotonic() - t < 3.0, f"{time.monotonic() - t:.2f} s"


def test_a_stray_centre_line_leaves_the_walls_to_the_walls_layer():
    # Review 2026-12-20: a plan drawn on A-WALL with one 0.5 m A-WALL-CNTR line drew that line as its only wall. Centre
    # lines are the walls only with a quarter or more of the outlines' length (the spare bedroom's: 0.85).
    outline = [_pl("A-WALL", [(0, 0), (10000, 0), (10000, 8000), (0, 8000)], closed=True),
               _pl("A-WALL", [(200, 200), (9800, 200), (9800, 7800), (200, 7800)], closed=True),
               _ln("A-WALL", (5000, 200), (5000, 7800)), _ln("A-WALL", (5150, 200), (5150, 7800))]
    alone = PF.parse_plan_file(_dxf(outline, units=4))
    stray = PF.parse_plan_file(_dxf(outline + [_ln("A-WALL-CNTR", (100, 100), (600, 100))], units=4))
    assert len(alone["walls"]) == 10 and stray["walls"] == alone["walls"] and stray["rooms"] == alone["rooms"]
    # A fair share of centre lines (a scan's, each wall whole): they are the walls.
    centre = [_ln("A-WALL-CNTR", a, b) for a, b in (((100, 100), (9900, 100)), ((9900, 100), (9900, 7900)), ((9900, 7900), (100, 7900)), ((100, 7900), (100, 100)))]
    assert len(PF.parse_plan_file(_dxf(outline + centre, units=4))["walls"]) == 4


# ── Floorplanner ─────────────────────────────────────────────────────────────────────────────────────────────────

def _fml() -> dict:
    """An FML v3.0 project in its persistent JSON: centimetres, y down."""
    def wall(ax, ay, bx, by, **kw):
        return {"a": {"x": ax, "y": ay}, "b": {"x": bx, "y": by}, "az": {"z": 0, "h": 250}, "bz": {"z": 0, "h": 250},
                "thickness": 15, "balance": 0.5, "openings": [], "decor": {}, **kw}
    ground = {"id": 501, "name": "Demo design", "walls": [
        wall(0, 0, 600, 0, openings=[{"refid": "w1", "type": "window", "t": 0.5, "width": 120, "z": 90, "z_height": 120}]),
        wall(600, 0, 600, 400),
        wall(600, 400, 0, 400, openings=[{"refid": "d1", "type": "door", "t": 0.25, "width": 90, "z": 0, "z_height": 210}]),
        wall(0, 400, 0, 0),
        wall(300, 0, 300, 400, c={"x": 320, "y": 200}),
        {"a": {"x": 1}},
    ], "areas": [
        {"poly": [{"x": 0, "y": 0}, {"x": 300, "y": 0}, {"x": 300, "y": 400}, {"x": 0, "y": 400}], "name": "Kitchen", "color": "#ffffff", "showAreaLabel": True},
        {"poly": [{"x": 300, "y": 0}, {"x": 600, "y": 0}, {"x": 600, "y": 400}, {"x": 300, "y": 400}], "name": "Living room", "customName": "Lounge", "color": "#ffffff", "showAreaLabel": True},
    ], "surfaces": [{"poly": [{"x": 0, "y": 0, "z": 0}]}], "dimensions": [{}], "items": [{"refid": "sofa", "x": 100, "y": 100, "z": 0}] * 3,
        "labels": [{"x": 10, "y": 10, "text": "Demo"}], "lines": []}
    return {"id": 9, "name": "Demo project", "public": False, "floors": [
        {"id": 11, "name": "Ground floor", "level": 0, "height": 250, "designs": [ground, {"id": 502, "name": "Variant", "walls": [], "areas": []}], "cameras": []},
        {"id": 12, "name": "Attic", "level": 1, "height": 250, "designs": [], "cameras": []},
    ]}


def _zip(name: str, data: bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        # A fixed time in each entry: the bytes (and so the test ids xdist compares between its workers) are the
        # same however long collection takes.
        for entry, body in (("images/plan.png", b"\x89PNG not really"), (name, data)):
            z.writestr(zipfile.ZipInfo(entry, date_time=(2026, 1, 1, 0, 0, 0)), body, compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def test_floorplanner_rooms_walls_and_openings_in_centimetres():
    for data in (json.dumps(_fml()).encode(), _zip("Demo project.fml", json.dumps(_fml()).encode())):
        p = PF.parse_plan_file(data)
        assert p["file"] == "floorplanner" and p["level"] == "11", "the one floor with anything on it"
        assert [r["name"] for r in p["rooms"]] == ["Kitchen", "Lounge"]
        assert _box(p["rooms"][0]["points_m"]) == (3.0, 4.0)
        assert len(p["walls"]) == 5
        win = next(o for o in p["openings"] if o["kind"] == "window")
        assert win == {"kind": "window", "a_m": [2.4, 0.0], "b_m": [3.6, 0.0]}
        door = next(o for o in p["openings"] if o["kind"] == "door")
        assert door == {"kind": "door", "a_m": [4.95, 4.0], "b_m": [4.05, 4.0]}


def test_floorplanner_says_what_it_left_out():
    p = PF.parse_plan_file(json.dumps(_fml()).encode())
    assert _skipped(p) == {"furniture": 3, "annotations": 2, "curves": 1, "other_designs": 1, "bad": 1, "other": 1}


def test_floorplanner_with_two_drawn_floors_asks_which():
    doc = _fml()
    doc["floors"][1]["designs"] = [{"walls": [{"a": {"x": 0, "y": 0}, "b": {"x": 500, "y": 0}}], "areas": []}]
    with pytest.raises(PF.PlanFileError) as e:
        PF.parse_plan_file(json.dumps(doc).encode())
    assert e.value.code == "pick_level" and [lv["name"] for lv in e.value.levels] == ["Ground floor", "Attic"]
    assert PF.parse_plan_file(json.dumps(doc).encode(), level="12")["walls"] == [{"a_m": [0.0, 0.0], "b_m": [5.0, 0.0]}]


def test_floorplanner_rooms_with_no_walls_draw_their_edges():
    doc = {"walls": [], "areas": [{"poly": [{"x": 0, "y": 0}, {"x": 400, "y": 0}, {"x": 400, "y": 300}, {"x": 0, "y": 300}], "name": "Den"}]}
    doc["walls"] = [{"a": {"x": 0, "y": 0}, "b": {"x": 0, "y": 0}}]           # one wall of no length: nothing of it drawn
    p = PF.parse_plan_file(json.dumps({"designs": [doc]}).encode())
    assert [r["name"] for r in p["rooms"]] == ["Den"] and len(p["walls"]) == 4
    doc["areas"][0]["poly"].append({"x": 0, "y": 0})                        # closed by repeating the first point
    p = PF.parse_plan_file(json.dumps({"designs": [doc]}).encode())
    assert len(p["walls"]) == 4 and len(p["rooms"][0]["points_m"]) == 4


@pytest.mark.parametrize("data, code", [
    (_zip("plan.fml", b"{ not json"), "unreadable"),
    (_zip("plan.fml", b"<?xml version='1.0'?><project><floors/></project>"), "unreadable"),
    (b"<?xml version='1.0'?>\n<project><floors><floor/></floors></project>", "unreadable"),
    (_zip("plan.fml", json.dumps({"floors": [{"designs": []}]}).encode()), "empty"),
])
def test_floorplanner_malformed(data, code):
    with pytest.raises(PF.PlanFileError) as e:
        PF.parse_plan_file(data)
    assert e.value.code == code


def test_a_sweet_home_3d_file_is_sent_to_its_own_import():
    with pytest.raises(PF.PlanFileError) as e:
        PF.parse_plan_file(_zip("Home.xml", b"<home/>"))
    assert e.value.code == "not_scan" and "Sweet Home 3D" in str(e.value)


# ── "Which room is this?" pre-filled from the scan's own label, and asked on a near tie (2026-12-20) ──────────────────

def test_a_scans_room_label_points_to_the_floors_rooms_of_that_kind_in_four_languages():
    from padspan_engine import roomplan_import as RP
    keys = ["Bedroom", "SpareBedroom", "Master", "Kitchen", "Great Room", "Ensuite", "Powder Room", "Schlafzimmer",
            "Salle à manger", "Woonkamer", "Badezimmer", "Office"]
    assert RP.suggest_rooms(["Bedroom"], keys) == (["Bedroom", "SpareBedroom", "Master", "Schlafzimmer"], "Bedroom")
    assert RP.suggest_rooms(["Bedroom"], ["SpareBedroom", "Master", "Office"]) == (["SpareBedroom", "Master"], "SpareBedroom")
    assert RP.suggest_rooms(["Bathroom"], keys) == (["Badezimmer", "Ensuite", "Powder Room"], None), "three of a kind: none marked"
    assert RP.suggest_rooms(["Living room"], keys)[0] == ["Great Room", "Woonkamer"]
    assert RP.suggest_rooms(["Dining room"], keys) == (["Salle à manger"], "Salle à manger")
    # An en-suite named in German, French or Dutch sorts below its bedroom (review 2026-12-20: they tied).
    for room, suite in (("Schlafzimmer", "Schlafzimmer Bad"), ("Chambre", "Chambre salle de bain"), ("Slaapkamer", "Slaapkamer badkamer")):
        assert RP.suggest_rooms(["Bedroom"], [suite, room]) == ([room, suite], room), room
    assert RP.suggest_rooms(["Living room / Kitchen"], keys)[0][:1] == ["Kitchen"]
    assert RP.suggest_rooms(["Other"], keys) == ([], None) and RP.suggest_rooms([None], keys) == ([], None)
    # A part of the room named after it (review 2026-12-20: the closet had come first, and nothing was suggested): the
    # room itself first and suggested, its closet and bath after; for a bathroom label the bath is the room.
    parts = ["Spare Bedroom Closet", "SpareBedroom", "SpareBedroomBath"]
    assert RP.suggest_rooms(["Bedroom"], parts) == (["SpareBedroom", "Spare Bedroom Closet", "SpareBedroomBath"], "SpareBedroom")
    assert RP.suggest_rooms(["Bathroom"], parts) == (["SpareBedroomBath"], "SpareBedroomBath")
    assert RP.suggest_rooms(["Bedroom"], ["Bedroom Closet", "Bedroom", "Bedroom Bath"]) == (["Bedroom", "Bedroom Bath", "Bedroom Closet"], "Bedroom")
    assert RP.suggest_rooms(["Kitchen"], ["Kitchen Pantry", "Kitchen", "Storage"]) == (["Kitchen", "Kitchen Pantry"], "Kitchen")
    assert RP.suggest_rooms(["Bedroom"], ["Master Walk In Closet", "Master Ensuite", "Master"])[1] == "Master"


# ── Unit and mirror slips at import (the owner's pick, 2026-12-20; research report section 9) ───────────────────────

_ROOM_4x3 = {"Study": [[0, 0], [4, 0], [4, 3], [0, 3]]}


def _room_dxf(w, d, units, layer="ROOMS"):
    return _dxf([[(c, layer if c == 8 else v) for c, v in _lw([(0, 0), (w, 0), (w, d), (0, d)])]], units=units)


def test_a_unit_slip_is_looked_for_only_where_the_header_can_make_it():
    """Review 2026-12-20: only the slip the header's unit can make (metres: feet or inches; feet or inches: metres),
    only for a file sized by its header, and a house's outline is no room drawn in feet."""
    floors = {"empty": {}, "drawn": {"Bedroom": [[0, 0], [4.57, 0], [4.57, 3.66], [0, 3.66]], "Study": _ROOM_4x3["Study"],
                                     "Hall": [[0, 0], [5.6, 0], [5.6, 5.8], [0, 5.8]]},
              "small": {"Bed 2": [[0, 0], [4.27, 0], [4.27, 3.35], [0, 3.35]], "Den": [[0, 0], [5.0, 0], [5.0, 3.9], [0, 3.9]]}}
    # OpenPlan3D's millimetres: a WC, a closet, a pantry, a small bathroom, never "in metres, not feet".
    for w, d in ((900, 1500), (1000, 1800), (1200, 1500), (1600, 2400)):
        p = PF.parse_plan_file(_room_dxf(w, d, 4))
        assert p["unit_m"] == 0.001 and all(PF.unit_slip(p, h) is None for h in floors.values()), (w, d)
    # A house's outline in metres, one closed shape: a floor's, never a room drawn in feet (its feet reading, 4.57 x
    # 3.66 m, is the drawn bedroom's).
    for w, d in ((15, 12), (14, 11)):
        p = PF.parse_plan_file(_room_dxf(w, d, 6))
        assert p["unit_m"] == 1.0 and all(PF.unit_slip(p, h) is None for h in floors.values()), (w, d)
    # A width typed (no unit in the file): the person's own, whatever it is.
    two = _dxf([_lw([(0, 0), (300, 0), (300, 100), (0, 100)]), _lw([(350, 0), (650, 0), (650, 100), (350, 100)])], units=None)
    for data, across in ((two, 70.0), (_room_dxf(1300, 1200, None), 13.0)):
        p = PF.parse_plan_file(data, across_m=across)
        assert p["scale"] == "typed" and p["unit_m"] is None and all(PF.unit_slip(p, h) is None for h in floors.values())
    # Feet in the header: only metres looked for. A 4 x 3 m room drawn in inches reads 48 x 36 m: inches would put it
    # right, but a header in feet hides metres, not inches.
    p = PF.parse_plan_file(_room_dxf(4 / 0.0254, 3 / 0.0254, 2))
    assert p["unit_m"] == 0.3048 and all(PF.unit_slip(p, h) is None for h in floors.values())


def test_a_house_outline_with_its_inner_walls_is_a_floor_never_a_room_drawn_in_feet():
    """Review 2026-12-20: a metres house drawn as one closed outline with its inner walls as lines, under 150 m², was
    said to be "in feet": its feet reading is a drawn bedroom's size. Walls inside it make it a floor's outline."""
    def house(w, d):
        inner = [[(0, "LINE"), (8, "0"), (10, x1), (20, y1), (11, x2), (21, y2)]
                 for x1, y1, x2, y2 in ((w / 3, 0, w / 3, d), (2 * w / 3, 0, 2 * w / 3, d), (0, d / 2, w, d / 2))]
        return _dxf([_lw([(0, 0), (w, 0), (w, d), (0, d)])] + inner, units=6)
    for w, d in ((12, 11), (12, 10), (13, 11), (12.5, 11.5)):
        bedroom = {"Bedroom": [[0, 0], [w * 0.3048, 0], [w * 0.3048, d * 0.3048], [0, d * 0.3048]]}
        p = PF.parse_plan_file(house(w, d))
        assert PF.unit_slip(p, bedroom) is None and PF.unit_slip(p) is None, (w, d)
    # A room's own walls lie on its outline: a room drawn in feet beside its drawn twin is still caught.
    ft = 1 / 0.3048
    assert PF.unit_slip(PF.parse_plan_file(_room_dxf(4 * ft, 3 * ft, 6)), _ROOM_4x3) == "ft"
