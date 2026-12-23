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
from unittest.mock import AsyncMock, MagicMock

import pytest

from padspan_engine import fabric_truth
from padspan_engine.fabric_store import FabricStore

# One floor, one map, rotation-free numbers a reader can check by hand.
_OLD_T = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0,
          "scale_y_m": 8.0, "rotation_rad": 0.0, "shear_rad": 0.0,
          "reference_measurements": [{"distance_m": 10.0}]}


def _fab() -> FabricStore:
    fs = FabricStore.__new__(FabricStore)
    fs.engine = MagicMock()
    fs.store = AsyncMock()
    fs.data = {"floors": {}, "history": []}
    return fs


# ── the stamp ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_correct_room_stamps_only_when_both_fields_arrive() -> None:
    fab = _fab()
    snap = fabric_truth.placement_snapshot(_OLD_T)
    await fab.async_correct_room("main", "kitchen", {"type": "poly", "points_m": [[0, 0], [4, 0], [4, 3]]},
                                 source_map_id="main_floor", source_transform=snap)
    rec = fab.data["floors"]["main"]["rooms"]["kitchen"]
    assert rec["source_map_id"] == "main_floor"
    assert rec["source_transform"] == snap

    # map id alone is not a claim — half a stamp stores as no stamp.
    await fab.async_correct_room("main", "pantry", {"type": "poly", "points_m": [[0, 0], [2, 0], [2, 2]]},
                                 source_map_id="main_floor")
    rec = fab.data["floors"]["main"]["rooms"]["pantry"]
    assert rec["source_map_id"] is None and rec["source_transform"] is None


@pytest.mark.asyncio
async def test_a_hand_correction_clears_the_stamp() -> None:
    """The invariant the whole design rests on: after a person touches a
    room, no record remains that could hand it to the reconcile. The old
    carry-forward here would have preserved a claim the geometry no longer
    honours — that is what would let automation overwrite a person's work."""
    fab = _fab()
    snap = fabric_truth.placement_snapshot(_OLD_T)
    await fab.async_correct_room("main", "kitchen", {"type": "poly", "points_m": [[0, 0], [4, 0], [4, 3]]},
                                 source_map_id="main_floor", source_transform=snap)
    await fab.async_correct_room("main", "kitchen", {"type": "poly", "points_m": [[0, 0], [4.2, 0], [4.2, 3]]})
    rec = fab.data["floors"]["main"]["rooms"]["kitchen"]
    assert rec["source_map_id"] is None and rec["source_transform"] is None
    assert rec["source_image"] is None, "the picture claim clears with the rest"
    assert rec["revision"] == 2
