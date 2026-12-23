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
from custom_components.padspan_ha import ws_maps as WM
from tests.test_house3d_edit import disk  # noqa: F401  (the on-disk store fixture)
from tests.test_plan_build import _call
from tests.test_scale_nudge import _house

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


def test_a_scan_dxf_picture_draws_the_walls_dark_and_no_swing():
    from custom_components.padspan_ha import maps_store as MS
    from custom_components.padspan_ha import roomplan_import as RP
    f = RP.plan_frame(PF.parse_plan_file(_dxf(_scan_dxf())))
    assert (f["across_m"], f["down_m"]) == (5.01, 4.5), "the walls and half a metre round them"
    png, w, h = MS.scan_plan_png(f)
    rgba = MS._decode_png_to_rgba(png, w, h)
    grey = lambda x, y: rgba[(round(y * 100) * w + round(x * 100)) * 4]  # noqa: E731 — at a point of the plan, in metres
    at = lambda x, y: grey(x + 0.5, y + 4.0)  # noqa: E731 — a point of the file (y turned over), on the picture
    assert at(0.0, -1.5) == 0x28 and at(2.0, 0.0) == 0x28, "a wall"
    swing = (0.7 + 0.9 * math.cos(math.radians(45)), -0.9 * math.sin(math.radians(45)))
    assert at(*swing) == 0xFF and at(0.7, -0.6) == 0xFF, "door 1's swing and leaf are not drawn"
    assert at(1.15, 0.0) != 0x28, "its doorway is cut out of the wall"
    assert at(2.0, -1.0) == 0xB8, "the bed's outline, faint"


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


def test_the_scan_path_refuses_by_the_same_limit(monkeypatch, tmp_path, disk):  # noqa: F811
    assert WM.SCAN_MAX_WALLS is PF.MAX_WALLS and WM.SCAN_WORDS["too_big"] is PF.TOO_BIG, "one limit, one sentence, shared"
    h, conn, mdl, ms, cal = _house(monkeypatch, tmp_path, disk)
    ms.maps_dir = tmp_path
    n = len(ms.list_maps())
    over = [_ln("WALLS", (k * 10, 0), (k * 10 + 5, 1000)) for k in range(PF.MAX_WALLS + 1)]
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=_b64(_dxf(over, units=4)), name="")
    assert out == {"ok": False, "code": "too_large", "message": PF.TOO_BIG} and len(ms.list_maps()) == n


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


def test_a_plan_file_becomes_a_plan_to_scale_with_its_rooms_to_link(monkeypatch, tmp_path, disk):  # noqa: F811
    h, conn, mdl, ms, cal = _house(monkeypatch, tmp_path, disk)
    ms.maps_dir = tmp_path
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=_b64(_dxf(DXF_HOUSE)), name="")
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


def test_a_file_with_several_floors_asks_and_a_typed_width_scales_one_with_no_unit(monkeypatch, tmp_path, disk):  # noqa: F811
    h, conn, mdl, ms, cal = _house(monkeypatch, tmp_path, disk)
    ms.maps_dir = tmp_path
    n = len(ms.list_maps())
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="upstairs", file_base64=_b64(EFP.encode()), across="8 m", name="")
    assert out["ok"] is False and out["code"] == "pick_level" and out["levels"] == [{"id": "ground", "name": "Ground"}, {"id": "upper", "name": "Upper"}]
    assert len(ms.list_maps()) == n, "nothing written"
    assert _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=_b64(EFP.encode()), across="lots", name="")["code"] == "need_size"
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=_b64(EFP.encode()), across="8 m", level="ground", name="")
    assert out["ok"] is True and out["file"] == "easy_floorplan" and out["scale"] == "typed" and out["map"]["name"] == "Easy Floorplan plan"
    t = mdl.map_transform(out["map"]["id"])
    assert (t["scale_x_m"], t["scale_y_m"]) == (9.0, 5.0), "8 m of walls, half a metre round"
    unit = _dxf([_lw([(0, 0), (40, 0), (40, 30), (0, 30)])], units=0)
    assert _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=_b64(unit), name="")["code"] == "need_size"
    assert _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=_b64(unit), across="4 m", name="")["ok"] is True


def test_a_scan_dxf_is_placed_in_the_drawn_room_its_walls_run_round(monkeypatch, tmp_path, disk):  # noqa: F811
    """The room its walls run round is the scan's one room, so autoplace lays it over the drawn room of that shape."""
    h, conn, mdl, ms, cal = _house(monkeypatch, tmp_path, disk)
    ms.maps_dir = tmp_path
    rooms = {"Spare room": {"floor_id": "main", "points_m": [[20, 13.5], [24, 13.5], [24.01, 10.5], [21.5, 10.5], [21.5, 10], [20, 10]]},
             "Hall": {"floor_id": "main", "points_m": [[24, 10], [26, 10], [26, 18], [24, 18]]}}
    monkeypatch.setattr(mdl, "room_geometry_m", lambda: rooms)
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=_b64(_dxf(_scan_dxf())), name="")
    assert out["ok"] is True and out["file"] == "dxf" and out["walls"] == 6 and out["rooms"] == 1
    assert out["skipped"] == [{"what": "annotations", "n": 2}]
    # Its furniture for the 3D view (2026-12-20): kinds and heights guessed from the footprints, each saying so; the bed's
    # pillow and the line across it are the bed's, not pieces of their own.
    got = sorted((f["label"], f["recipe"]["kind"], f["recipe"]["height_m"], f.get("height_guessed")) for f in out["map"]["scan"]["furniture"])
    assert got == [("Bed", "bed", 0.55, True), ("Chair", "chair", 0.85, True)], got
    assert out["placed"]["fit"] is True and out["placed"]["room"] == "Spare room", out["placed"]
    assert out["map"]["scan"]["room_pick"] is None, "nothing picked: said so on the record"


def test_which_room_is_this_is_a_room_drawn_on_the_floor_kept_on_the_record(monkeypatch, tmp_path, disk):  # noqa: F811
    """"Which room is this?" (2026-12-20): the request's `room` is a key of the model's room_geometry_m drawn on the
    scan's floor, kept as scan.room_pick; any other is refused plainly with nothing written."""
    h, conn, mdl, ms, cal = _house(monkeypatch, tmp_path, disk)
    ms.maps_dir = tmp_path
    rooms = {"Spare room": {"floor_id": "main", "points_m": [[20, 13.5], [24, 13.5], [24, 10], [20, 10]]},
             "Loft": {"floor_id": "upstairs", "points_m": [[0, 0], [4, 0], [4, 4], [0, 4]]},
             "Hall": {"floor_id": "main", "points_m": []}}
    monkeypatch.setattr(mdl, "room_geometry_m", lambda: rooms)
    n = len(ms.list_maps())
    for room in ("Nowhere", "Loft", "Hall"):                   # no such room; on another floor; not drawn
        out = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=_b64(_dxf(_scan_dxf())), name="", room=room)
        assert out == {"ok": False, "code": "unknown_room", "message": WM.SCAN_WORDS["room"]} and len(ms.list_maps()) == n, room
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=_b64(_dxf(_scan_dxf())), name="", room="Spare room")
    assert out["ok"] is True and out["map"]["scan"]["room_pick"] == "Spare room"
    assert ms.get_map(out["map"]["id"])["scan"]["room_pick"] == "Spare room", "kept on the map's record"


def test_a_scan_dxf_goes_into_the_room_picked_even_drawn_too_big_with_the_size_gap_said(monkeypatch, tmp_path, disk):  # noqa: F811
    """A scan of a spare bedroom (_scan_dxf's, OpenPlan3D's DXF) onto a SpareBedroom drawn about 14 % and 33 % too big,
    beside an Office of exactly the scan's shape: picked, it goes into SpareBedroom, centred, the ratios said."""
    from custom_components.padspan_ha import roomplan_import as RP
    h, conn, mdl, ms, cal = _house(monkeypatch, tmp_path, disk)
    ms.maps_dir = tmp_path
    shape = [[0.0, 0.0], [4.0, 0.0], [4.01, -3.0], [1.5, -3.0], [1.5, -3.5], [0.0, -3.5]]        # its walls' outline
    cx, cy = RP._centroid(shape)
    big = [[20 + (x - cx) * 1.14, 10 + (y - cy) * 1.33] for x, y in shape]
    rooms = {"SpareBedroom": {"floor_id": "main", "points_m": big},
             "Office": {"floor_id": "main", "points_m": [[x + 40, y + 10] for x, y in shape]}}
    monkeypatch.setattr(mdl, "room_geometry_m", lambda: rooms)
    left = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=_b64(_dxf(_scan_dxf())), name="")
    assert left["placed"]["room"] == "Office" and left["placed"]["picked"] is False, "left to PadSpan: the room of its size"
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=_b64(_dxf(_scan_dxf())), name="", room="SpareBedroom")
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
    assert math.dist(RP._centroid(land), RP._centroid(big)) < 0.1, "centred on the room"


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


@pytest.mark.parametrize("w, d, marks, kind, height", [
    (1.6, 2.0, (), "bed", 0.55), (0.9, 2.0, ("across",), "bed", 0.55), (2.2, 0.9, ("back",), "sofa", 0.85), (1.4, 0.5, (), "storage", 0.8),
    (0.45, 0.5, (), "chair", 0.85), (0.73, 0.67, (), "chair", 0.85), (1.6, 0.9, (), "table", 0.75), (0.8, 0.8, (), "table", 0.75),
    (3.0, 3.0, (), "furniture", 0.75), (0.2, 0.2, (), "furniture", 0.75),
    # A bed's or a sofa's size and nothing drawn on it to say which: a dining table as likely (review 2026-12-20).
    (0.9, 1.8, (), "furniture", 0.75), (1.0, 2.0, (), "furniture", 0.75), (0.9, 2.0, (), "furniture", 0.75), (2.2, 0.9, (), "furniture", 0.75),
    (1.0, 1.9, ("across",), "bed", 0.55), (1.0, 2.0, ("back",), "sofa", 0.85), (0.9, 1.8, ("across", "back"), "sofa", 0.85), (0.9, 2.0, ("across", "back"), "sofa", 0.85),
])
def test_a_dxf_pieces_kind_and_height_are_guessed_from_its_footprint(w, d, marks, kind, height):
    from custom_components.padspan_ha import ws_house3d_import as HI
    [g] = HI.guess_scan_furniture([{**_o(w, d, turn=30), **({"marks": list(marks)} if marks else {})}])
    assert (g["category"], g["height_m"], g["height_guessed"]) == (kind, height, True), g
    assert g["size_m"] == [w, d] and g["angle_deg"] == 30 and "marks" not in g, "where it stands and its footprint as the DXF drew them"


def test_what_is_drawn_inside_a_dxf_piece_tells_a_bed_and_a_sofa_from_a_table():
    """A line across a piece near one end (a bed's pillow line), a line along it near a long side (a sofa's back), a
    shape on it (a pillow): read from the DXF's own lines (plan_file_import._marks), its outline no mark."""
    from custom_components.padspan_ha import roomplan_import as RP
    from custom_components.padspan_ha import ws_house3d_import as HI
    room = [e for e in _scan_dxf() if not any(c == 8 and v == "FURNITURE" for c, v in e)]
    pieces = [_pl("FURNITURE", [(0, 0), (1000, 0), (1000, 2000), (0, 2000)], closed=True),         # 1.0 x 2.0: a line across
              _pl("FURNITURE", [(0, 1650), (1000, 1650)]),                                          # ...near its head
              _pl("FURNITURE", [(1500, 0), (3700, 0), (3700, 900), (1500, 900)], closed=True),      # 2.2 x 0.9: its back
              _pl("FURNITURE", [(1500, 700), (3700, 700)]),                                         # ...along a long side
              _pl("FURNITURE", [(4200, 0), (5100, 0), (5100, 1800), (4200, 1800)], closed=True),    # 0.9 x 1.8, bare
              _pl("FURNITURE", [(5600, 0), (6600, 0), (6600, 2000), (5600, 2000)], closed=True),    # 1.0 x 2.0, a line
              _pl("FURNITURE", [(5600, 1000), (6600, 1000)])]                                       # ...across its middle
    p = PF.parse_plan_file(_dxf(room + [[(c, v) for c, v in e] for e in pieces]))
    assert sorted(o.get("marks", []) for o in p["objects"]) == [[], [], ["across"], ["back"]], p["objects"]
    got = sorted((g["center_m"][0], g["category"]) for g in HI.guess_scan_furniture(p["objects"]))
    assert [c for _x, c in got] == ["bed", "sofa", "furniture", "furniture"], got
    assert sorted(o.get("marks", []) for o in RP.plan_frame(p)["objects"]) == [[], [], ["across"], ["back"]], "kept on the scan's frame"


def test_shapes_inside_a_piece_are_its_own_and_a_small_one_by_a_bed_is_a_nightstand():
    from custom_components.padspan_ha import ws_house3d_import as HI
    bed = _o(1.7, 2.3, (2.0, 2.0))
    pillows = [_o(0.55, 0.35, (1.7, 1.1)), _o(0.55, 0.35, (2.3, 1.1))]
    rings = [_o(0.8, 0.8, (6.0, 3.0), 40), _o(0.53, 0.53, (6.0, 3.0), 40), _o(0.13, 0.13, (6.0, 3.0), 44)]
    by_bed, away = _o(0.53, 0.6, (3.15, 1.0)), _o(0.55, 0.64, (3.3, 4.2))
    got = HI.guess_scan_furniture([bed, *pillows, *rings, by_bed, away])
    assert [(g["category"], g["height_m"], g["center_m"]) for g in got] == [
        ("bed", 0.55, [2.0, 2.0]), ("table", 0.75, [6.0, 3.0]), ("storage", 0.6, [3.15, 1.0]), ("chair", 0.85, [3.3, 4.2])], got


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


def test_which_room_is_asked_from_the_scans_label_or_a_near_tie_and_never_answered_for_the_person(monkeypatch, tmp_path, disk):  # noqa: F811
    from tests.test_roomplan_import import _bytes, _room
    h, conn, mdl, ms, cal = _house(monkeypatch, tmp_path, disk)
    ms.maps_dir = tmp_path
    bedroom = _b64(_bytes(_room(0.0, 0.0, 4.0, 3.0, sections=[{"label": "bedroom", "center": [2.0, 0.7, 1.5], "story": 0}])))
    sq = lambda x0, w=4.0, d=3.0: {"floor_id": "main", "points_m": [[x0, 0], [x0 + w, 0], [x0 + w, d], [x0, d]]}  # noqa: E731
    n = len(ms.list_maps())
    # The scan says "bedroom"; the floor's bedroom is drawn far bigger, so nothing places it: asked, nothing written.
    monkeypatch.setattr(mdl, "room_geometry_m", lambda: {"SpareBedroom": sq(0, 7, 6), "Kitchen": sq(10, 2, 2)})
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=bedroom, name="", ask_room=True)
    assert out == {"ok": False, "code": "which_room", "message": WM.SCAN_WORDS["which_room"], "suggest": ["SpareBedroom"],
                   "suggested": "SpareBedroom"} and len(ms.list_maps()) == n, out
    # Answered (a room, or "let PadSpan work it out": sent without ask_room): drawn; the suggestion said, never taken.
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=bedroom, name="")
    assert out["ok"] is True and out["suggest"] == ["SpareBedroom"] and out["map"]["scan"]["room_pick"] is None and out["placed"]["fit"] is False
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=bedroom, name="", room="SpareBedroom", ask_room=True)
    assert out["ok"] is True and out["placed"]["room"] == "SpareBedroom" and out["placed"]["picked"] is True
    # Placed with confidence in a room its label doesn't point to (a 3 x 3 m Kitchen covers it 0.75): asked.
    monkeypatch.setattr(mdl, "room_geometry_m", lambda: {"SpareBedroom": sq(0, 7, 6), "Kitchen": sq(10, 3, 3)})
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=bedroom, name="", ask_room=True)
    assert out["code"] == "which_room" and out["suggested"] == "SpareBedroom" and "near_tie" not in out
    # Placed in the very room its label points to: nothing to ask.
    monkeypatch.setattr(mdl, "room_geometry_m", lambda: {"Bedroom": sq(0), "Kitchen": sq(10, 3, 3)})
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=bedroom, name="", ask_room=True)
    assert out["ok"] is True and out["placed"]["room"] == "Bedroom" and out["placed"]["picked"] is False
    # Two rooms alike: a near tie, asked with both named; drawn without asking, it says so and is not placed.
    plain = _b64(_bytes(_room(0.0, 0.0, 4.0, 3.0, sections=[])))
    monkeypatch.setattr(mdl, "room_geometry_m", lambda: {"Bed 1": sq(0), "Bed 2": sq(10)})
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=plain, name="", ask_room=True)
    assert out["code"] == "which_room" and sorted(out["near_tie"]) == ["Bed 1", "Bed 2"] and out["suggest"] == [], out
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=plain, name="")
    assert out["ok"] is True and out["placed"] == {"fit": False, "room": None, "picked": False, "near_tie": True}
    # OpenPlan3D's DXF names no room (its texts are dimensions): nothing to suggest, nothing asked.
    monkeypatch.setattr(mdl, "room_geometry_m", lambda: {"Bedroom": sq(0, 7, 6)})
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=_b64(_dxf(_scan_dxf())), name="", ask_room=True)
    assert out["ok"] is True and "suggest" not in out


def test_a_scan_of_several_rooms_is_never_asked_which_room_and_a_room_picked_for_it_is_refused(monkeypatch, tmp_path, disk):  # noqa: F811
    """Review 2026-12-20: a scan of a kitchen and its living room was forced into the Kitchen picked for it (fit 0.32).
    Only a scan of one room is asked "Which room is this?" or put into a room picked; one of several is refused with a
    room, nothing written, and placed by autoplace among the floor's rooms without one."""
    from custom_components.padspan_ha import roomplan_import as RP
    h, conn, mdl, ms, cal = _house(monkeypatch, tmp_path, disk)
    ms.maps_dir = tmp_path
    sq = lambda x0, w=4.0, d=3.0: {"floor_id": "main", "points_m": [[x0, 0], [x0 + w, 0], [x0 + w, d], [x0, d]]}  # noqa: E731
    # The same two rooms twice on the floor: it fits both places alike (a near tie with no one room to name).
    monkeypatch.setattr(mdl, "room_geometry_m", lambda: {"Kitchen": sq(0), "Living room": sq(4), "Kitchen 2": sq(20), "Living room 2": sq(24)})
    two = _b64(_dxf([_lw([(0, 0), (4, 0), (4, 3), (0, 3)]), _lw([(4, 0), (8, 0), (8, 3), (4, 3)]),
                     _text(2, 1.5, "Kitchen"), _text(6, 1.5, "Living room")], units=6))
    frame = RP.plan_frame(PF.parse_plan_file(base64.b64decode(two)))
    assert len(frame["rooms"]) == 2 and RP.one_room(frame) is False
    assert RP.autoplace(frame, {k: v["points_m"] for k, v in {"Kitchen": sq(0)}.items()}, room="Kitchen") is None
    n = len(ms.list_maps())
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=two, name="", room="Kitchen", ask_room=True)
    assert out == {"ok": False, "code": "several_rooms", "message": WM.SCAN_WORDS["several_rooms"]} and len(ms.list_maps()) == n, out
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=two, name="", ask_room=True)
    assert out["ok"] is True and out["placed"] == {"fit": False, "room": None, "picked": False, "near_tie": True}, out.get("placed")
    assert "suggest" not in out and out["map"]["scan"]["room_pick"] is None, "its labels name rooms, but it is of two"
    # A scan with no room outline is of one room when its walls enclose no more than a room: picked, it goes there.
    walls_only = {"walls": [[[0, 0], [5, 0]], [[5, 0], [5, 4]], [[5, 4], [0, 4]], [[0, 4], [0, 0]]], "rooms": [], "openings": []}
    big = {"walls": [[[0, 0], [20, 0]], [[20, 0], [20, 9]], [[20, 9], [0, 9]], [[0, 9], [0, 0]], [[10, 0], [10, 9]]], "rooms": [], "openings": []}
    assert RP.one_room(walls_only) is True and RP.one_room(big) is False
    assert RP.autoplace(walls_only, {"Den": sq(0, 5.5, 4.4)["points_m"]}, room="Den")["picked"] is True
    assert RP.autoplace(big, {"Den": sq(0, 5.5, 4.4)["points_m"]}, room="Den") is None


def test_a_floor_whose_rooms_have_no_outline_still_says_the_scan_was_not_placed(monkeypatch, tmp_path, disk):  # noqa: F811
    h, conn, mdl, ms, cal = _house(monkeypatch, tmp_path, disk)
    ms.maps_dir = tmp_path
    monkeypatch.setattr(mdl, "room_geometry_m", lambda: {"Hall": {"floor_id": "main", "points_m": []},
                                                         "Round room": {"floor_id": "main", "points_m": [[1, 1], [2, 2]]},
                                                         "Loft": {"floor_id": "upstairs", "points_m": [[0, 0], [4, 0], [4, 3], [0, 3]]}})
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=_b64(_dxf(_scan_dxf())), name="")
    assert out["ok"] is True and out["placed"] == {"fit": False, "room": None, "picked": False}, out.get("placed")
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="basement", file_base64=_b64(_dxf(_scan_dxf())), name="")
    assert out["ok"] is True and "placed" not in out, "a floor with no rooms at all: nothing to place among"


def test_a_big_furniture_layer_is_guessed_quickly_and_off_the_event_loop():
    """Review 2026-12-20: every piece was compared with every other on Home Assistant's event loop (2,000 pieces 12 s,
    500 beds and 1,500 chairs 58 s). Now at most SCAN_GUESS_MAX, each compared only with those near it, in read()."""
    import random
    import time
    from custom_components.padspan_ha import ws_house3d_import as HI
    rnd = random.Random(1)
    cases = [[{**_o(rnd.uniform(0.3, 2.2), rnd.uniform(0.3, 2.2), (rnd.uniform(0, 60), rnd.uniform(0, 60)), rnd.choice([0, 90, 33]))} for _ in range(2000)],
             [_o(1.6, 2.0, (i * 2.5, 0)) for i in range(500)] + [_o(0.5, 0.5, (i * 0.9, 5)) for i in range(1500)],
             [_o(30, 30, (i * 0.01, 0)) for i in range(2000)]]
    for objs in cases:
        t0 = time.perf_counter()
        HI.scan_furniture({"across_m": 200.0, "down_m": 200.0, "objects": objs})
        assert time.perf_counter() - t0 < 2.0
    assert len(HI.guess_scan_furniture(cases[1])) <= HI.SCAN_GUESS_MAX
    src = (_WWW.parents[1] / "ws_maps.py").read_text(encoding="utf-8")
    body = src[src.index("    def read() -> tuple[dict, dict | None, dict | None, list]:"):src.index("    try:\n        parsed, frame, fit, furniture = await hass.async_add_executor_job(read)")]
    assert "scan_furniture(frame)" in body and src.count("scan_furniture(frame)") == 1, "in the executor's read(), only there"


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


def test_a_unit_slip_is_asked_and_read_in_that_unit_only_on_the_press(monkeypatch, tmp_path, disk):  # noqa: F811
    h, conn, mdl, ms, cal = _house(monkeypatch, tmp_path, disk)
    ms.maps_dir = tmp_path
    monkeypatch.setattr(mdl, "room_geometry_m", lambda: {"Study": {"floor_id": "main", "points_m": _ROOM_4x3["Study"]}})
    feet = _b64(_room_dxf(4 / 0.3048, 3 / 0.3048, 6))
    n = len(ms.list_maps())
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=feet, name="", ask_unit=True, ask_room=True)
    assert out == {"ok": False, "code": "unit_slip", "message": WM.SCAN_WORDS["unit_ft"], "unit_slip": "ft"} and len(ms.list_maps()) == n
    kept = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=feet, name="")
    assert kept["ok"] is True and kept["unit_slip"] == "ft", "drawn as it is when asked not to ask, and said"
    fixed = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=feet, name="", ask_unit=True, unit_fix="ft")
    t = mdl.map_transform(fixed["map"]["id"])
    assert fixed["ok"] is True and "unit_slip" not in fixed and (t["scale_x_m"], t["scale_y_m"]) == (5.0, 4.0), "4 x 3 m and half a metre round"
    assert fixed["placed"]["room"] == "Study"
    # In inches, a floor too big for a house: refused, and said why it may be; read in inches, drawn.
    inch = 1 / 0.0254
    big = _b64(_dxf([_lw([(0, 0), (12 * inch, 0), (12 * inch, 9 * inch), (0, 9 * inch)]), _lw([(0, 0), (6 * inch, 0), (6 * inch, 9 * inch), (0, 9 * inch)])], units=6))
    out = _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=big, name="", ask_unit=True)
    assert out == {"ok": False, "code": "too_large", "message": WM.SCAN_WORDS["too_big"], "unit_slip": "in"}
    assert _call(WM.ws_maps_scan_create, h, conn, floor_id="main", file_base64=big, name="", unit_fix="in")["ok"] is True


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
