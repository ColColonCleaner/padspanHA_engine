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

import pytest

from padspan_engine import fabric_truth

_ANCHOR = {"m_per_unit": 20.0}


def _affine_map(a: float, b: float, c: float, d: float, mid: str = "m") -> dict:
    """A 1600x1200 map placed by a raw solved affine — the Point Align case."""
    return {"id": mid, "floor_id": "main", "image": {"width": 1600, "height": 1200},
            "stack": {"_m": [a, b, c, d], "_m_ar": 0.75, "ref_ar": 0.75,
                      "x_offset": 0.13, "y_offset": -0.07, "is_master": True}}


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


def test_the_sign_survives() -> None:
    """`abs()` at the point of measurement made the record unable to say WHICH
    WAY a map was skewed: +5° and -5° both recorded +0.087266."""
    plus = fabric_truth.legacy_stack_metre_transform(_affine_map(*_AFFINES["5 deg lean"]), _ANCHOR)
    minus = fabric_truth.legacy_stack_metre_transform(_affine_map(*_AFFINES["minus 5 deg lean"]), _ANCHOR)
    assert plus["shear_rad"] == pytest.approx(-minus["shear_rad"], abs=1e-9)
    assert plus["shear_rad"] != pytest.approx(0.0, abs=1e-6)
    assert abs(plus["shear_rad"]) == pytest.approx(math.radians(5.0), abs=1e-6)


def test_a_mirror_is_sigma_pi_and_not_a_flag() -> None:
    """Reflection is a value of σ, so nothing needs a separate `mirrored` bit.

    A negative-determinant placement puts the y axis on the far side of the x
    one, which is a lean of half a turn. Five fields had no way to say that at
    all: |σ| had to be ≤ π/2 for the axes to be a right-handed pair.
    """
    t = fabric_truth.legacy_stack_metre_transform(_affine_map(*_AFFINES["mirror"]), _ANCHOR)
    assert abs(abs(t["shear_rad"]) - math.pi) < 1e-6


@pytest.mark.parametrize("rot_deg", [0.0, 15.0, 45.0, 90.0, 217.0])
def test_the_gauge_cannot_manufacture_shear_at_any_rotation(rot_deg) -> None:
    """A lean the world frame invented, made impossible rather than tolerated.

    This test used to assert the invention. A degraded anchor's two axis
    scales made the world→metre map non-conformal, so a plain decomposed
    stack — no Point Align anywhere near it — arrived with non-perpendicular
    axes in metres, and the lean it produced was the anchor's own iso_error.
    That is why the rebuild's shear bar was written as `ANCHOR_ISO_TOL`: they
    were one number seen from two ends.

    The gauge is one scalar now, so the world→metre map is a similarity and
    a right angle stays a right angle. σ = 0 EXACTLY, at every rotation.
    Every σ that reaches a record from here is a lean the renderer draws.

    RECORD_ISO_TOL is the surviving name, for the half of the old
    reason that survives: both are the point at which a map's own geometry
    stops being self-consistent.
    """
    anchor = {"m_per_unit": 20.0}
    m = {"id": "m", "floor_id": "main", "image": {"width": 1600, "height": 1200},
         "stack": {"scale": 1.0, "scale_x_adj": 1.0, "ref_ar": 0.75,
                   "rotation": rot_deg, "x_offset": 0.0, "y_offset": 0.0}}
    sigma = fabric_truth.legacy_stack_metre_transform(m, anchor)["shear_rad"]
    assert sigma == 0.0, f"the frame invented {sigma} rad of lean at {rot_deg}°"


# ── σ is a lean, not a winding ───────────────────────────────────────────────

@pytest.mark.parametrize("rho_deg", [0.0, 89.0, 143.0, 179.0, -143.0])
def test_sigma_is_wrapped_to_a_lean_and_not_a_winding(rho_deg) -> None:
    """`atan2` reports each axis's bearing in (-π, π], so once ρ + σ passes a
    quarter turn the y axis's bearing comes back a full turn BELOW the x
    axis's and the raw difference lands near -2π.

    Unwrapped, a square map turned 143° with a 0.3° lean records σ = -359.7°.
    It is the same placement — every conversion in this file is 2π-periodic in
    σ, so no pin moves — and it is refused by everything that asks whether σ
    is SMALL, `stack_from_transform` first. Rebuild Stack, the command that
    exists to end a stack desync, stops being offered for square maps from
    about a quarter turn on; 89° below still wraps to nothing, which is why
    this went unnoticed on every fixture in the suite.
    """
    rho, lean = math.radians(rho_deg), math.radians(0.3)
    q = rho + math.pi / 2 + lean          # the y column leans `lean` off square
    t = fabric_truth.placement_from_columns(
        (0.0, 0.0),
        (20 * math.cos(rho), 20 * math.sin(rho)),
        (15 * math.cos(q), 15 * math.sin(q)))
    assert t["shear_rad"] == pytest.approx(lean, abs=1e-9), (
        f"a {rho_deg}° placement recorded a {math.degrees(t['shear_rad']):.1f}° lean"
    )
