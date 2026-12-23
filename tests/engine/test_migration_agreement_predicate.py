# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The migration's agreement gate was blind to ρ and σ, and it is one-way.

R1 defined agreement ONCE — `placement_disagreements` / `placements_agree` —
because three sites had decided it independently and all three compared
FIELDS: origin and the two scales, four of the six a placement has. A fourth
site was left behind: `migrations._agrees`, a private four-field compare with
its own `_ORIGIN_TOL_M` and `_SCALE_TOL_FRAC`.

Measured on a 20 x 15 m map with an IDENTICAL origin and IDENTICAL scales:

    half turn (ρ = π)        _agrees=True    50.00 m apart
    mirror    (σ = π)        _agrees=True    30.00 m apart
    quarter turn (ρ = π/2)   _agrees=True    35.36 m apart
    5° lean   (σ)            _agrees=True     1.31 m apart

That is not a cosmetic miss, because of WHERE it sat. Step 1 of the migration
is the one-shot repair for a placement that disagrees with the hand-tuned
stack, this gate is what decides a map does not need it, and the step is
MARKER-GUARDED: a map waved through as `maps_already_correct` has
PHOTO_DIVORCE written for it and never gets another turn. The repair closed
permanently on exactly the placements that were most wrong.

Fixed BEFORE R2's own tests were written, so that what they measure is real.
"""

from __future__ import annotations

import math

import pytest

from padspan_engine import fabric_truth

_SQUARE = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
           "scale_y_m": 15.0, "rotation_rad": 0.0, "shear_rad": 0.0}

# Each of these differs from _SQUARE in ρ or σ ALONE, so every field the old
# gate compared is bit-identical, and the metres are what the map is out by.
_INVISIBLE = {
    "half turn": ({"rotation_rad": math.pi}, 50.00),
    "quarter turn": ({"rotation_rad": math.pi / 2}, 35.36),
    "mirror": ({"shear_rad": math.pi}, 30.00),
    "five degree lean": ({"shear_rad": math.radians(5)}, 1.31),
}


def _four_field_agrees(t: dict, stack_t: dict) -> bool:
    """`migrations._agrees`, verbatim as it stood before this round."""
    _origin_tol_m = 0.2
    _scale_tol_frac = 0.02
    try:
        return (
            abs(float(t.get("origin_x_m", 0)) - stack_t["origin_x_m"]) <= _origin_tol_m
            and abs(float(t.get("origin_y_m", 0)) - stack_t["origin_y_m"]) <= _origin_tol_m
            and abs(float(t.get("scale_x_m", 0)) - stack_t["scale_x_m"])
            <= max(_origin_tol_m, _scale_tol_frac * stack_t["scale_x_m"])
            and abs(float(t.get("scale_y_m", 0)) - stack_t["scale_y_m"])
            <= max(_origin_tol_m, _scale_tol_frac * stack_t["scale_y_m"])
        )
    except (TypeError, ValueError, KeyError):
        return False


@pytest.mark.parametrize("name", sorted(_INVISIBLE))
def test_the_old_gate_could_not_see_it_and_the_new_one_can(name) -> None:
    diff, metres = _INVISIBLE[name]
    t = {**_SQUARE, **diff}

    assert _four_field_agrees(t, _SQUARE), (
        f"the {name} fixture no longer exercises the blindness")
    assert fabric_truth.placement_disagreement_m(t, _SQUARE) == pytest.approx(
        metres, abs=0.01)
    assert not fabric_truth.placements_agree(t, _SQUARE)
