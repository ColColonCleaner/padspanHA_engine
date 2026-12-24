# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""`fabric_map_transform_set` takes a `transform` dict and stores it.

Two holes, both on the field that decides how big the house is.

**The scales were never sanitised.** The pose fields are — origin, rotation
and σ all come through `float(... or 0)` with a finite check — and the two
scales, which are the only fields whose VALUE can make a later conversion
raise, went straight to disk. `scale_x_m: null` is a `TypeError` in BOTH
`map_frac_to_metres` and `metres_to_map_frac`, i.e. every scanner, beacon,
barrier and calibration point on that map; `scale_x_m: 0` is worse, because it
does not raise — it is a singular matrix that answers the origin for every
point across the map and refuses every point back.

Reachable from the panel it ships with: Save Scale computes
`Math.round((imgW / ppm) * 10000) / 10000`, and `JSON.stringify(Infinity)` is
`null`, so a zero px/m posts a null scale rather than an error.

**The same write DROPPED `reference_measurements`.** The record is replaced by
the payload, so a caller that does not carry the provenance un-measures the
map — the identical "absent means delete" defect already fixed for σ, on the
field that decides whether a map can anchor the whole house to metres. Losing
it is not cosmetic: `measure_world_gauge` skips an unmeasured map, and with no
anchor anywhere the stack has no metre scale at all.

Both are now the writer's job, so no caller has to remember.
"""

from __future__ import annotations
from unittest.mock import AsyncMock, MagicMock

import pytest

from padspan_engine import fabric_truth
from padspan_engine.model_store import ModelStore
from tests.engine.store_fakes import seed_world_gauge


_MEASURED = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
             "scale_y_m": 15.0, "rotation_rad": 0.0, "floor_id": "main",
             "origin_anchored": True,
             "reference_measurements": [{"p1": [0.1, 0.5], "p2": [0.6, 0.5],
                                         "distance_m": 10.0, "px_per_meter": 80.0}]}

_MAP = {"id": "m1", "floor_id": "main", "name": "Ground",
        "image": {"width": 1600, "height": 1200},
        "stack": {"is_master": True, "scale": 1.0, "scale_x_adj": 1.0,
                  "ref_ar": 0.75, "rotation": 0, "x_offset": 0, "y_offset": 0}}


def _store(transform: dict | None = _MEASURED) -> ModelStore:
    s = ModelStore.__new__(ModelStore)
    s.engine = MagicMock()
    s.store = AsyncMock()
    s.store.async_save = AsyncMock()
    s.data = {"map_transforms": {"m1": dict(transform)} if transform else {}}
    seed_world_gauge(s, [_MAP])
    s.fabric = None
    return s


@pytest.mark.parametrize("bad,raises", [(None, True), (0.0, False)],
                         ids=["null", "zero"])
def test_the_control_what_the_reader_does_with_one(bad, raises) -> None:
    """Why it has to be caught at the writer: the reader cannot.

    `float(None)` raises, so a null scale takes out every conversion on that
    map — and a zero does not raise at all, which is worse: it answers the
    origin for every point across a 20 m map and refuses every one of them
    back, so positions collapse onto one spot instead of erroring.
    """
    mdl = _store({**_MEASURED, "scale_x_m": bad})
    if raises:
        with pytest.raises(TypeError):
            mdl.map_frac_to_metres(1.0, 0.5, "m1")
        with pytest.raises(TypeError):
            mdl.metres_to_map_frac(10.0, 7.5, "m1")
    else:
        assert mdl.map_frac_to_metres(1.0, 0.5, "m1") == (0.0, 7.5), (
            "a zero scale used to answer the origin for every x on the map"
        )
        assert mdl.metres_to_map_frac(10.0, 7.5, "m1") is None


@pytest.mark.asyncio
async def test_the_control_the_house_has_no_metre_scale_without_it() -> None:
    """What the drop costs, stated in the thing that stops working.

    No measured map anywhere means no metre anchor, and with no anchor the
    stack cannot be converted to metres at all — `rooms_from_stack` has no
    scale, Repair Positioning reports `anchor_missing`, and Rebuild Stack
    refuses with `no_metre_anchor`. One websocket call.
    """
    mdl = _store({k: v for k, v in _MEASURED.items()
                  if k != "reference_measurements"})
    assert fabric_truth.measure_world_gauge([_MAP], mdl) is None
