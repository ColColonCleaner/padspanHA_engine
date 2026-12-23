# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Point Align placed a map with the REFERENCE picture's shape (issue #62, rjbutler).

The invariant is about pixels being square: **a placed map's world footprint
has its OWN image's aspect.** Break it and the map covers a world rectangle of
the wrong shape, so one axis reads back a different metres-per-world-unit from
the other and every metre derived through the placement is wrong on that axis.

`_solvePtAlignRigid` (maps.js) broke it. Both pictures are drawn into one stage
sized to the REFERENCE map's ratio, and the solver was handed only that ratio —
`arHW = _refIH / _refIW` — which it then used for the TARGET's v terms as well.
Its reconstruction was `m11 = a, m12 = -b*ar, m21 = b/ar, m22 = a`, so
m11 === m22 by construction, and a footprint whose two diagonal entries are
equal has aspect `_m_ar` whatever the target's picture is.

rjbutler point-aligned a 1600x853 Main Floor against a 930x850 Upstairs. The
values below are his, quoted from the issue: his stack still carries
`_m_ar = 850/930`, the reference image's ratio, and `ref_map_id` naming that
same map. The error is exactly the ratio of the two pictures —
1 - 0.533125/0.9139785 = 0.4167 — which is the 42% his health card showed.

His stack's x_offset / y_offset were not quoted in the issue and are set to
zero here. `iso_error` and `scale_error_frac` are differences of transformed
points, so both are independent of them; only `origin_delta_m` is not, and it
is then whatever this placement implies against a stored origin of (0, 0).
"""

from __future__ import annotations

import pytest

from padspan_engine import fabric_truth


# Upstairs is 930x850, so this is the ratio the solver was handed — and the
# only ratio it used. Main Floor's own is 853/1600 = 0.533125.
_UPSTAIRS_AR = 850 / 930

# Quoted verbatim from issue #62. a == d, and b and c equal and opposite: the
# signature of the rigid solver's reconstruction, and of nothing else.
_STORED_M = [1.12767, -8.9e-5, 1.06e-4, 1.12767]


def _main_map(m_ar: float = _UPSTAIRS_AR) -> dict:
    """Main Floor exactly as Point Align left it.

    `scale` and `scale_x_adj` are what stackFieldsFromAffine writes beside the
    matrix — the decomposition of `_m` itself — so the two halves of the stack
    AGREE. Nothing is stale here; the matrix is simply the wrong shape, which
    is why stack_desync stayed silent about it.
    """
    return {
        "id": "main", "floor_id": "main",
        "image": {"width": 1600, "height": 853},
        "stack": {
            "scale": 1.1277, "scale_x_adj": 1.0, "rotation": 0.0,
            "x_offset": 0.0, "y_offset": 0.0,
            "ref_ar": _UPSTAIRS_AR, "ref_map_id": "upstairs",
            "_m": list(_STORED_M), "_m_ar": m_ar, "is_master": False,
        },
    }


def test_the_rigid_solve_gave_main_floor_the_reference_pictures_shape() -> None:
    """The invariant, stated where it broke: a footprint keeps its own aspect."""
    main = _main_map()
    world_w, world_h = fabric_truth.legacy_world_footprint(main)

    assert _STORED_M[0] == _STORED_M[3], (
        "a == d is the whole defect: the solver could not express two different "
        "diagonal entries, so the shape below was forced"
    )
    assert world_h / world_w == pytest.approx(_UPSTAIRS_AR, abs=1e-6), (
        "the placed footprint has Upstairs' aspect, not Main Floor's"
    )
    assert world_h / world_w != pytest.approx(fabric_truth.image_ar(main), abs=1e-3)
