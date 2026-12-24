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
from padspan_engine import migrations


def test_the_private_gate_is_gone_rather_than_widened() -> None:
    """A fifth copy of "do these agree" is the thing being removed."""
    for gone in ("_agrees", "_ORIGIN_TOL_M", "_SCALE_TOL_FRAC"):
        assert not hasattr(migrations, gone), f"{gone} is still there"
