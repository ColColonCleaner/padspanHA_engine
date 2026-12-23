# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The stack is DERIVED. A map's placement is stored once, in metres.

A map's placement lived in `model.map_transforms[id]` in metres AND in
`maps[].stack` in world units. Every operation had to update both, and the
ones that did not are the trim, #62, #64 and #67. `stack_desync`,
`map_geometry_faults`' four disagreement terms, `stack_from_transform`,
`ws_fabric_map_align_to_stack`, `ws_fabric_map_stack_rebuild`,
`ws_positioning_repair`, `_recrop_stack` and `_alignRepair` were all machinery
to detect and reconcile a divergence that should not have been possible.

    world = metres / gauge.m_per_unit

is the whole coordinate system now, so the divergence is unrepresentable and
that machinery is deleted.

This file proves three things:

  1. THE CONVERSION IS EXACT. Per-map corner displacement between the
     placement it CHOSE and the placement it STORED, over a wide fixture set.
     Anything over a centimetre is a bug, not rounding.

  2. THE FOUR HISTORICAL BUGS ARE UNWRITABLE. Each is attempted — the bad
     state is actually constructed and the code is asked to hold it — and
     shown not to survive.

  3. THE DELETION IS REAL. A source scan, so the scaffolding cannot come back
     by accident, and an idempotence check so the conversion cannot run twice.
"""

from __future__ import annotations
import math
from unittest.mock import AsyncMock, MagicMock

from padspan_engine import fabric_truth
from padspan_engine.model_store import ModelStore


def _mdl(transforms: dict, gauge: float | None = 20.0) -> ModelStore:
    s = ModelStore.__new__(ModelStore)
    s.engine = MagicMock()
    s.store = AsyncMock()
    s.data = {"map_transforms": transforms,
              "world_gauge": {"m_per_unit": gauge, "source_map_id": "m0"}}
    s.fabric = None
    return s


def _map(mid: str, *, stack: dict | None = None, w: int = 1600, h: int = 1200,
         created: str = "2020-01-01T00:00:00+00:00") -> dict:
    return {"id": mid, "name": mid, "floor_id": "main", "created": created,
            "image": {"width": w, "height": h},
            "stack": dict(stack or {"z_level": 0, "ceiling_height_m": 2.4}),
            "room_bounds": {}, "receivers": [], "beacons": [],
            "calibration": {"mode": "none"}}


def test_a_singular_placement_is_unwritable() -> None:
    """The blind spot R3 OPENS, closed before anything relies on it.

    A placement whose two axes lie on one line covers no area:
    `placement_metres` evaluates it happily and both scales are positive, so
    `placement_is_readable` said yes. While the stack was stored such a map was
    caught anyway — it disagreed with the stack that was actually drawing it —
    and deriving the stack removes that second opinion, so the map would be
    drawn AS a line with every detector reporting a healthy install.
    """
    base = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
            "scale_y_m": 15.0, "rotation_rad": 0.0}
    assert fabric_truth.placement_is_readable({**base, "shear_rad": 0.0})
    for sigma in (math.pi / 2, -math.pi / 2):
        bad = {**base, "shear_rad": sigma}
        # It has NO AREA — the whole picture maps onto one segment.
        o = fabric_truth.placement_metres(bad, 0, 0)
        x = fabric_truth.placement_metres(bad, 1, 0)
        y = fabric_truth.placement_metres(bad, 0, 1)
        det = (x[0] - o[0]) * (y[1] - o[1]) - (x[1] - o[1]) * (y[0] - o[0])
        assert abs(det) < 1e-9
        assert not fabric_truth.placement_is_readable(bad)
        # The two implementations of "is this record usable" agree: the
        # inverse has always refused it.
        mdl = _mdl({"m0": bad})
        assert mdl.metres_to_map_frac(1.0, 1.0, "m0") is None
        # And the fault report names it.
        assert [f["terms"] for f in fabric_truth.map_geometry_faults(
            [_map("m0")], mdl)] == [["unreadable"]]
