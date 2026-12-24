# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The provenance-gated reconcile: the one sanctioned map→fabric write.

The invariants these tests exist to hold, in order of how expensive their
loss would be:

1. **A hand-corrected room is structurally out of the reconcile's reach.**
   Provenance is stamped only when a write asserts "this geometry is exactly
   what that map's placement implies", and ANY other write clears it — so
   the reconcile, which only touches stamped rooms, cannot reach a room a
   person has shaped. The f3466fc incident was an automatic rewrite that
   could; this whole design exists so that class of loss cannot recur.

2. **The stamp is the server's, not the client's.** `fabric_correct_room`
   accepts a map id and reads that map's placement itself. A client cannot
   supply the transform half of the claim, so it cannot forge a stamp that
   would later hand its room to the reconcile against a different placement.

3. **`room_bounds` — the hand trace on the photo — is read, never written.**
   The old rederive corrupted exactly this; the reconcile's direction is
   inverted on purpose.

4. **Eligibility is decided at execution time, server-side.** The reconcile
   command takes a floor, not a room list — a client cannot widen the set.

5. **Nothing is silent.** Every fixed, skipped and failed room is reported
   by name.
"""

from __future__ import annotations

import copy
from unittest.mock import AsyncMock, MagicMock

import pytest

from padspan_engine import fabric_truth
from padspan_engine.fabric_store import FabricStore
from padspan_engine.model_store import ModelStore
from tests.engine.store_fakes import maps_store_with, seed_world_gauge

# One floor, one map, rotation-free numbers a reader can check by hand.
_OLD_T = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0,
          "scale_y_m": 8.0, "rotation_rad": 0.0, "shear_rad": 0.0,
          "reference_measurements": [{"distance_m": 10.0}]}
_NEW_T = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 18.35,
          "scale_y_m": 9.78, "rotation_rad": 0.0, "shear_rad": 0.0,
          "reference_measurements": [{"distance_m": 18.35}]}
_KITCHEN_FRACS = [[0.1, 0.1], [0.5, 0.1], [0.5, 0.5], [0.1, 0.5]]


def _map(mid: str = "main_floor", name: str = "Main Floor") -> dict:
    return {"id": mid, "floor_id": "main", "name": name,
            "image": {"width": 1600, "height": 853},
            "room_bounds": {"kitchen": {"type": "poly", "points": copy.deepcopy(_KITCHEN_FRACS)}}}


def _mdl(transforms: dict, maps: list) -> ModelStore:
    s = ModelStore.__new__(ModelStore)
    s.engine = MagicMock(); s.store = AsyncMock(); s.fabric = None
    s.data = {"map_transforms": transforms}
    seed_world_gauge(s, maps)
    return s


def _fab() -> FabricStore:
    fs = FabricStore.__new__(FabricStore)
    fs.engine = MagicMock()
    fs.store = AsyncMock()
    fs.data = {"floors": {}, "history": []}
    return fs


# ── eligibility ──────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_reconcilable_lists_only_the_provably_stale() -> None:
    maps = [_map()]
    maps[0]["room_bounds"]["study"] = {"type": "poly", "points": copy.deepcopy(_KITCHEN_FRACS)}
    mdl = _mdl({"main_floor": dict(_NEW_T)}, maps)
    fab = _fab()
    old_snap = fabric_truth.placement_snapshot(_OLD_T)
    new_snap = fabric_truth.placement_snapshot(_NEW_T)
    geo = {"type": "poly", "points_m": [[1, 0.8], [5, 0.8], [5, 4], [1, 4]]}
    # stamped under the OLD placement → stale → eligible
    await fab.async_correct_room("main", "kitchen", geo, source_map_id="main_floor", source_transform=old_snap)
    # stamped under the CURRENT placement → agrees → nothing to do
    await fab.async_correct_room("main", "study", geo, source_map_id="main_floor", source_transform=new_snap)
    # no stamp → hand-authored → out of reach, however wrong it looks
    await fab.async_correct_room("main", "den", geo)

    out = fabric_truth.reconcilable_rooms(fab.rooms_flat(), maps, mdl)
    assert [r["room"] for r in out] == ["kitchen"]
    assert out[0]["map_id"] == "main_floor" and out[0]["floor_id"] == "main"


@pytest.mark.asyncio
async def test_no_trace_or_no_map_or_broken_placement_means_not_eligible() -> None:
    """Each precondition is a refusal on its own: a deleted map, a missing
    room_bounds trace, and an unreadable current placement all take the room
    off the list — a reconcile that cannot recompute honestly must not
    offer to."""
    maps = [_map()]
    mdl = _mdl({"main_floor": dict(_NEW_T)}, maps)
    fab = _fab()
    old_snap = fabric_truth.placement_snapshot(_OLD_T)
    geo = {"type": "poly", "points_m": [[1, 0.8], [5, 0.8], [5, 4], [1, 4]]}
    await fab.async_correct_room("main", "kitchen", geo, source_map_id="main_floor", source_transform=old_snap)

    # trace gone
    no_trace = copy.deepcopy(maps); no_trace[0]["room_bounds"] = {}
    assert fabric_truth.reconcilable_rooms(fab.rooms_flat(), no_trace, mdl) == []
    # map gone
    assert fabric_truth.reconcilable_rooms(fab.rooms_flat(), [], mdl) == []
    # current placement unreadable
    broken = _mdl({"main_floor": {"scale_x_m": None, "scale_y_m": 8.0,
                                  "origin_x_m": 0.0, "origin_y_m": 0.0}}, maps)
    assert fabric_truth.reconcilable_rooms(fab.rooms_flat(), maps, broken) == []


# ── the image gate ───────────────────────────────────────────────────────────
# A placement snapshot alone cannot tell a re-measure (bounds valid, the
# original use case) from an image op (bounds possibly stale — reconciling
# would bake garbage with a fresh stamp on it). The picture's identity can.

def _map_with_image(mid: str = "main_floor", sha: str = "aaa111") -> dict:
    m = _map(mid)
    m["image"].update({"filename": f"{mid}.png", "sha256": sha})
    return m


@pytest.mark.asyncio
async def test_a_changed_picture_takes_the_room_off_the_reconcile() -> None:
    """Stamp says picture A, map now shows picture B, and the recompute does
    not converge on what is stored — the trace may not have followed the
    image op, so the reconcile refuses rather than baking a maybe."""
    maps = [_map_with_image(sha="bbb222")]
    mdl = _mdl({"main_floor": dict(_NEW_T)}, maps)
    fab = _fab()
    await fab.async_correct_room("main", "kitchen",
                                 {"type": "poly", "points_m": [[1, 0.8], [5, 0.8], [5, 4], [1, 4]]},
                                 source_map_id="main_floor",
                                 source_transform=fabric_truth.placement_snapshot(_OLD_T),
                                 source_image={"sha256": "aaa111", "w": 1600, "h": 853})
    assert fabric_truth.reconcilable_rooms(fab.rooms_flat(), maps, mdl) == []


@pytest.mark.asyncio
async def test_a_pre_image_gate_stamp_is_honoured_as_before() -> None:
    """0.38.9 stamps carry no source_image. They keep the behavior they
    shipped with — eligible on placement divergence alone."""
    maps = [_map_with_image(sha="bbb222")]
    mdl = _mdl({"main_floor": dict(_NEW_T)}, maps)
    fab = _fab()
    await fab.async_correct_room("main", "kitchen",
                                 {"type": "poly", "points_m": [[1, 0.8], [5, 0.8], [5, 4], [1, 4]]},
                                 source_map_id="main_floor",
                                 source_transform=fabric_truth.placement_snapshot(_OLD_T))
    assert [r["room"] for r in fabric_truth.reconcilable_rooms(fab.rooms_flat(), maps, mdl)] == ["kitchen"]


@pytest.mark.asyncio
async def test_a_matching_picture_keeps_the_room_eligible() -> None:
    """The forward-primary case: the stamp's picture IS the map's current
    picture, only the placement moved — a re-measure. The gate must wave
    this through; it exists to catch image ops, not to freeze reconciles."""
    maps = [_map_with_image(sha="aaa111")]
    mdl = _mdl({"main_floor": dict(_NEW_T)}, maps)
    fab = _fab()
    await fab.async_correct_room("main", "kitchen",
                                 {"type": "poly", "points_m": [[1, 0.8], [5, 0.8], [5, 4], [1, 4]]},
                                 source_map_id="main_floor",
                                 source_transform=fabric_truth.placement_snapshot(_OLD_T),
                                 source_image={"sha256": "aaa111", "w": 1600, "h": 853})
    assert [r["room"] for r in fabric_truth.reconcilable_rooms(fab.rooms_flat(), maps, mdl)] == ["kitchen"]
