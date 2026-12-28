"""A room scan corrects its floor plan's scale (scan_correct.py, 2026-12-18; the owner: "Get the lidar data and correct
the room").

A LiDAR scan is in true metres; a plan's scale is often a guess. The scan is matched to the room traced on a plan of its
floor, says how far off the plan is, and on the owner's press the plan takes the scale the room says while everything
on it stays on its spot of the picture. Held here: the fit reads a room as a rectangle from its walls, so a bay the
scanner put out does not move a side; each direction measured apart when the room's walls run along the picture's
edges, one scale for both otherwise; the preview writes nothing; apply takes a backup first and moves each kind of thing
on the plan to its same picture spot, readings untouched; points the robovac recorded stay where its own map put them;
one Undo puts every record back, and refuses whole once the plan was moved or measured since; a plan with no matching
room says so. After review (2026-12-20): a near-square room keeps its sides the right way round on a plan off by different
amounts across and down; an L-shaped room takes one scale from its area; a poor match or another room is refused; a
receiver in a room only another plan of the floor traces stays; Undo after an edit, a restart, or a failure partway.
A made-up house only: no real house data.

The correction is the engine's (scan_correct.py in the engine package). The cases of the fit are in
tests/engine/test_scan_correct.py, and the cases of the house are in tests/engine/test_scan_correct_commands.py. The
cases here hold the registration of the four legacy handlers and the panel's harnesses.
"""
from __future__ import annotations

import copy
import json
import math
import shutil
import subprocess
from pathlib import Path

import pytest

from custom_components.padspan_ha import house3d_store as H3
from custom_components.padspan_ha import plan_carry as PC
from custom_components.padspan_ha import scan_correct as S
from custom_components.padspan_ha import subzones as SZ
from custom_components.padspan_ha import ws_fabric as F
from custom_components.padspan_ha.const import DATA_FABRIC, DATA_HOUSE3D, DATA_SUBZONES, DOMAIN, MODEL_STORE_KEY
from tests.test_house3d_edit import _DOOR, disk  # noqa: F401  (the on-disk store fixture)
from tests.test_house3d_pieces import _sofa
from tests.test_house3d_store import _run
from tests.test_plan_build import _call
from tests.test_plan_carry import _house as _carry_house
from tests.test_plan_build_write import _backups

# The kitchen as it really is: 3.4 m by 2.4 m, with a bay on its long side pushed 0.4 m out along a metre of it.
_TRUE = (3.4, 2.4)
_BAY = [[0, 0], [3.4, 0], [3.4, 2.4], [2.2, 2.4], [2.2, 2.8], [1.2, 2.8], [1.2, 2.4], [0, 2.4]]
# The plan "n1" (1000 x 800 px, 10 x 8 m, square pixels) has it traced 4 m by 3 m, at [1, 1] - [5, 4]: 15 % too big
# across and 25 % too big down. Corrected, the plan is 8.5 x 6.4 m and the kitchen's middle (3, 2.5) stays where it is,
# so a spot at fraction f of the picture goes from (10 fx, 8 fy) to (0.45 + 8.5 fx, 0.5 + 6.4 fy).
_to = lambda x, y: [round(0.45 + 0.85 * x, 3), round(0.5 + 0.8 * y, 3)]  # noqa: E731
_ROBOT = "[robot] rr_1a2b3c Kitchen (tag 0.12 m above the floor)"
_ROOT = Path(__file__).resolve().parents[1]
_WWW = _ROOT / "custom_components" / "padspan_ha" / "www" / "padspan-ha"
_NODE = shutil.which("node")


def _scan_map(pts: list, name: str = "Kitchen scan", floor: str = "main", walls: list | None = None) -> tuple[dict, dict]:
    """A room scan as ws_maps_scan_create stores it: the outline in fractions of its picture, the walls' ends (`walls`,
    else the outline's corners), its placement its size."""
    walls = walls or pts
    across, down = max(p[0] for p in walls), max(p[1] for p in walls)
    m = {"id": "s1", "name": name, "kind": "scan", "floor_id": floor, "image": {"filename": "room-scan.png", "width": 340, "height": 280},
         "updated": "2026-12-18", "room_bounds": {}, "receivers": [], "beacons": [], "lights": [],
         "scan": {"rooms": [{"name": "Kitchen", "points": [[round(x / across, 4), round(y / down, 4)] for x, y in pts]}],
                  "corners": [[round(x / across, 4), round(y / down, 4)] for x, y in walls]}}
    t = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": across, "scale_y_m": down, "rotation_rad": 0.0, "floor_id": floor,
         "origin_anchored": True}
    return m, t


def _house(monkeypatch, tmp_path, disk, scan=_BAY):  # noqa: F811
    """test_plan_carry's house (n1, its kitchen and hall, a receiver, lights, signal walls, beacons, three calibration
    points), with a robovac's point in the kitchen, sub-zones, a sofa and a door, a light in no room, and the scan."""
    h, conn, mdl, ms, cal = _carry_house(monkeypatch, tmp_path, disk)
    ms.get_map("g1")["floor_id"] = "upper"         # the fixture's other plan of the main floor covers n1: nothing would stand free
    sm, st = _scan_map(scan)
    ms.data["maps"].append(sm)
    mdl.data["map_transforms"]["s1"] = st
    # A robovac's stop: where its own map, lined up with the house, says it stood (vacuum_use.stop_point).
    cal.data["points"].append({"id": "cp_r", "label": _ROBOT, "room": "Kitchen", "map_id": "", "floor_id": "main", "x_m": 3.0, "y_m": 2.0,
                               "x_frac": 0.5, "y_frac": 0.5, "scanner_readings": {"AA:BB": -58}, "weight": 0.5,
                               "collected_at": "2026-12-01T00:00:00+00:00"})
    _run(mdl.async_set_light_position_m("light.porch", 0.5, 7.0, "main"))          # on the picture, in no room
    zs = _run(SZ.async_get_store(h))
    for z in ({"name": "Desk", "floor_id": "main", "points_m": [[2, 2], [3, 2], [3, 3]]},
              {"name": "Sink", "floor_id": "main", "type": "circle", "cx_m": 4.0, "cy_m": 3.0, "r_m": 0.5},
              {"name": "Bench", "floor_id": "main", "type": "circle", "cx_m": 8.0, "cy_m": 3.0, "r_m": 0.5}):
        _run(zs.async_put(None, z))
    h3 = _run(H3.async_get_store(h))
    assert _run(h3.async_write({**h3.data, "pieces": {"fur_00000001": _sofa(id="fur_00000001", floor_id="main", x_m=2.5, y_m=2.5),
                                                      "fur_00000002": _sofa(id="fur_00000002", floor_id="main", x_m=7.5, y_m=4.0)},
                                "openings": {"door_0a1b2c3d": {**_DOOR, "a_m": [1.0, 2.0], "b_m": [1.0, 2.9]}}}))
    PC.attach(h)
    return h, conn, mdl, ms, cal


def _everything(h, mdl, ms, cal) -> str:
    """Every store a correction writes, as bytes."""
    dom = h.data[DOMAIN]
    return json.dumps({"model": mdl.data, "maps": ms.data, "cal": cal.data, "fabric": dom[DATA_FABRIC].data,
                       "zones": dom[DATA_SUBZONES].data, "h3": dom[DATA_HOUSE3D].data}, sort_keys=True, default=str)


def _preview(h, conn, **kw):
    return _call(S.ws_scan_correct_preview, h, conn, scan_id="s1", **kw)


def _apply(h, conn, **kw):
    return _call(S.ws_scan_correct_apply, h, conn, **{"scan_id": "s1", "map_id": "n1", "room": "Kitchen", **kw})


def _near(P: list, Q: list, tol: float) -> bool:
    return len(P) == len(Q) and all(math.dist(a[:2], b[:2]) <= tol for a, b in zip(P, Q))


def _xy(v: dict) -> list[float]:
    return [round(float(v["x_m"]), 3), round(float(v["y_m"]), 3)]


def _box(a: float, b: float, at: float = 0.2, plan: tuple[float, float] = (10.0, 10.0)) -> list:
    """A room a x b m as traced on a picture that is `plan` metres across and down: fractions."""
    return [[at, at], [at + a / plan[0], at], [at + a / plan[0], at + b / plan[1]], [at, at + b / plan[1]]]


def _turn(P: list, deg: float) -> list:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [[x * c - y * s, x * s + y * c] for x, y in P]


# A 10 x 10 m plan on a square picture given 11.4 x 13.3 m: 14 % too big across, 33 % too big down (as the owner's was).
_OFF = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 11.4, "scale_y_m": 13.3, "rotation_rad": 0.0}


_ELL = [[0, 0], [4, 0], [4, 2], [2, 2], [2, 4], [0, 4]]                     # 4 x 4 m, a 2 x 2 corner cut out
_ELL_LONG = [[0, 0], [5, 0], [5, 1.5], [3, 1.5], [3, 3], [0, 3]]           # 5 x 3 m, a 2 x 1.5 notch
_RIGHT = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0, "scale_y_m": 10.0, "rotation_rad": 0.0}


# ═══ by hand (owner, 2026-12-20: "a tool for overlay alignment and maybe tie point to another map") ═══════════════

# The kitchen as it truly is on n1's picture: its 3.4 x 2.4 m from [0.1, 0.125] to [0.5, 0.5], so a spot (x, y) of the
# scan's room is at the plan's fraction (0.1 + x / 8.5, 0.125 + y / 6.4); the scan's own picture is 3.4 x 2.8 m.
_PLAN_AT = lambda x, y: [0.1 + x / 8.5, 0.125 + y / 6.4]  # noqa: E731
_SCAN_AT = lambda x, y: [x / 3.4, y / 2.8]  # noqa: E731
_CORNERS = [(0, 0), (3.4, 0), (3.4, 2.4), (0, 2.4)]
_N1 = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0, "scale_y_m": 8.0, "rotation_rad": 0.0}


def _tie(*spots, off=None):
    """Tie points at these spots of the room, each the same spot on the scan and on n1 (`off`: {i: [dx, dy]} a tap
    that missed on the plan, in fractions)."""
    return [[_SCAN_AT(x, y), [a + (off or {}).get(i, [0, 0])[0], b + (off or {}).get(i, [0, 0])[1]]]
            for i, (x, y) in enumerate(spots) for a, b in [_PLAN_AT(x, y)]]


def _hand_preview(h, conn, hand, **kw):
    return _call(S.ws_scan_correct_preview, h, conn, scan_id="s1", hand=hand, **kw)


def _hand_apply(h, conn, hand, map_id=None, **kw):
    return _call(S.ws_scan_correct_apply, h, conn, scan_id="s1", map_id=map_id or hand["with"], hand=hand, **kw)


_SPOTS = [*_CORNERS, (1.7, 2.4), (1.7, 0), (0, 1.2), (3.4, 1.2)]       # the corners and the middle of each wall


def _measured_maps(h, mdl, ms):
    """A robovac's map (imported: its picture's name says so) and another room scan of the kitchen, both on the main floor."""
    for mid, name, extra in (("rv1", "Robovac map", {"image": {"filename": "rv1.png", "original_filename": "vacuum_map.png", "width": 500, "height": 400}}),
                             ("s2", "Kitchen again", {"kind": "scan", "image": {"filename": "s2.png", "original_filename": "room-scan.png", "width": 500, "height": 400},
                                                      "scan": {"rooms": [{"name": "Kitchen", "points": [[0, 0], [1, 0], [1, 1], [0, 1]]}], "corners": []}})):
        ms.data["maps"].append({"id": mid, "name": name, "floor_id": "main", "room_bounds": {}, "receivers": [], "beacons": [], "lights": [], **extra})
    mdl.data["map_transforms"]["rv1"] = {"origin_x_m": -0.7, "origin_y_m": 0.4, "scale_x_m": 12.0, "scale_y_m": 9.6, "rotation_rad": 0.2,
                                        "shear_rad": 0.0, "floor_id": "main"}
    mdl.data["map_transforms"]["s2"] = {"origin_x_m": 0.5, "origin_y_m": 0.8, "scale_x_m": 5.0, "scale_y_m": 4.0, "rotation_rad": -0.05,
                                        "floor_id": "main", "origin_anchored": True}     # the kitchen scanned again, with the hall door


# ═══ the owner's picks, 2026-12-20: size and stretch apart, check points, corners, a measured map's size and identity ═══

def test_the_commands_are_an_administrators_and_registered():
    from custom_components.padspan_ha import websocket as W
    src = open(W.__file__, encoding="utf-8").read()
    assert "scan_correct" in src
    assert S.WS_COMMANDS == (S.ws_scan_correct_preview, S.ws_scan_correct_apply, S.ws_scan_correct_undo, S.ws_scan_correct_hide_note)


@pytest.mark.skipif(_NODE is None, reason="node is not installed")
def test_the_panel_card_and_the_size_note():
    """tests/js/scan_correct.mjs: the card and the note through the real Mapping view, against a fake server."""
    res = subprocess.run([_NODE, str(_ROOT / "tests" / "js" / "scan_correct.mjs"), str(_WWW)], capture_output=True, text=True, timeout=180)
    lines = [ln for ln in res.stdout.splitlines() if ln.startswith("{")]
    assert lines, f"the harness itself failed:\n{res.stderr[-3000:]}"
    out = json.loads(lines[-1])
    assert len(out["cases"]) >= 60 and not out["failures"], json.dumps(out["failures"], indent=1)


@pytest.mark.skipif(_NODE is None, reason="node is not installed")
def test_the_panel_line_up_by_hand():
    """tests/js/scan_lineup.mjs: the overlay's maths, the tie points and their misses, the floor's maps, what a line-up
    sends, through the real Mapping view, against a fake server."""
    res = subprocess.run([_NODE, str(_ROOT / "tests" / "js" / "scan_lineup.mjs"), str(_WWW)], capture_output=True, text=True, timeout=180)
    lines = [ln for ln in res.stdout.splitlines() if ln.startswith("{")]
    assert lines, f"the harness itself failed:\n{res.stderr[-3000:]}"
    out = json.loads(lines[-1])
    assert len(out["cases"]) >= 55 and not out["failures"], json.dumps(out["failures"], indent=1)
