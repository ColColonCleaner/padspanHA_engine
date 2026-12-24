# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A record that is not a placement.

Pre-R1 `ws_fabric_map_transform_set` stored the client's dict verbatim, so a
payload carrying `scale_x_m: null` reached disk. Every consequence of that was
silence:

    placement_disagreement_m    returns None — `float(None)` is a TypeError
    placements_agree            None read as "nothing to repair"
    map_geometry_faults         `if sx <= 0 or sy <= 0: continue`
    measure_world_gauge           skips it, so the install has no anchor
    map_geometry_faults         ...and returned [] for want of one

So the ONE record that is provably broken was the one record reported as fine,
and on an install whose only measured map was that one, the diagnostic written
to find broken records was silenced by the breakage it was written to find.

A5 fixed the writer. It did not repair the records already on disk, and a
marker-guarded migration step never gets another turn — so this is a step of
its own, with its own marker.

The invariant: **a stored placement either places the map or says nothing.**
A record with neither scale says nothing, which is what an unmeasured map
looks like and what the writer now leaves behind when a payload's scale is
unusable. A record that names part of a placement it cannot deliver is
corrupt, and corrupt is loud.
"""

from __future__ import annotations
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


from padspan_engine import fabric_truth
from padspan_engine.model_store import ModelStore
from tests.engine.store_fakes import maps_store_with, seed_world_gauge, migration_backup

_GOOD = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0,
         "scale_y_m": 15.0, "rotation_rad": 0.0, "shear_rad": 0.0}

# Every shape a record has actually been found in, or can reach through a
# websocket payload that is a dict of whatever the client sent.
_CORRUPT = [
    ("scale_x null", {**_GOOD, "scale_x_m": None}),
    ("scale_y null", {**_GOOD, "scale_y_m": None}),
    ("scale is words", {**_GOOD, "scale_x_m": "twenty"}),
    ("scale is empty text", {**_GOOD, "scale_x_m": ""}),
    ("scale zero", {**_GOOD, "scale_x_m": 0.0}),
    ("scale negative", {**_GOOD, "scale_x_m": -20.0}),
    ("origin null", {**_GOOD, "origin_x_m": None}),
    ("rotation a string", {**_GOOD, "rotation_rad": "north"}),
    ("scale not a number", {**_GOOD, "scale_y_m": float("nan")}),
    ("scale infinite", {**_GOOD, "scale_y_m": float("inf")}),
]
_IDS = [c[0] for c in _CORRUPT]


# ── the diagnostic ───────────────────────────────────────────────────────────

def _store(transforms: dict, maps: list | None = None) -> ModelStore:
    s = ModelStore.__new__(ModelStore)
    s.engine = MagicMock(); s.store = AsyncMock(); s.fabric = None
    s.data = {"map_transforms": transforms}
    # The house has a metre scale, as an install that has measured anything
    # does. Seeded from the maps under test, so the gauge is this scene's.
    seed_world_gauge(s, maps if maps is not None else
                     [_map("master", "Ground", is_master=True),
                      _map("sub", "Annex", is_master=False)])
    return s


def _map(mid: str, name: str, *, is_master: bool) -> dict:
    return {"id": mid, "floor_id": "main", "name": name,
            "image": {"width": 1600, "height": 1200},
            "stack": {"is_master": is_master, "scale": 1.0, "scale_x_adj": 1.0,
                      "ref_ar": 0.75, "rotation": 0, "x_offset": 0, "y_offset": 0}}


@pytest.mark.parametrize("_name,t", _CORRUPT, ids=_IDS)
def test_the_diagnostic_names_it_instead_of_dropping_it(_name, t) -> None:
    """`if sx <= 0 or sy <= 0: continue` was the whole of the old handling."""
    maps = [_map("master", "Ground", is_master=True), _map("sub", "Annex", is_master=False)]
    mdl = _store({"master": {**_GOOD, "reference_measurements": [{"m": 1}]},
                  "sub": dict(t)})
    faults = {f["map_id"]: f for f in fabric_truth.map_geometry_faults(maps, mdl)}
    assert "sub" in faults, "the record that cannot be read is the one not reported"
    assert faults["sub"]["terms"] == ["unreadable"]
    assert "master" not in faults, "the healthy map must not be swept up"


def test_it_is_named_even_when_the_install_has_no_metre_anchor() -> None:
    """The A5 case in full: the only measured map is the broken one.

    `measure_world_gauge` skips an unreadable record, so there is no world
    frame, so the fault list was empty — the breakage silenced the report of
    itself. Readability is a question about the record and needs no frame.
    """
    maps = [_map("only", "Ground", is_master=True)]
    mdl = _store({"only": {**_GOOD, "scale_x_m": None,
                           "reference_measurements": [{"m": 1}]}})
    assert fabric_truth.measure_world_gauge(maps, mdl) is None
    faults = fabric_truth.map_geometry_faults(maps, mdl)
    assert [f["map_id"] for f in faults] == ["only"]
    assert faults[0]["terms"] == ["unreadable"]


def test_a_map_with_no_scale_is_not_reported_as_broken() -> None:
    """The honest unmeasured state stays quiet, or every install shouts."""
    maps = [_map("master", "Ground", is_master=True), _map("sub", "Annex", is_master=False)]
    mdl = _store({"master": {**_GOOD, "reference_measurements": [{"m": 1}]},
                  "sub": {"origin_x_m": 0.0, "origin_y_m": 0.0, "floor_id": "main"}})
    # It is reported as UNPLACED, not as damage. Before R3 such a map still
    # drew, through its stack, so silence was the honest answer; it cannot be
    # drawn at all now, and "not placed" is a different sentence from "this
    # record is broken" because the repairs are different.
    assert [(f["map_id"], f["terms"]) for f in fabric_truth.map_geometry_faults(maps, mdl)]         == [("sub", ["unplaced"])]
