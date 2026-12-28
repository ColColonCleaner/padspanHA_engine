"""Plan files from other apps (plan_file_import.py): Easy Floorplan card YAML, DXF and Floorplanner's FML, read into
the room scan's contract and drawn by Mapping → Upload's scan path (ws_maps.ws_maps_scan_create) as a plan to scale
whose rooms are outlines a Home Assistant room can take.

Every file here is small and made for these tests in the structure each format documents (sources in
plan_file_import.py's docstring): a demo house, never anyone's real one. Each format: its rooms, its scale, what was
left out and said, and a malformed file. Then the websocket path: a plan saved to scale with its rooms kept, a file
with several floors asking which, a width typed for a file with no unit, a RoomPlan scan unchanged, and the panel's
words and counters.

The cases of the websocket path, and the case of the furniture layer that read the handler's text, are in
tests/engine/test_ws_maps_scan_create.py, because the command maps_scan_create is the engine's.
"""
from __future__ import annotations

import base64
import io
import json
import math
import re
import zipfile
from pathlib import Path

import pytest

from custom_components.padspan_ha import plan_file_import as PF
from custom_components.padspan_ha import telemetry as T

_WWW = Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha" / "www" / "padspan-ha"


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


def _on_layer(entities: list[list], layer: str) -> list[list]:
    """The same drawing with every entity on `layer`."""
    return [[(c, layer if c == 8 else v) for c, v in e] for e in entities]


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


def test_a_roomplan_scan_reads_as_before():
    from tests.test_roomplan_import import _room, _usdz
    from custom_components.padspan_ha import roomplan_import as RP
    raw = _usdz(_room(0.0, 0.0, 4.0, 3.0))
    p = PF.parse_plan_file(raw)
    assert p["file"] == "usdz" and p["skipped"] == [] and p["rooms"] == RP.parse_roomplan(raw)["rooms"]


# ── Down the scan's path: a plan saved to scale ─────────────────────────────────────────────────────────────────────

def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


# ── The panel: the way to a plan, its words and its counters ────────────────────────────────────────────────────────

def test_the_panel_offers_the_file_way_and_says_each_kind_left_out():
    rj = (_WWW / "views" / "rough_plan.js").read_text(encoding="utf-8")
    assert re.search(r'KINDS = Object\.freeze\(\["have", "file", "scan"', rj)
    assert 'type: "padspan_ha/maps_scan_create"' in rj and "level" in rj and "across" in rj
    # Every kind the server leaves out has its words in the panel, singular and plural.
    for what in PF.SKIP_KINDS:
        assert re.search(r"\b%s: \(n\) => tn\(n, " % what, rj), what
    mj = (_WWW / "views" / "maps.js").read_text(encoding="utf-8")
    assert "ROUGH.skippedLine" in mj and "ROUGH.scanRoomNamed" in mj


def test_the_counters_are_a_closed_list_of_words():
    words = set(T.ROUGH_PLAN_FILE)
    assert {"file", "file_made", "file_easy_floorplan", "file_dxf", "file_floorplanner", "file_levels", "file_skipped"} <= words
    assert all(T.event_allowed(f"rough_plan:{w}") for w in words)
    assert not T.event_allowed("rough_plan:file_some_name.dxf")
    rj = (_WWW / "views" / "rough_plan.js").read_text(encoding="utf-8")
    sent = set(re.findall(r'tel\(ctx, "(file[a-z_]*)"\)', rj)) | {"file"}
    assert sent == words, sorted(sent ^ words)
    ib = (_WWW / "views" / "installbase.js").read_text(encoding="utf-8")
    assert all(f"{w}:" in ib for w in words)


# ── A DXF scan's furniture as guessed boxes for the 3D view (the owner's pick, 2026-12-20) ────────────────────────────

def _o(w, d, at=(0.0, 0.0), turn=0.0):
    return {"category": None, "center_m": list(at), "size_m": [w, d], "height_m": None, "angle_deg": turn}


def test_a_dxf_scans_furniture_reaches_the_3d_view_marked_guessed_and_a_roomplan_scans_is_as_before():
    from custom_components.padspan_ha import ws_house3d_import as HI
    frame = {"across_m": 10.0, "down_m": 8.0, "objects": [_o(1.6, 2.0, (2.0, 2.0)), _o(0.5, 0.5, (5.0, 5.0))]}
    kept = HI.scan_furniture(frame)
    assert [(k["label"], k["recipe"]["kind"], k["recipe"]["height_m"], k["height_guessed"]) for k in kept] == [
        ("Bed", "bed", 0.55, True), ("Chair", "chair", 0.85, True)]
    measured = {"across_m": 5.0, "down_m": 4.0, "objects": [{"category": "table", "center_m": [1, 1], "size_m": [1.2, 0.8], "height_m": 0.74, "angle_deg": 0}]}
    [t] = HI.scan_furniture(measured)
    assert t["recipe"]["height_m"] == 0.74 and "height_guessed" not in t, "a RoomPlan scan's height is measured"
    src = (_WWW.parents[1] / "ws_house3d_import.py").read_text(encoding="utf-8")
    assert '**({"height_guessed": True} if it.get("height_guessed") else {})' in src, "scan_pieces passes the mark on"


# ── Unit and mirror slips at import (the owner's pick, 2026-12-20; research report section 9) ───────────────────────

_ROOM_4x3 = {"Study": [[0, 0], [4, 0], [4, 3], [0, 3]]}


def _room_dxf(w, d, units, layer="ROOMS"):
    return _dxf([[(c, layer if c == 8 else v) for c, v in _lw([(0, 0), (w, 0), (w, d), (0, d)])]], units=units)


def test_a_dxf_that_looks_drawn_in_feet_or_inches_is_said_so():
    ft, inch = 1 / 0.3048, 1 / 0.0254
    # A 4 x 3 m room drawn in feet, the header saying metres: 13.1 x 9.8 "m", the size of no room on the floor.
    p = PF.parse_plan_file(_room_dxf(4 * ft, 3 * ft, 6))
    assert PF.unit_slip(p, _ROOM_4x3) == "ft" and PF.unit_slip(p) is None, "129 m² is a room's size: only a drawn room tells"
    # In inches: 18,600 m², no room at all; read in inches, 12 m².
    assert PF.unit_slip(PF.parse_plan_file(_room_dxf(4 * inch, 3 * inch, 6))) == "in"
    # Metres, the header saying feet: a 1.1 m² room, a room's size as it is; read in metres, the drawn 4 x 3 m study.
    assert PF.unit_slip(PF.parse_plan_file(_room_dxf(4, 3, 2)), _ROOM_4x3) == "m_ft" and PF.unit_slip(PF.parse_plan_file(_room_dxf(4, 3, 2))) is None
    # A floor of several rooms, 12 m across, in inches: 457 m across.
    floor = _dxf([_lw([(0, 0), (6 * inch, 0), (6 * inch, 9 * inch), (0, 9 * inch)]), _lw([(6 * inch, 0), (12 * inch, 0), (12 * inch, 9 * inch), (6 * inch, 9 * inch)])], units=6)
    assert PF.unit_slip(PF.parse_plan_file(floor)) == "in"
    # As drawn: nothing said. A room the size of a drawn one, a bathroom where only big rooms are drawn, the house's
    # own fixture, a RoomPlan scan (ARKit's metres).
    assert PF.unit_slip(PF.parse_plan_file(_room_dxf(4000, 3000, 4)), _ROOM_4x3) is None
    assert PF.unit_slip(PF.parse_plan_file(_room_dxf(2, 1.5, 6)), {"Hall": [[0, 0], [5.6, 0], [5.6, 5.8], [0, 5.8]]}) is None
    assert PF.unit_slip(PF.parse_plan_file(_dxf(DXF_HOUSE))) is None
    from tests.test_roomplan_import import _bytes, _room
    assert PF.unit_slip(PF.parse_plan_file(_bytes(_room(0.0, 0.0, 40.0, 30.0)))) is None


def test_each_reader_turns_the_plan_over_once_never_mirrored():
    """Seen from above, a plan's picture runs x right and y down. A DXF is drawn seen from above with y up: turned over
    once ([x, -y]). ARKit's floor is x right and z toward the viewer: seen from above with the far side at the top, z
    runs down the picture, so a scan's (x, z) is the picture's (x, y) with no turn at all."""
    # A DXF L with its notch at the top right as drawn (high y, high x): on the picture, top right (low y, high x).
    ell = PF.parse_plan_file(_dxf([_lw([(0, 0), (6000, 0), (6000, 2000), (4000, 2000), (4000, 4000), (0, 4000)])], units=4))
    P = ell["rooms"][0]["points_m"]
    ys, xs = [p[1] for p in P], [p[0] for p in P]
    notch = [p for p in P if p[0] == 4.0]
    assert min(ys) == -4.0 and max(ys) == 0.0 and max(xs) == 6.0 and all(p[1] in (-2.0, -4.0) for p in notch), P
    assert any(p == [6.0, -2.0] for p in P), "the right part reaches only 2 m up: the notch is at the top right, as drawn"
    # A RoomPlan scan (JSON and USDZ): its door on the far wall (z = 0) near the left, its window on the right wall.
    from tests.test_roomplan_import import _bytes, _room, _usdz
    for data in (_bytes(_room(0.0, 0.0, 4.0, 3.0)), _usdz(_room(0.0, 0.0, 4.0, 3.0))):
        p = PF.parse_plan_file(data)
        door = next(o for o in p["openings"] if o["kind"] == "door")
        win = next(o for o in p["openings"] if o["kind"] == "window")
        mid = lambda o: ((o["a_m"][0] + o["b_m"][0]) / 2, (o["a_m"][1] + o["b_m"][1]) / 2)  # noqa: E731
        assert mid(door)[1] == pytest.approx(0.0, abs=0.05) and mid(door)[0] < 2.0, ("door at the top, left", mid(door))
        assert mid(win)[0] == pytest.approx(4.0, abs=0.05), ("window on the right", mid(win))


def test_no_placement_is_ever_a_mirror():
    from custom_components.padspan_ha import roomplan_import as RP
    from tests.test_roomplan_import import _drawn, _scan_of
    step = [[0, 0], [6, 0], [6, 2], [4, 2], [4, 4], [0, 4]]                   # a stepped room: its mirror is no turn of it
    real = _drawn(step, 1, 1, 0, (20, 20))
    mirror = [[40 - (p[0] - 20), p[1]] for p in real][::-1]                  # the same room, mirrored left to right
    f = _scan_of(step, 35, (3, -2))
    assert RP.autoplace(f, {"Mirror": mirror}) is None, "only its mirror on the floor: not placed"
    fit = RP.autoplace(f, {"Mirror": mirror, "Real": real})
    assert fit["room"] == "Real"
    picked = RP.autoplace(f, {"Mirror": mirror}, room="Mirror")
    assert picked["fit_score"] < RP.PLACE_ROOM_MIN, "picked, it is put there turned, never mirrored to fit"
