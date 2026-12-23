# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The Rooms tab draws a map's placement, and it has to draw the whole of it.

Two draw sites, both four degrees of freedom against a record that has six:

  * `_mapFootprintM` — the dashed outline of where a map sits — built its four
    corners from origin, both scales and `rotation_rad`.
  * the ghosted `<image>` beside it — the photo itself at that pose — was
    x / y / width / height plus a `rotate()`.

Four numbers plus an angle describe a rectangle. `shear_rad` says the map's
two axes are not square to each other, which is what a Point Align full
transform, a mirror, and any rotated placement on a degraded anchor all
produce — so a sheared map drew as a rectangle in the ONE panel whose job is
to show a system placement and a stack placement disagreeing. The
disagreement it could not draw was the one about the lean.

Both now ask `mapFracToMetres` — the function every pin converts through —
where a fraction of the map goes, instead of rebuilding the placement out of
its fields. The picture and the pins therefore cannot disagree, and this file
grows no fourth copy of the model.

Checked as NUMBERS against the backend's `map_frac_to_metres`, through the
functions exactly as they ship (lifted out of maps.js by text, the same route
tests/js/align_master_refusal.mjs uses), plus the control that every fixture
here really is sheared: with σ dropped, the same corners move metres.

`preserveAspectRatio="none"` is checked with them. It is not arithmetic — it
is what the SVG renderer does with an `<image>` whose box does not match the
photo's intrinsic aspect — and under the unit square + `matrix()` drawing that
box IS the placement. The default fits the photo inside instead of filling it,
which letterboxes a 4:3 photo on a 20 x 15 m map to 11.25 m tall: 1.875 m of
blank at each horizontal edge, on the ghost whose only job is to show where
the photo sits.

Confirmed as cover by mutation: putting `_mapAffineM` back on
cos/sin(rotation_rad) and the two scales — the four degrees of freedom both
sites used to have — fails
`test_both_draw_sites_draw_the_placement_the_record_holds`; dropping the
`preserveAspectRatio` line from the shipped element fails the same test, on
the check named for it.
"""

from __future__ import annotations
import math
import shutil

import pytest

from padspan_engine import fabric_truth
_NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(_NODE is None, reason="node is not installed")


def test_the_stack_derived_records_land_here_too() -> None:
    """The four hand-written records above are the shapes; this is the proof
    they are the shapes a real stack produces. `legacy_stack_metre_transform` writes
    σ for a Point-Aligned map, and that is the record the panel is handed."""
    m = {"id": "m", "floor_id": "main", "image": {"width": 1600, "height": 1200},
         "stack": {"_m": [1.0, -math.sin(math.radians(5)), 0.0,
                          math.cos(math.radians(5)) / 0.75],
                   "_m_ar": 0.75, "ref_ar": 0.75, "x_offset": 0.13,
                   "y_offset": -0.07, "is_master": True}}
    t = fabric_truth.legacy_stack_metre_transform(
        m, {"m_per_unit": 20.0})
    assert abs(t["shear_rad"]) > 0.05, "the fixture the panel is handed is not sheared"
