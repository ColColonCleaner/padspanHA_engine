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
import math

import pytest

from padspan_engine import plan_file_import as PF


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
    from padspan_engine import ws_house3d_import as HI
    [g] = HI.guess_scan_furniture([{**_o(w, d, turn=30), **({"marks": list(marks)} if marks else {})}])
    assert (g["category"], g["height_m"], g["height_guessed"]) == (kind, height, True), g
    assert g["size_m"] == [w, d] and g["angle_deg"] == 30 and "marks" not in g, "where it stands and its footprint as the DXF drew them"


def test_what_is_drawn_inside_a_dxf_piece_tells_a_bed_and_a_sofa_from_a_table():
    """A line across a piece near one end (a bed's pillow line), a line along it near a long side (a sofa's back), a
    shape on it (a pillow): read from the DXF's own lines (plan_file_import._marks), its outline no mark."""
    from padspan_engine import roomplan_import as RP
    from padspan_engine import ws_house3d_import as HI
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
    from padspan_engine import ws_house3d_import as HI
    bed = _o(1.7, 2.3, (2.0, 2.0))
    pillows = [_o(0.55, 0.35, (1.7, 1.1)), _o(0.55, 0.35, (2.3, 1.1))]
    rings = [_o(0.8, 0.8, (6.0, 3.0), 40), _o(0.53, 0.53, (6.0, 3.0), 40), _o(0.13, 0.13, (6.0, 3.0), 44)]
    by_bed, away = _o(0.53, 0.6, (3.15, 1.0)), _o(0.55, 0.64, (3.3, 4.2))
    got = HI.guess_scan_furniture([bed, *pillows, *rings, by_bed, away])
    assert [(g["category"], g["height_m"], g["center_m"]) for g in got] == [
        ("bed", 0.55, [2.0, 2.0]), ("table", 0.75, [6.0, 3.0]), ("storage", 0.6, [3.15, 1.0]), ("chair", 0.85, [3.3, 4.2])], got
