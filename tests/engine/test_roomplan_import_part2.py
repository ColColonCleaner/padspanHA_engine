"""Unit tests for roomplan_import.py (gap #7 tier 2 of the best-in-class
roadmap, docs/BEST_IN_CLASS_ROADMAP.md) and its websocket command.

No real RoomPlan export was available during development — these tests build
small hand-made CapturedRoom / CapturedStructure documents in the structure
Apple documents and JSONEncoder writes (sources in roomplan_import.py's
docstring): flat column-major 4x4 transforms, enum categories as
{"name": {}}, floors with polygonCorners, sections with label + center. No
real house data.

Held here too: with the setting off (the default) nothing changes — the
command refuses, and the Rooms tab's picker, button and .sh3d path are the
ones they were.
"""
from __future__ import annotations
import io
import math
import zipfile
from padspan_engine.roomplan_import import LEVEL_ID, RoomPlanParseError, parse_roomplan


# ── fixture builders ─────────────────────────────────────────────────────────

def _wall_tf(cx: float, cz: float, angle_deg: float, cy: float = 1.25) -> list[float]:
    """A vertical surface: right = (cos, 0, sin), up = +Y; column-major."""
    c, s = math.cos(math.radians(angle_deg)), math.sin(math.radians(angle_deg))
    return [c, 0, s, 0,  0, 1, 0, 0,  -s, 0, c, 0,  cx, cy, cz, 1]


def _floor_tf(cx: float, cz: float) -> list[float]:
    """A horizontal surface: local X → world X, local Y → world Z."""
    return [1, 0, 0, 0,  0, 0, 1, 0,  0, -1, 0, 0,  cx, 0, cz, 1]


def _surface(category, tf, dims, **extra):
    return {"identifier": "00000000-0000-0000-0000-000000000000", "category": category,
            "confidence": {"high": {}}, "dimensions": dims, "transform": tf,
            "completedEdges": [], "parentIdentifier": None, "curve": None, "story": 0, **extra}


def _walls(x0: float, z0: float, w: float, d: float) -> list[dict]:
    return [
        _surface({"wall": {}}, _wall_tf(x0 + w / 2, z0, 0), [w, 2.5, 0]),
        _surface({"wall": {}}, _wall_tf(x0 + w, z0 + d / 2, 90), [d, 2.5, 0]),
        _surface({"wall": {}}, _wall_tf(x0 + w / 2, z0 + d, 180), [w, 2.5, 0]),
        _surface({"wall": {}}, _wall_tf(x0, z0 + d / 2, 270), [d, 2.5, 0]),
    ]


def _floor(x0: float, z0: float, w: float, d: float, corners: bool = True) -> dict:
    hw, hd = w / 2, d / 2
    extra = {"polygonCorners": [[-hw, -hd, 0], [hw, -hd, 0], [hw, hd, 0], [-hw, hd, 0]]} if corners else {}
    return _surface({"floor": {}}, _floor_tf(x0 + hw, z0 + hd), [w, d, 0], **extra)


def _room(x0=0.0, z0=0.0, w=4.0, d=3.0, *, floors=True, corners=True, sections=None, story=0) -> dict:
    return {
        "identifier": "11111111-1111-1111-1111-111111111111",
        "story": story,
        "version": 2,
        "walls": _walls(x0, z0, w, d),
        "doors": [_surface({"door": {"isOpen": True}}, _wall_tf(x0 + 1, z0, 0, cy=1.0), [0.9, 2.0, 0])],
        "windows": [_surface({"window": {}}, _wall_tf(x0 + w, z0 + 1, 90, cy=1.5), [1.2, 1.0, 0])],
        "openings": [],
        "floors": [_floor(x0, z0, w, d, corners)] if floors else [],
        "objects": [{"identifier": "22222222-2222-2222-2222-222222222222", "category": {"table": {}},
                     "confidence": {"medium": {}}, "dimensions": [1.2, 0.75, 0.8],
                     "transform": _wall_tf(x0 + 2, z0 + 1.5, 0, cy=0.375), "parentIdentifier": None,
                     "attributes": {}, "story": story}],
        "sections": sections if sections is not None else [
            {"label": {"kitchen": {}}, "center": [x0 + w / 2, 0, z0 + d / 2], "story": story}],
    }


# ── RoomPlan's USDZ (2026-11-16): the zip of text layers every RoomPlan app can share ───────────────────────────────
# Built here in the layout two real exports had (roomplan_import.py's note): a layer per element with its category and
# UUID in customData, the parametric form a unit cube scaled to its width and height, the mesh form its points, each
# with `matrix4d xformOp:transform` (rows right, up, normal, position), and a root layer naming the room.
def _usd_matrix(tf: list[float]) -> str:
    return "( " + ", ".join("(" + ", ".join(repr(float(v)) for v in tf[i:i + 4]) + ")" for i in (0, 4, 8, 12)) + " )"


def _usd_layer(name: str, category: str, uid: str, tf: list[float], dims: list[float], mesh: bool, grow: float = 0.0) -> str:
    head = (f'#usda 1.0\ndef Xform "{name}" (\n    customData = {{\n        string Category = "{category}"\n'
            f'        string UUID = "{uid}"\n    }}\n)\n{{\n')
    if not mesh:
        return head + (f'    def Cube "{name}"\n    {{\n        double size = 1\n        double3 xformOp:scale = ({dims[0]}, {dims[1]}, {dims[2] or 0.0001})\n'
                       f"        matrix4d xformOp:transform = {_usd_matrix(tf)}\n    }}\n}}\n")
    hw, hh = dims[0] / 2 + grow, dims[1] / 2
    dz = -(dims[2] or 0.16)
    pts = [(-hw, -hh, 0), (hw, -hh, 0), (hw, hh, 0), (-hw, hh, 0), (-hw, -hh, dz), (hw, -hh, dz), (hw, hh, dz), (-hw, hh, dz)]
    return head + (f'    def Mesh "{name}"\n    {{\n        int[] faceVertexIndices = [0, 1, 2, 0, 2, 3, 4, 6, 5, 4, 7, 6]\n'
                   f"        point3f[] points = [{', '.join(str(p) for p in pts)}]\n"
                   f"        matrix4d xformOp:transform = {_usd_matrix(tf)}\n    }}\n}}\n")


def _usdz(doc: dict, forms=("Parametric", "Mesh", "Model"), section="kitchen0") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        z.writestr("Room.usda", '#usda 1.0\ndef Xform "Room"\n{\n    def Xform "Section_grp" (\n        kind = "group"\n    )\n    {\n'
                   f'        def Xform "{section}" (\n            kind = "assembly"\n        )\n        {{\n'
                   "            matrix4d xformOp:transform = ( (1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (2.0, 0.7, 1.5, 1) )\n        }\n    }\n}\n")
        n = 0
        for key, cat in (("walls", "Wall"), ("doors", "Door(Isopen: True)"), ("windows", "Window"), ("openings", "Opening"),
                         ("floors", "Floor"), ("objects", "Table")):
            for el in doc.get(key) or []:
                n += 1
                for form in forms:
                    mesh = form != "Parametric" or key == "floors"
                    grow = 0.16 if mesh and key == "walls" else 0.0
                    z.writestr(f"assets/{form}/{cat[:4]}/{cat[:4]}{n}.usda", _usd_layer(f"{cat[:4]}{n}", cat, f"UUID-{n}", el["transform"], el["dimensions"], mesh, grow))
        z.writestr("assets/Model/Table/Table.rooms.usdc", b"PXR-USDC binary, never read")
    return buf.getvalue()


def test_a_scan_is_turned_to_its_walls_and_drawn_to_scale():
    from padspan_engine import maps_store as MS
    from padspan_engine.roomplan_import import plan_frame
    doc = _room(0.0, 0.0, 4.0, 3.0)
    # The phone pointed 25 degrees off the walls: every transform turned about the origin.
    c, s = math.cos(math.radians(25)), math.sin(math.radians(25))

    def turn(tf):
        out = list(tf)
        for i in (0, 4, 8, 12):
            x, z = tf[i], tf[i + 2]
            out[i], out[i + 2] = x * c - z * s, x * s + z * c
        return out

    for key in ("walls", "doors", "windows", "floors", "objects"):
        for el in doc[key]:
            el["transform"] = turn(el["transform"])
    f = plan_frame(parse_roomplan(_usdz(doc)))
    assert (f["across_m"], f["down_m"]) in ((5.0, 4.0), (4.0, 5.0)), "the room's 4 x 3 m and half a metre round it, whichever way up"
    assert all(abs(a[0] - b[0]) < 0.002 or abs(a[1] - b[1]) < 0.002 for a, b in f["walls"]), "every wall along an axis"
    assert len(f["rooms"]) == 1 and len(f["openings"]) == 2
    png, w, h = MS.scan_plan_png(f)
    assert (w, h) == (round(f["across_m"] * 100), round(f["down_m"] * 100)) and MS._decode_png_to_rgba(png, w, h) is not None
    assert plan_frame({"walls": [], "rooms": []}) is None


def test_the_furniture_is_turned_with_the_plan_and_drawn_faintly():
    from padspan_engine import maps_store as MS
    from padspan_engine.roomplan_import import plan_frame
    f = plan_frame(parse_roomplan(_usdz(_room(0.0, 0.0, 4.0, 3.0))))
    assert len(f["objects"]) == 1 and f["objects"][0]["category"] == "table" and f["objects"][0]["center_m"] == [2.5, 2.0], f["objects"]
    png, w, h = MS.scan_plan_png(f)
    rgba = MS._decode_png_to_rgba(png, w, h)
    grey = lambda x, y: rgba[(y * w + x) * 4]  # noqa: E731
    cx, cy, half = 250, 200, 60                      # the table: 1.2 m across at 100 px a metre, round (2.5, 2.0)
    assert grey(cx - half, cy) == 0xB8 and grey(cx + half, cy) == 0xB8 and grey(cx + 10, cy + 13) == 0xFF, "its outline, not filled"
    assert grey(50, 200) == 0x28 or grey(51, 200) == 0x28, "a wall stays the darkest thing on the plan"
