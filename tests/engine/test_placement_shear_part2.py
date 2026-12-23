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
import math
import struct
from unittest.mock import AsyncMock, MagicMock

import pytest

from padspan_engine import fabric_truth
from padspan_engine.model_store import ModelStore

_ANCHOR = {"m_per_unit": 20.0}
_FRACS = [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0), (0.5, 0.5), (0.137, 0.911)]


def _store(transforms: dict) -> ModelStore:
    s = ModelStore.__new__(ModelStore)
    s.engine = MagicMock()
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


@pytest.mark.parametrize("t", _PLACEMENTS)
@pytest.mark.parametrize("explicit_zero", [False, True],
                         ids=["shear_rad absent", "shear_rad = 0.0"])
def test_sigma_zero_is_todays_arithmetic_bit_for_bit(t, explicit_zero) -> None:
    """Not "close to" — the SAME IEEE-754 doubles.

    Every placement on disk today reads σ = 0, so this is the whole installed
    base. `rot + 0.0` is `rot` exactly, so the sheared form collapses to the
    same multiplications in the same order rather than to an equal-looking
    rearrangement of them. Compared on the raw bit patterns; a rounding
    difference in the last place would be a real change to every stored
    position and would not show up in an approx() comparison.
    """
    rec = {**t, "shear_rad": 0.0} if explicit_zero else dict(t)
    s = _store({"m": rec})
    for fx, fy in _FRACS:
        got = s.map_frac_to_metres(fx, fy, "m")
        want = _todays_frac_to_metres(rec, fx, fy)
        assert struct.pack(">2d", *got) == struct.pack(">2d", *want), (fx, fy)
        back = s.metres_to_map_frac(*want, "m")
        want_back = _todays_metres_to_frac(rec, *want)
        assert struct.pack(">2d", *back) == struct.pack(">2d", *want_back), (fx, fy)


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


@pytest.mark.parametrize("name", sorted(_AFFINES))
def test_the_six_field_record_reproduces_what_the_renderer_draws(name) -> None:
    """The record and the picture agree, for every affine the solver can write.

    Measured through the REAL `stack_world_xform`, which is the function that
    puts the photo on the screen — not a re-derivation of it. The residual is
    the store's own 4-decimal-place rounding of the record (0.1 mm per field),
    nothing else.
    """
    m = _affine_map(*_AFFINES[name])
    t = fabric_truth.legacy_stack_metre_transform(m, _ANCHOR)
    assert t is not None
    assert _worst_error_m(m, t) < 1e-3


@pytest.mark.parametrize("name", sorted(_AFFINES))
def test_deleting_shear_from_the_record_moves_the_map_metres(name) -> None:
    """The control. Without this the test above could pass on a fixture that
    was never sheared in the first place.

    Deleting σ from the record is exactly what shipped before Release 1 — the
    QR decomposition was computed in full and five of its six fields stored.
    On a 20 m map that is between 1.7 m and 55 m of silent displacement.
    """
    m = _affine_map(*_AFFINES[name])
    t = fabric_truth.legacy_stack_metre_transform(m, _ANCHOR)
    five = {k: v for k, v in t.items() if k != "shear_rad"}
    assert _worst_error_m(m, five) > 1.0


@pytest.mark.parametrize("name", sorted(_AFFINES))
def test_frac_and_metres_round_trip_through_a_sheared_placement(name) -> None:
    """`metres_to_map_frac` is the inverse of `map_frac_to_metres`, σ included.

    The inverse is not "rotate back and divide": the matrix has determinant
    Sx·Sy·cos σ and a non-orthogonal y column, so a transpose is not an
    inverse once σ ≠ 0. Pins are placed through one direction and drawn
    through the other, so a mismatch walks a scanner across the floor a little
    further every time somebody saves.
    """
    m = _affine_map(*_AFFINES[name])
    s = _store({"m": fabric_truth.legacy_stack_metre_transform(m, _ANCHOR)})
    for fx, fy in _FRACS:
        xm, ym = s.map_frac_to_metres(fx, fy, "m")
        bx, by = s.metres_to_map_frac(xm, ym, "m")
        assert (bx, by) == pytest.approx((fx, fy), abs=1e-9)


def test_a_quarter_turn_lean_is_singular_not_a_placement() -> None:
    """σ = ±90° puts both axes on one line: the placement covers no area and
    the matrix has determinant zero. Refused with a zero scale, because it is
    the same failure — not clamped to something nearby, which would invent a
    map that is not there."""
    t = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0, "scale_y_m": 10.0,
         "rotation_rad": 0.0, "shear_rad": math.pi / 2}
    assert _store({"m": t}).metres_to_map_frac(1.0, 1.0, "m") is None


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["not a number", float("nan"), float("inf"), None])
async def test_the_store_refuses_to_hold_a_shear_that_is_not_a_number(bad) -> None:
    """σ is sanitised with the pose, not beside it: a NaN in it poisons every
    later conversion exactly the way a NaN rotation does."""
    s = _store({})
    await s.async_set_map_transform("m", {
        "origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0, "scale_y_m": 10.0,
        "rotation_rad": 0.0, "shear_rad": bad,
    })
    assert s.data["map_transforms"]["m"]["shear_rad"] == 0.0


@pytest.mark.asyncio
async def test_shear_is_shape_so_a_re_measure_may_restate_it() -> None:
    """The write-once rule covers the world POSE — origin and rotation. σ says
    how the map's own two axes sit relative to each other, which is what a
    re-measure is entitled to change, so it follows the scales."""
    s = _store({})
    base = {"origin_x_m": 4.0, "origin_y_m": 5.0, "scale_x_m": 10.0,
            "scale_y_m": 10.0, "rotation_rad": 0.3, "shear_rad": 0.0}
    await s.async_set_map_transform("m", base)
    await s.async_set_map_transform("m", {**base, "origin_x_m": 99.0,
                                          "rotation_rad": 1.2, "shear_rad": -0.09})
    t = s.data["map_transforms"]["m"]
    assert t["origin_x_m"] == 4.0 and t["rotation_rad"] == 0.3, "the pose is write-once"
    assert t["shear_rad"] == pytest.approx(-0.09), "the shape is not"


# ── the model itself, with the store's rounding taken out of the way ─────────

@pytest.mark.parametrize("name", sorted(_AFFINES))
def test_the_unrounded_six_field_model_is_the_renderer_exactly(name) -> None:
    """Not "within a millimetre" — exact, to the limit of double precision.

    `test_the_six_field_record_reproduces_what_the_renderer_draws` above is
    measured through a STORED record, so its threshold is 1e-3 m and cannot be
    tightened: `legacy_stack_metre_transform` rounds to 0.1 mm and 1 µrad, and on a
    20 m map that rounding alone displaces the far corner by ~1e-4 m. That
    floor makes the placement tolerance blind to a σ error below ~5e-5 rad —
    1e-6, 1e-5 and 1e-4 relative all pass it, and only 1e-3 is caught.

    So the residual is measured once with the rounding removed. What is left
    is the model, and the model is not an approximation: six fields are a QR
    decomposition with a positive leading diagonal, which is complete over the
    invertible 2x2. Anything above 1e-12 m here is a wrong formula, not a
    wrong decimal place.
    """
    m = _affine_map(*_AFFINES[name])
    fit = fabric_truth._legacy_stack_metre_fit(m, _ANCHOR)
    assert fit is not None
    assert _worst_error_m(m, fit) < 1e-12, "the six-field model is not the renderer"


def test_the_rounding_is_the_whole_of_the_stored_records_residual() -> None:
    """The control for the test above: the 1e-3 m threshold elsewhere is the
    store's decimal places and nothing else, so tightening it would fail on
    arithmetic that is correct."""
    m = _affine_map(*_AFFINES["general affine"])
    rounded = _worst_error_m(m, fabric_truth.legacy_stack_metre_transform(m, _ANCHOR))
    unrounded = _worst_error_m(m, fabric_truth._legacy_stack_metre_fit(m, _ANCHOR))
    assert unrounded < 1e-12 < 1e-5 < rounded < 1e-3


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


@pytest.mark.asyncio
@pytest.mark.parametrize("crop", [
    {"fx0": 0.0, "fy0": 0.0, "fx1": 0.5, "fy1": 1.0},
    {"fx0": 0.18, "fy0": 0.31, "fx1": 0.77, "fy1": 0.94},
], ids=["left half", "inset window"])
async def test_a_crop_leaves_the_retained_picture_exactly_where_it_was(crop) -> None:
    """THE invariant of a crop: trimming the margins off a photo does not move
    the house. Every point still in the picture is still in the same place.

    Both halves of the placement have to survive it and neither is free. σ is
    SHAPE — the crop rescales the two fraction axes without turning either, so
    the angle between them is untouched — and dropping it squares the map up
    by the whole lean: on this 20 m map the far corner of a left-half crop
    moves 1.31 m. The ORIGIN is where old frac (fx0, fy0) already is, which is
    the six-field model and not `origin + R(ρ)·(frac ⊙ scale)`; the five-field
    version loses the -Sy·sin σ term and slides the retained window sideways.

    Confirmed as cover by mutation: stopping `_put_map_transform` carrying
    the fields a new record does not state — which is what leaves a crop's
    five-field literal free to drop σ — fails both cases here and the σ half
    of the control below. Before this test it was invisible: the single-writer
    suite drives the same crop with a sheared fixture and only asks whether
    anything changed.
    """
    m, t = _sheared_map_and_record()
    s = _store({"m": t})
    fw = crop["fx1"] - crop["fx0"]
    fh = crop["fy1"] - crop["fy0"]
    before = {f: s.map_frac_to_metres(crop["fx0"] + f[0] * fw,
                                      crop["fy0"] + f[1] * fh, "m") for f in _FRACS}

    ok = await s.async_recompute_transform_for_map("m", m, None, crop=crop)
    assert ok, "the fixture no longer exercises the crop path"

    after = s.data["map_transforms"]["m"]
    assert "shear_rad" in after, (
        "the crop dropped σ: the map has been squared up by the whole lean, "
        "silently, which is the class of bug the record grew a sixth field to "
        "stop"
    )
    worst = max(math.hypot(*(g - e for g, e in zip(s.map_frac_to_metres(*f, "m"), before[f])))
                for f in _FRACS)
    # 0.1 mm: the crop rounds the record it writes to the store's decimal
    # places, which over a 20 m span is ~1e-4 m. The failure this guards is
    # 1.31 m — see the control below.
    assert worst < 1e-3, f"the crop moved the picture it kept by {worst:.4f} m"


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["shear_rad", "origin"])
async def test_the_crop_control_both_halves_are_load_bearing(field) -> None:
    """The test above has to be failing for the right reason.

    Each half of the crop's placement is knocked out in turn and the picture
    is measured again: σ dropped, and the origin rebuilt the five-field way it
    used to be. On this window σ is worth 0.82 m (1.31 m if the crop keeps the
    map's full height) and the naive origin 0.41 m, against the 1e-3 m the
    test above allows. Neither is passing because the fixture is square.
    """
    m, t = _sheared_map_and_record()
    crop = {"fx0": 0.18, "fy0": 0.31, "fx1": 0.77, "fy1": 0.94}
    s = _store({"m": t})
    before = s.map_frac_to_metres(crop["fx0"], crop["fy0"], "m")
    await s.async_recompute_transform_for_map("m", m, None, crop=crop)
    good = dict(s.data["map_transforms"]["m"])

    if field == "shear_rad":
        broken = {k: v for k, v in good.items() if k != "shear_rad"}
        moved = math.hypot(*(g - e for g, e in zip(
            _store({"m": broken}).map_frac_to_metres(1.0, 1.0, "m"),
            _store({"m": good}).map_frac_to_metres(1.0, 1.0, "m"))))
    else:
        # origin = old_origin + R(ρ)·(frac ⊙ scale) — the five-field offset.
        _dx, _dy = crop["fx0"] * 20.0, crop["fy0"] * 15.0
        _c, _sn = math.cos(0.25), math.sin(0.25)
        naive = (3.0 + _dx * _c - _dy * _sn, -1.0 + _dx * _sn + _dy * _c)
        moved = math.hypot(naive[0] - before[0], naive[1] - before[1])
    assert moved > 0.4, f"{field} is not load-bearing here — only {moved:.4f} m"


# ── a re-anchor moves the pose and only the pose ─────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("sigma_deg", [5.0, 20.0, 45.0])
async def test_an_identity_re_anchor_does_not_move_the_map(sigma_deg) -> None:
    """"Re-anchor origin" REDEFINES a map's world pose, and handed the pose
    the map already has it must do nothing at all.

    One click from the Maps tab, on the button whose whole promise is that
    metres are the truth and the picture follows them. A record rebuilt out of
    five of its six fields squares the map up on the spot: 1.31 m at a 5°
    lean, 5.21 m at 20°, 11.48 m at 45°, with the pose unchanged and nothing
    on screen to say why the house moved. See the control below.
    """
    m, t = _sheared_map_and_record(sigma_deg)
    s = _store({"m": t})
    before = {f: s.map_frac_to_metres(*f, "m") for f in _FRACS}

    res = await s.async_reanchor_map(
        "m", m, None, origin_x_m=t["origin_x_m"], origin_y_m=t["origin_y_m"],
        rotation_rad=t["rotation_rad"])
    assert res["ok"], res

    worst = max(math.hypot(*(g - e for g, e in zip(s.map_frac_to_metres(*f, "m"), before[f])))
                for f in _FRACS)
    assert worst < 1e-3, f"an identity re-anchor moved the map {worst:.4f} m"


@pytest.mark.asyncio
async def test_a_re_anchor_changes_the_pose_and_leaves_the_shape_alone() -> None:
    """The other half: a real re-anchor turns and shifts the map by exactly
    what it was given, and the angle between the map's own two axes — which is
    not part of a pose — comes through untouched."""
    m, t = _sheared_map_and_record()
    s = _store({"m": t})
    res = await s.async_reanchor_map("m", m, None, origin_x_m=-6.5,
                                     origin_y_m=11.0, rotation_rad=1.1)
    assert res["ok"], res

    want = _store({"m": {**t, "origin_x_m": -6.5, "origin_y_m": 11.0,
                         "rotation_rad": 1.1}})
    worst = max(math.hypot(*(g - e for g, e in zip(s.map_frac_to_metres(*f, "m"),
                                                   want.map_frac_to_metres(*f, "m"))))
                for f in _FRACS)
    assert worst < 1e-3, f"the re-anchored map is {worst:.4f} m from the pose it was given"
    assert s.data["map_transforms"]["m"]["shear_rad"] == t["shear_rad"]


@pytest.mark.parametrize("sigma_deg,expect", [(5.0, 1.3086), (20.0, 5.2094), (45.0, 11.4805)])
def test_the_control_a_five_field_re_anchor_was_worth_metres(sigma_deg, expect) -> None:
    """What the identity re-anchor above is guarding, measured.

    `new_t = {five fields}` instead of `dict(old_t)` — the record rebuilt
    field by field, which is how σ goes missing on any path that rebuilds one.
    """
    _, t = _sheared_map_and_record(sigma_deg)
    five = {k: v for k, v in t.items() if k != "shear_rad"}
    moved = max(math.hypot(*(g - e for g, e in zip(_store({"m": five}).map_frac_to_metres(*f, "m"),
                                                   _store({"m": t}).map_frac_to_metres(*f, "m"))))
                for f in _FRACS)
    assert moved == pytest.approx(expect, abs=1e-3), f"{moved:.4f} m"


# ── the rebuild refuses a lean it cannot write down ──────────────────────────

# ── a payload that does not mention σ has not restated it ────────────────────

_SHEARED_RECORD = {"origin_x_m": 4.0, "origin_y_m": 5.0, "scale_x_m": 10.0,
                   "scale_y_m": 10.0, "rotation_rad": 0.3, "shear_rad": -0.1161,
                   "floor_id": "main", "origin_anchored": True}


_FIVE_FIELD_SAVE = {"origin_x_m": 4.0, "origin_y_m": 5.0, "scale_x_m": 10.5,
                    "scale_y_m": 10.5, "rotation_rad": 0.3, "floor_id": "main"}


@pytest.mark.asyncio
@pytest.mark.parametrize("reanchor", [False, True], ids=["save", "re-anchor"])
async def test_a_five_field_save_does_not_straighten_a_sheared_map(reanchor) -> None:
    """INVARIANT: a placement field is changed only by a payload that STATES it.

    "σ is shape, so a re-measure may restate it" is not "σ is shape, so any
    save may erase it". The sanitise defaulted a missing key to 0, and Save
    Scale sends exactly five fields — origin, both scales, rotation, floor —
    so re-measuring the scale of a sheared map squared it up by the whole
    lean, with the deliberate scale change to hide the displacement behind.

    Through BOTH doors, because the rule is about the payload and not about
    which one it came in by. `reanchor=True` takes the branch that is allowed
    to overwrite the world pose, and σ is not part of a pose — a re-anchor
    that restates the pose the map already has has said nothing about the
    shape. Nothing pinned that: all four callers state σ today, so the whole
    exemption was invisible.
    """
    s = _store({"m": dict(_SHEARED_RECORD)})
    before = s.map_frac_to_metres(1.0, 1.0, "m")

    # Exactly what maps.js used to send: five fields and no mention of σ.
    await s.async_set_map_transform("m", dict(_FIVE_FIELD_SAVE), reanchor=reanchor)
    t = s.data["map_transforms"]["m"]
    assert t["shear_rad"] == pytest.approx(-0.1161), "the save erased a stored lean"

    # ...and the scale change it DID state is the only thing that moved.
    s2 = _store({"m": {**t, "scale_x_m": 10.0, "scale_y_m": 10.0}})
    assert s2.map_frac_to_metres(1.0, 1.0, "m") == pytest.approx(before, abs=1e-9)


def test_the_control_the_erased_lean_was_worth_metres() -> None:
    grown = {**_SHEARED_RECORD, "scale_x_m": 10.5, "scale_y_m": 10.5}
    with_sigma = _store({"m": grown}).map_frac_to_metres(1.0, 1.0, "m")
    without = _store({"m": {k: v for k, v in grown.items() if k != "shear_rad"}}
                     ).map_frac_to_metres(1.0, 1.0, "m")
    moved = math.hypot(*(a - b for a, b in zip(with_sigma, without)))
    assert moved > 1.0, f"only {moved:.4f} m"


@pytest.mark.asyncio
async def test_an_explicit_zero_is_still_a_restatement() -> None:
    """The other side of the rule. Saying "square" is allowed, so the preserve
    must not become a value nothing can ever clear."""
    s = _store({"m": dict(_SHEARED_RECORD)})
    await s.async_set_map_transform("m", {**_SHEARED_RECORD, "shear_rad": 0.0})
    assert s.data["map_transforms"]["m"]["shear_rad"] == 0.0
