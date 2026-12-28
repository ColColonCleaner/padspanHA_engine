"""The room picked for a scan at its upload, read by its correction (scan_correct.py, "The room picked at upload";
feat/lidar-scan-first-run's "Which room is this?", 2026-12-20).

A one-room scan's record carries scan.room_pick (the room's key in the model's room_geometry_m, drawn on its floor) or
None. Held here: a picked room is the one the card opens on, found on the floor's plans in the house's own order (the
oldest first), and the fit uses it alone, its warnings never saying it may be another room; the turn rule still applies,
and where the upload found the turn unsure both ways are shown whatever the fit (or the other rooms) think; a picked
room this plan doesn't trace, or no plan does, is refused plainly (trace it, or line the scan up by hand); a pick of a room since
renamed or removed is said and the room found as before; no pick, no field, or a scan of several rooms: as before.
A made-up house only: no real house data.

The correction is the engine's (scan_correct.py in the engine package), and the cases of this file are in
tests/engine/test_scan_correct_pick.py. This file holds no test.
"""
from __future__ import annotations

import json

import pytest

from custom_components.padspan_ha import scan_correct as S
from custom_components.padspan_ha.const import DATA_FABRIC, DOMAIN
from tests.test_house3d_edit import _DOOR, disk  # noqa: F401  (the on-disk store fixture)
from tests.test_house3d_store import _run
from tests.test_plan_build import _call
from tests.test_scan_correct import _apply, _everything, _house, _preview
from tests.test_scan_correct_rooms import _RECT, _scan, _trace, _uneven


def _unnamed(ms, pick=..., placed=None, where="scan"):
    """The scan with nothing in its names to say which room it is, and the room picked at upload (left out: no field, as
    on a scan from before the pick); `placed`, the upload's placement kept on its record (`where`: on the scan's record,
    or on the map's)."""
    sm = ms.get_map("s1")
    sm["name"] = "Room scan"
    for r in sm["scan"]["rooms"]:
        r["name"] = None
    if pick is not ...:
        sm["scan"]["room_pick"] = pick
    if placed is not None:
        (sm["scan"] if where == "scan" else sm)["placed"] = placed


def _room(h, name: str, pts: list) -> None:
    """A room of the main floor in the house's own metres (room_geometry_m), as an import or a hand correction leaves it."""
    _run(h.data[DOMAIN][DATA_FABRIC].async_correct_room("main", name, {"type": "poly", "points_m": pts}, committed_by="external_import"))
