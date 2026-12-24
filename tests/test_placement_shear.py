# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""σ — the sixth degree of freedom of a map's placement.

A placement is written down as `origin_x_m, origin_y_m, scale_x_m, scale_y_m,
rotation_rad`. Five numbers can only describe a placement whose two axes are
SQUARE to each other, and the renderer draws placements whose axes are not:

  * a Point Align full transform, which solves a raw 2x2 and can shear;
  * a MIRRORED placement, which five fields cannot express at all;
  * any ROTATED placement on an anchor whose two axis scales disagree — the
    world→metre map is then not conformal, so perpendicular world axes come
    out non-perpendicular in metres with no Point Align anywhere near it.

All three were recorded as the nearest square placement. `shear_rad` closes
that: σ is the y axis's lean away from perpendicular, wrapped to (-π, π],

    metres = origin + R(ρ) · [[Sx, -Sy·sin σ], [0, Sy·cos σ]] · frac

which is a QR decomposition with a positive leading diagonal — complete over
the invertible 2x2, so the record now holds every affine the renderer can
draw, exactly rather than approximately. σ = 0 is the five-field arithmetic
unchanged and σ = ±π is a mirror, so neither compatibility nor reflection
needs a flag.

The field was ALREADY REACHING DISK before this: the photo-divorce migration
copies the whole of `legacy_stack_metre_transform`'s output into the record, and
nothing read it. It was written through an `abs()`, so +5° and -5° of lean
both stored +0.087266 — which is why the backfill class at the bottom exists.
"""

from __future__ import annotations

import json
import math
import shutil
import struct
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.padspan_ha import fabric_truth
from custom_components.padspan_ha.model_store import ModelStore
from tests.engine.store_fakes import seed_world_gauge, migration_backup, maps_store_with


_ROOT = Path(__file__).resolve().parents[1]
_VIEWS = _ROOT / "custom_components" / "padspan_ha" / "www" / "padspan-ha" / "views"
_NODE = shutil.which("node")

_ANCHOR = {"m_per_unit": 20.0}
_FRACS = [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0), (0.5, 0.5), (0.137, 0.911)]


def _store(transforms: dict) -> ModelStore:
    s = ModelStore.__new__(ModelStore)
    s.hass = MagicMock()
    s.store = AsyncMock()
    s.store.async_save = AsyncMock()
    s.data = {"map_transforms": transforms}
    s.fabric = None
    return s


def _affine_map(a: float, b: float, c: float, d: float, mid: str = "m") -> dict:
    """A 1600x1200 map placed by a raw solved affine — the Point Align case."""
    return {"id": mid, "floor_id": "main", "image": {"width": 1600, "height": 1200},
            "stack": {"_m": [a, b, c, d], "_m_ar": 0.75, "ref_ar": 0.75,
                      "x_offset": 0.13, "y_offset": -0.07, "is_master": True}}


def _drawn(m: dict, fx: float, fy: float, anchor: dict = _ANCHOR) -> tuple[float, float]:
    """Where `stack_world_xform` — the shipping renderer — ACTUALLY puts this
    fraction of this map, in metres."""
    k = fabric_truth._gauge_scale(anchor)
    wx, wy = fabric_truth.legacy_stack_world_xform(m["stack"], fabric_truth.image_ar(m))(fx, fy)
    return (wx * k, wy * k)


def _worst_error_m(m: dict, t: dict) -> float:
    s = _store({"m": t})
    return max(math.hypot(*(g - e for g, e in zip(s.map_frac_to_metres(fx, fy, "m"),
                                                  _drawn(m, fx, fy))))
               for fx, fy in _FRACS)


# ── σ = 0 is not a new code path, it is the old one ──────────────────────────

def _todays_frac_to_metres(t: dict, x_frac: float, y_frac: float):
    """`map_frac_to_metres` verbatim as it stood before σ existed.

    Kept in the ORIGINAL statement order, not folded into one expression:
    `ox + (dx·c - dy·s)` and `(ox + dx·c) - dy·s` differ in the last place,
    and the first transcription of this helper did exactly that and reported
    the production code as changed when it was the helper that had.
    """
    ox, oy = float(t.get("origin_x_m", 0)), float(t.get("origin_y_m", 0))
    sx, sy = float(t.get("scale_x_m", 1)), float(t.get("scale_y_m", 1))
    rot = float(t.get("rotation_rad", 0))
    dx = x_frac * sx
    dy = y_frac * sy
    if abs(rot) > 1e-9:
        cos_r = math.cos(rot)
        sin_r = math.sin(rot)
        rx = dx * cos_r - dy * sin_r
        ry = dx * sin_r + dy * cos_r
    else:
        rx, ry = dx, dy
    return (ox + rx, oy + ry)


def _todays_metres_to_frac(t: dict, x_m: float, y_m: float):
    """`metres_to_map_frac` verbatim as it stood before σ existed."""
    ox, oy = float(t.get("origin_x_m", 0)), float(t.get("origin_y_m", 0))
    sx, sy = float(t.get("scale_x_m", 1)), float(t.get("scale_y_m", 1))
    rot = float(t.get("rotation_rad", 0))
    rx, ry = x_m - ox, y_m - oy
    if abs(rot) > 1e-9:
        cos_r, sin_r = math.cos(-rot), math.sin(-rot)
        dx, dy = rx * cos_r - ry * sin_r, rx * sin_r + ry * cos_r
    else:
        dx, dy = rx, ry
    return (dx / sx, dy / sy)


_PLACEMENTS = [
    {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 80.0, "scale_y_m": 60.0, "rotation_rad": 0.0},
    {"origin_x_m": 13.5, "origin_y_m": -7.25, "scale_x_m": 40.0, "scale_y_m": 24.0,
     "rotation_rad": math.radians(7)},
    {"origin_x_m": -3.0, "origin_y_m": 41.0, "scale_x_m": 12.0, "scale_y_m": 55.0,
     "rotation_rad": math.radians(30)},
    {"origin_x_m": 2.0, "origin_y_m": 2.0, "scale_x_m": 18.3472, "scale_y_m": 9.7813,
     "rotation_rad": math.radians(90)},
    {"origin_x_m": -11.0, "origin_y_m": 6.5, "scale_x_m": 33.0, "scale_y_m": 21.0,
     "rotation_rad": math.radians(180)},
    {"origin_x_m": 7.0, "origin_y_m": -2.0, "scale_x_m": 9.0, "scale_y_m": 9.0,
     "rotation_rad": math.radians(-135)},
]


# ── the six fields reproduce what the renderer draws ─────────────────────────

# `_m` columns are world-space, and stack_world_xform stretches every y term
# by `_m_ar` — so a matrix that looks like a 5° shear on paper is not one on
# the floor. These are built backwards from the metre columns they have to
# produce under `_ANCHOR` (isotropic) and `_m_ar` 0.75:
#     col_x_m ∝ (1, 0)                 -> ρ = 0
#     col_y_m ∝ (-sin σ, cos σ)        -> the y axis leaning σ off square
_S5, _C5 = math.sin(math.radians(5.0)), math.cos(math.radians(5.0))
_AFFINES = {
    "5 deg lean": (1.0, -_S5, 0.0, _C5 / 0.75),
    "minus 5 deg lean": (1.0, _S5, 0.0, _C5 / 0.75),
    "mirror": (1.0, 0.0, 0.0, -1.0),
    "mirror at 25 deg": (math.cos(math.radians(25)), math.sin(math.radians(25)),
                         math.sin(math.radians(25)), -math.cos(math.radians(25))),
    "general affine": (1.21, -0.44, 0.37, 0.93),
    "squashed and skewed": (0.62, 0.51, -0.18, 1.34),
}


# ── the JS twins ─────────────────────────────────────────────────────────────

@pytest.mark.skipif(_NODE is None, reason="node is not installed")
def test_the_js_twins_agree_with_python_to_the_micron(tmp_path) -> None:
    """`stack_transform.js` and `traceback.js` convert the same placements the
    backend does. They are separate copies of the same arithmetic — the panel
    draws through them without asking the backend — so a σ the frontend
    ignores is a map drawn in one place and a pin drawn in another.
    """
    for name in ("stack_transform", "wall_geom"):
        src = (_VIEWS / f"{name}.js").read_text(encoding="utf-8")
        src = src.replace("./wall_geom.js${new URL(import.meta.url).search}", "./wall_geom.mjs")
        (tmp_path / f"{name}.mjs").write_text(src, encoding="utf-8")

    # traceback.js is a view module, not importable on its own; lift its
    # _toMetres by text so the check is of the SHIPPING line, not a copy.
    tb = (_VIEWS / "traceback.js").read_text(encoding="utf-8")
    i = tb.index("const _toMetres = (x, y, mid) => {")
    body = tb[i:tb.index("};", i) + 2].replace(
        "const t = transforms[mid]; if (!t) return null;", "const t = TF;")

    cases = []
    for name, mat in sorted(_AFFINES.items()):
        m = _affine_map(*mat)
        t = fabric_truth.legacy_stack_metre_transform(m, _ANCHOR)
        s = _store({"m": t})
        for fx, fy in _FRACS:
            cases.append({"t": t, "f": [fx, fy],
                          "m": list(s.map_frac_to_metres(fx, fy, "m"))})

    (tmp_path / "run.mjs").write_text(
        "import * as S from './stack_transform.mjs';\n"
        f"const CASES = {json.dumps(cases)};\n"
        "let worstF = 0, worstI = 0, worstT = 0;\n"
        "for (const c of CASES) {\n"
        "  const got = S.mapFracToMetres(c.t, c.f[0], c.f[1]);\n"
        "  worstF = Math.max(worstF, Math.hypot(got[0]-c.m[0], got[1]-c.m[1]));\n"
        "  const back = S.metresToMapFrac(c.t, c.m[0], c.m[1]);\n"
        "  worstI = Math.max(worstI, Math.hypot(back[0]-c.f[0], back[1]-c.f[1]));\n"
        "  const TF = c.t;\n"
        f"  {body}\n"
        "  const tb = _toMetres(c.f[0], c.f[1], null);\n"
        "  worstT = Math.max(worstT, Math.hypot(tb[0]-c.m[0], tb[1]-c.m[1]));\n"
        "}\n"
        "console.log(JSON.stringify({worstF, worstI, worstT, n: CASES.length}));\n",
        encoding="utf-8")
    res = subprocess.run([_NODE, str(tmp_path / "run.mjs")], capture_output=True,
                         text=True, encoding="utf-8", timeout=60)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["n"] == len(cases)
    assert out["worstF"] < 1e-9, f"stack_transform.js mapFracToMetres: {out}"
    assert out["worstI"] < 1e-9, f"stack_transform.js metresToMapFrac: {out}"
    assert out["worstT"] < 1e-9, f"traceback.js _toMetres: {out}"


@pytest.mark.skipif(_NODE is None, reason="node is not installed")
def test_the_js_twin_refuses_the_placements_python_refuses(tmp_path) -> None:
    """Agreeing about the arithmetic is not agreeing about the SINGULARITY.

    The matrix has determinant Sx·Sy·cos σ, so σ = ±90° puts both axes on one
    line and the placement covers no area — as singular as a zero scale, and
    refused with it. The test above only compares placements that HAVE an
    inverse, so `metresToMapFrac` losing its `cos σ` guard is invisible to it:
    the panel then divides by ~6e-17 and lays pins out at coordinates of order
    1e16 while the backend correctly answers "no such fraction".
    """
    for name in ("stack_transform", "wall_geom"):
        src = (_VIEWS / f"{name}.js").read_text(encoding="utf-8")
        src = src.replace("./wall_geom.js${new URL(import.meta.url).search}", "./wall_geom.mjs")
        (tmp_path / f"{name}.mjs").write_text(src, encoding="utf-8")

    base = {"origin_x_m": 2.0, "origin_y_m": -3.0, "scale_x_m": 10.0,
            "scale_y_m": 10.0, "rotation_rad": 0.3}
    cases = {
        "quarter turn lean": {**base, "shear_rad": math.pi / 2},
        "quarter turn lean, other way": {**base, "shear_rad": -math.pi / 2},
        "three quarter turn lean": {**base, "shear_rad": 3 * math.pi / 2},
        "zero x scale": {**base, "scale_x_m": 0.0, "shear_rad": 0.2},
        "zero y scale": {**base, "scale_y_m": 0.0, "shear_rad": 0.2},
        # …and one that is NOT singular, so "return null always" fails too.
        "a lean just short of it": {**base, "shear_rad": math.radians(89.0)},
    }
    want = {name: _store({"m": t}).metres_to_map_frac(4.0, 4.0, "m") is None
            for name, t in cases.items()}
    assert sum(want.values()) == len(cases) - 1, "the fixture list is not what it claims"

    (tmp_path / "run.mjs").write_text(
        "import * as S from './stack_transform.mjs';\n"
        f"const CASES = {json.dumps(cases)};\n"
        "const out = {};\n"
        "for (const [k, t] of Object.entries(CASES)) {\n"
        "  const r = S.metresToMapFrac(t, 4.0, 4.0);\n"
        "  out[k] = r === null ? null : r;\n"
        "}\n"
        "console.log(JSON.stringify(out));\n",
        encoding="utf-8")
    res = subprocess.run([_NODE, str(tmp_path / "run.mjs")], capture_output=True,
                         text=True, encoding="utf-8", timeout=60)
    assert res.returncode == 0, res.stderr
    got = json.loads(res.stdout.strip().splitlines()[-1])

    for name in cases:
        assert (got[name] is None) == want[name], (
            f"{name}: python says {'no fraction' if want[name] else 'a fraction'}, "
            f"stack_transform.js says {got[name]}"
        )


# ── a crop keeps the picture it kept ─────────────────────────────────────────

def _sheared_map_and_record(sigma_deg: float = 5.0):
    """A 20 m x 15 m map leaning σ, and the map dict a crop is handed."""
    t = {"origin_x_m": 3.0, "origin_y_m": -1.0, "scale_x_m": 20.0, "scale_y_m": 15.0,
         "rotation_rad": 0.25, "shear_rad": math.radians(sigma_deg), "floor_id": "main",
         "origin_anchored": True,
         "reference_measurements": [{"p1": [0.1, 0.5], "p2": [0.6, 0.5],
                                     "distance_m": 10.0, "px_per_meter": 80.0}]}
    m = {"id": "m", "floor_id": "main", "name": "Ground",
         "image": {"width": 1600, "height": 1200},
         "stack": {"is_master": True, "scale": 1.0, "scale_x_adj": 1.0, "ref_ar": 0.75,
                   "rotation": 0.0, "x_offset": 0.0, "y_offset": 0.0},
         "calibration": {"mode": "manual", "px_per_meter": 80.0, "reference_points": []},
         "receivers": [], "beacons": []}
    return m, t


# ── the rebuild refuses a lean it cannot write down ──────────────────────────

# ── a payload that does not mention σ has not restated it ────────────────────

_SHEARED_RECORD = {"origin_x_m": 4.0, "origin_y_m": 5.0, "scale_x_m": 10.0,
                   "scale_y_m": 10.0, "rotation_rad": 0.3, "shear_rad": -0.1161,
                   "floor_id": "main", "origin_anchored": True}


_FIVE_FIELD_SAVE = {"origin_x_m": 4.0, "origin_y_m": 5.0, "scale_x_m": 10.5,
                    "scale_y_m": 10.5, "rotation_rad": 0.3, "floor_id": "main"}


@pytest.mark.asyncio
async def test_the_five_field_save_survives_the_endpoint_it_is_posted_to() -> None:
    """Save Scale posts to `padspan_ha/fabric_map_transform_set`, and not one
    test in this suite named that endpoint.

    Everything above measures `async_set_map_transform` directly, so the whole
    rule was defeatable by a single `transform.setdefault("shear_rad", 0)` in
    the handler between the button and the store — a line that reads like
    defaulting a missing key and squares up every sheared map on the box, with
    nothing looking at it.
    """
    from custom_components.padspan_ha.const import DATA_MODEL, DOMAIN
    from custom_components.padspan_ha.ws_fabric import ws_fabric_map_transform_set

    mdl = _store({"m": dict(_SHEARED_RECORD)})
    hass = MagicMock()
    hass.data = {DOMAIN: {DATA_MODEL: mdl}}
    conn = MagicMock()
    await ws_fabric_map_transform_set(
        hass, conn, {"id": 1, "map_id": "m", "transform": dict(_FIVE_FIELD_SAVE)})

    conn.send_error.assert_not_called()
    assert mdl.data["map_transforms"]["m"]["shear_rad"] == pytest.approx(-0.1161), (
        "the endpoint straightened the map on the way through"
    )


# ── the panel that shows two placements disagreeing ──────────────────────────

# The record leans one way and the stack leans the other. It used to lean
# -0.0873 against a stack saying radians(-5) = -0.0872665 — the SAME NUMBER to
# four decimal places, and both assertions below passed only on `approx`'s
# default 1e-6 relative tolerance. A panel whose whole job is to show two
# placements disagreeing was being proved able to show two that agree.
_PANEL_SYSTEM_SIGMA = 0.31
