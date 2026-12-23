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

import asyncio
import base64
import inspect
import io
import json
import math
import re
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from custom_components.padspan_ha import ws_floorplan_import as WFI
from custom_components.padspan_ha.const import DATA_SETTINGS, DOMAIN
from custom_components.padspan_ha.roomplan_import import LEVEL_ID, RoomPlanParseError, parse_roomplan
from custom_components.padspan_ha.settings_store import DEFAULT_SETTINGS
from custom_components.padspan_ha.sh3d_import import parse_sh3d

_CC = Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha"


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


def _bytes(doc) -> bytes:
    return json.dumps(doc).encode("utf-8")


def _lowered(doc: dict, by: float) -> dict:
    """The same scan with its zero `by` metres higher: everything in it that much lower (a scan's zero is the phone's
    height where it began, never the floor)."""
    for cap in [doc, *_list_of(doc, "rooms")]:
        for key in ("walls", "doors", "windows", "openings", "floors", "objects"):
            for el in _list_of(cap, key):
                el["transform"][13] -= by
    return doc


def _list_of(d: dict, key: str) -> list:
    return [x for x in d.get(key) or [] if isinstance(x, dict)]


def _scanned_room(x0=0.0, z0=0.0, w=4.0, d=3.0, *, below=1.4, story=0) -> dict:
    """_room with a plain opening of each sort, a doorway (down to the floor) on the back wall and a pass-through (a
    sill of 1.05 m) on the left one, and its zero `below` metres above its floor."""
    doc = _room(x0, z0, w, d, story=story)
    doc["openings"] = [_surface({"opening": {}}, _wall_tf(x0 + 2.5, z0 + d, 180, cy=1.05), [1.0, 2.1, 0]),
                       _surface({"opening": {}}, _wall_tf(x0, z0 + 1.5, 270, cy=1.5), [1.4, 0.9, 0])]
    return _lowered(doc, below)


def _ring_set(points):
    return {tuple(p) for p in points}


def _heights(result) -> list:
    return sorted((o["kind"], o["width_m"], o["sill_m"], o["head_m"]) for o in result["openings"])


_SCANNED = [("door", 0.9, 0.0, 2.0), ("opening", 1.0, 0.0, 2.1), ("opening", 1.4, 1.05, 1.95), ("window", 1.2, 1.0, 2.0)]


# ── the websocket command, and nothing changes while it's off ───────────────

def _hass(on: bool | None):
    data = {} if on is None else {"roomplan_import_enabled": on}

    async def _job(fn, *args):
        return fn(*args)
    return SimpleNamespace(data={DOMAIN: {DATA_SETTINGS: SimpleNamespace(data=data)}},
                           async_add_executor_job=_job)


def _call(handler, h, msg):
    conn = MagicMock()
    asyncio.new_event_loop().run_until_complete(handler(h, conn, {"id": 5, **msg}))
    if conn.send_error.called:
        return {"error": conn.send_error.call_args[0][1], "message": conn.send_error.call_args.kwargs.get("message") or conn.send_error.call_args[0][2]}
    return conn.send_result.call_args[0][1]


def _rp(h, b64):
    return _call(WFI.ws_floorplan_import_roomplan, h,
                 {"type": "padspan_ha/floorplan_import_roomplan", "roomplan_base64": b64})


_B64 = base64.b64encode(_bytes(_room())).decode("ascii")


def test_off_by_default_and_refused_while_off():
    assert DEFAULT_SETTINGS["roomplan_import_enabled"] is False
    for on in (None, False):
        out = _rp(_hass(on), _B64)
        assert out["error"] == WFI.ROOMPLAN_OFF_CODE


def test_on_it_parses_the_upload():
    out = _rp(_hass(True), _B64)
    assert out["source"] == "roomplan" and out["rooms"][0]["name"] == "Kitchen"


@pytest.mark.parametrize("b64,code", [
    ("A" * ((WFI.MAX_SH3D_BYTES * 4) // 3 + 8), "upload_too_large"),
    ("not base64!!", "bad_base64"),
    (base64.b64encode(b"{}").decode("ascii"), "parse_failed"),
], ids=["too-large", "bad-base64", "not-roomplan"])
def test_same_upload_cap_and_errors_as_the_sh3d_command(b64, code):
    assert _rp(_hass(True), b64)["error"] == code


def test_admin_gated_with_its_own_schema_and_registered_beside_sh3d():
    src = inspect.getsource(WFI)
    at = src.index("async def ws_floorplan_import_roomplan(")
    assert "@websocket_api.require_admin" in src[src.rindex("@websocket_api.websocket_command(", 0, at):at]
    schema = WFI.ws_floorplan_import_roomplan.ws_schema
    assert {str(k) for k in schema} == {"type", "roomplan_base64"}
    assert schema["type"] == "padspan_ha/floorplan_import_roomplan"
    ws = (_CC / "websocket.py").read_text(encoding="utf-8")
    assert ("async_register_command(hass, ws_floorplan_import_sh3d)\n"
            "    websocket_api.async_register_command(hass, ws_floorplan_import_roomplan)") in ws


def test_the_sh3d_command_is_unchanged_and_ignores_the_setting():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Home.xml", '<home><room name="A"><point x="0" y="0"/><point x="100" y="0"/>'
                                '<point x="100" y="100"/></room></home>')
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    for on in (None, False, True):
        out = _call(WFI.ws_floorplan_import_sh3d, _hass(on),
                    {"type": "padspan_ha/floorplan_import_sh3d", "sh3d_base64": b64})
        assert out == parse_sh3d(buf.getvalue())
    assert {str(k) for k in WFI.ws_floorplan_import_sh3d.ws_schema} == {"type", "sh3d_base64"}


def test_the_rooms_tab_is_the_sh3d_one_while_off():
    js = (_CC / "www" / "padspan-ha" / "views" / "maps.js").read_text(encoding="utf-8")
    # Advanced map creation's once that add-on is on sale (editions.js addonGate); everyone's until then.
    assert 'const roomplanOn = ctx.state.settings?.roomplan_import_enabled === true && _addonGate(ctx.state.settings, "maps");' in js
    assert 'fileInput.accept = roomplanOn ? ".sh3d,.json,.usdz" : ".sh3d";' in js
    assert 'roomplanOn ? t("📐 Import floorplan (.sh3d, RoomPlan .usdz or .json)") : t("📐 Import floorplan (.sh3d)")' in js
    # only a .json file, and only while on, goes to the RoomPlan command
    assert ('const parsed = roomplanOn && /\\.(json|usdz)$/i.test(file.name || "")\n'
            '          ? await ctx.actions.wsCall("padspan_ha/floorplan_import_roomplan", { roomplan_base64: b64 })\n'
            '          : await ctx.actions.wsCall("padspan_ha/floorplan_import_sh3d", { sh3d_base64: b64 });') in js
    # an .sh3d import keeps its label (parse_sh3d has no "source")
    assert 'label: raw.source === "roomplan" ? t("Imported (RoomPlan)") : t("Imported (SH3D)")' in js
    assert '"source"' not in inspect.getsource(parse_sh3d)


def test_nothing_new_in_the_usage_report():
    from custom_components.padspan_ha import telemetry as T
    assert "roomplan_import_enabled" not in T._FEATURE_FLAGS
    # 0.38.160: only whether it is turned on, sent only when it is (never a scan or its rooms).
    src = (_CC / "telemetry.py").read_text(encoding="utf-8")
    assert src.count("roomplan") == 1 and '"roomplan_import_enabled": "plan_scan_import"' in src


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
    from custom_components.padspan_ha import maps_store as MS
    from custom_components.padspan_ha.roomplan_import import plan_frame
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


# ── Tuned against fourteen real exports (2026-11-16) ─────────────────────────────────────────────────────────────────
def _l_floor_layer(thick: float) -> str:
    """An L-shaped floor as RoomPlan's mesh has it: its top face at z = 0 as triangles, its underside `thick` below
    (0.0001 m in the parametric form: the underside must not be taken for the top), a corner repeated per triangle."""
    top = [(-2, -1.5), (2, -1.5), (2, 0.5), (0, 0.5), (0, 1.5), (-2, 1.5)]
    tris = [(0, 1, 2), (0, 2, 3), (0, 3, 4), (0, 4, 5)]
    pts, idx = [], []
    for z, flip in ((0.0, False), (-thick, True)):
        for a, b, c in tris:
            idx += [len(pts) + k for k in ((0, 2, 1) if flip else (0, 1, 2))]
            pts += [(top[a][0], top[a][1], z), (top[b][0], top[b][1], z), (top[c][0], top[c][1], z)]
    return ('#usda 1.0\ndef Xform "Floor0" (\n    customData = {\n        string Category = "Floor"\n        string UUID = "F-1"\n    }\n)\n{\n'
            f'    def Mesh "Floor0"\n    {{\n        int[] faceVertexIndices = [{", ".join(map(str, idx))}]\n'
            f"        point3f[] points = [{', '.join(str(p) for p in pts)}]\n"
            f"        matrix4d xformOp:transform = {_usd_matrix(_floor_tf(5.0, 5.0))}\n    }}\n}}\n")


def test_the_furniture_is_turned_with_the_plan_and_drawn_faintly():
    from custom_components.padspan_ha import maps_store as MS
    from custom_components.padspan_ha.roomplan_import import plan_frame
    f = plan_frame(parse_roomplan(_usdz(_room(0.0, 0.0, 4.0, 3.0))))
    assert len(f["objects"]) == 1 and f["objects"][0]["category"] == "table" and f["objects"][0]["center_m"] == [2.5, 2.0], f["objects"]
    png, w, h = MS.scan_plan_png(f)
    rgba = MS._decode_png_to_rgba(png, w, h)
    grey = lambda x, y: rgba[(y * w + x) * 4]  # noqa: E731
    cx, cy, half = 250, 200, 60                      # the table: 1.2 m across at 100 px a metre, round (2.5, 2.0)
    assert grey(cx - half, cy) == 0xB8 and grey(cx + half, cy) == 0xB8 and grey(cx + 10, cy + 13) == 0xFF, "its outline, not filled"
    assert grey(50, 200) == 0x28 or grey(51, 200) == 0x28, "a wall stays the darkest thing on the plan"


# ── Autoplace (2026-11-16): a scan put where its outline fits a floor's drawn rooms ──────────────────────────────────
def _scan_of(poly, turn_deg=0.0, shift=(0.0, 0.0), doors=()):
    """A scan of one room whose outline in the house is `poly`, as a phone that started elsewhere and pointed another
    way would have it, put through plan_frame (its own frame: walls along the axes, half a metre round it)."""
    from custom_components.padspan_ha.roomplan_import import plan_frame
    c, s = math.cos(math.radians(turn_deg)), math.sin(math.radians(turn_deg))
    mv = lambda p: [p[0] * c - p[1] * s + shift[0], p[0] * s + p[1] * c + shift[1]]  # noqa: E731
    q = [mv(p) for p in poly]
    return plan_frame({"walls": [{"a_m": q[i - 1], "b_m": q[i]} for i in range(len(q))], "rooms": [{"name": None, "points_m": q}],
                       "openings": [{"kind": "door", "a_m": mv(a), "b_m": mv(b)} for a, b in doors], "objects": []})


def _landed(frame, fit):
    c, s = math.cos(fit["rotation_rad"]), math.sin(fit["rotation_rad"])
    return [[fit["origin_x_m"] + p[0] * c - p[1] * s, fit["origin_y_m"] + p[0] * s + p[1] * c] for p in frame["rooms"][0]["points_m"]]


_HOUSE = {"Kitchen": [[10, 5], [14, 5], [14, 8], [10, 8]],                              # 4 x 3
          "Living": [[14, 5], [20.5, 5], [20.5, 9.5], [14, 9.5]],                       # 6.5 x 4.5
          "Den": [[10, 8], [13, 8], [13, 10], [12, 10], [12, 12], [10, 12]]}            # an L


# ── The room picked at upload (2026-12-20): there alone, whatever the sizes, turned by its walls ──────────────────────
def _drawn(poly, sx=1.0, sy=1.0, turn_deg=0.0, at=(0.0, 0.0)):
    """`poly` drawn sx and sy times its size along its own axes, turned and moved: a room drawn on a plan whose scale
    is off."""
    cx, cy = sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly)
    c, s = math.cos(math.radians(turn_deg)), math.sin(math.radians(turn_deg))
    out = []
    for x, y in poly:
        u, v = (x - cx) * sx, (y - cy) * sy
        out.append([at[0] + u * c - v * s, at[1] + u * s + v * c])
    return out


def _axes_off(fit, frame, room_turn_deg):
    """How far (degrees) the landed scan's walls are from the room's edges, modulo a quarter turn."""
    d = (math.degrees(fit["rotation_rad"]) - room_turn_deg) % 90.0
    return min(d, 90.0 - d)
