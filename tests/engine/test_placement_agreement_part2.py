# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""When do two placements agree?

THREE SITES DECIDED IT AND ALL THREE COMPARED FIELDS — origin and the two
scales, four of the six a placement has.  ρ was in none of them and σ was in
none of them, so on a 20 x 15 m map with an IDENTICAL origin and IDENTICAL
scales every disagreement below scored zero on all four terms, the panel drew
a green tick, and all three repair routes closed on a map that is metres from
where it belongs.  The fix was to define agreement ONCE, as a distance in
metres over the map's own corners.

**All three sites are gone.**  They compared a map's metric record against its
world stack, and there is one placement now, so the comparison has no second
operand — `ws_fabric_map_align_to_stack`, `ws_fabric_map_stack_rebuild` and
`ws_positioning_repair` are deleted with the disagreement they repaired.

The PREDICATE survives, with two readers that are not about a second copy:
migration step 1 (which runs on legacy data, where the two copies still exist,
and is where the conversion's decision rule comes from) and the align editor's
tie-in conflicts, which compare an owner's saved constraint against the
placement they are about to commit.  What is tested here is therefore the
metric itself, at the site that still asks it.
"""

from __future__ import annotations
from unittest.mock import AsyncMock, MagicMock, patch

from padspan_engine import fabric_truth
from padspan_engine.model_store import ModelStore


# A 20 m x 15 m map at the origin, square and unturned.
_SQUARE = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
           "scale_y_m": 15.0, "rotation_rad": 0.0, "shear_rad": 0.0}


def _with(**kw) -> dict:
    return {**_SQUARE, **kw}


def test_the_record_is_evaluated_in_exactly_one_place() -> None:
    """`ModelStore.map_frac_to_metres` is the map_id lookup plus this.

    Two evaluations of the placement model would be two chances to wrap σ
    differently, and σ is the field a disagreement is invisible in — the same
    reason `placement_from_columns`, its inverse, is a single function.
    """
    s = ModelStore.__new__(ModelStore)
    s.engine = MagicMock(); s.store = AsyncMock()
    s.data = {"map_transforms": {"m": _with(rotation_rad=0.7, shear_rad=-0.21)}}
    for fx, fy in ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0), (0.137, 0.911)):
        assert s.map_frac_to_metres(fx, fy, "m") == fabric_truth.placement_metres(
            s.data["map_transforms"]["m"], fx, fy)


def test_a_map_that_really_does_agree_is_left_alone() -> None:
    """The other half: the predicate must not repair what is already right,
    or the conversion rewrites every map on every install for nothing."""
    stack = {"is_master": True, "x_offset": 0.0, "y_offset": 0.0, "scale": 1.0,
             "scale_x_adj": 1.0, "rotation": 0.0, "ref_ar": 0.75}
    m = {"id": "m1", "name": "Main", "floor_id": "main",
         "image": {"width": 800, "height": 600}, "stack": stack}
    mdl = ModelStore.__new__(ModelStore)
    mdl.engine = MagicMock(); mdl.store = AsyncMock()
    mdl.data = {"map_transforms": {"m1": dict(_SQUARE)},
                "world_gauge": {"m_per_unit": 20.0, "source_map_id": "m1"}}
    st = fabric_truth.legacy_stack_metre_transform(m, fabric_truth.metre_gauge(mdl))
    assert fabric_truth.placements_agree(_SQUARE, st)
