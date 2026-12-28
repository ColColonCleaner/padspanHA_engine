# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The legacy stack and the steps of the upgrade migration.

A legacy stack holds a map's placement in world units. The conversion reads it once and then deletes it. Two faults
in a step move a map with no error in the log:

  * The step derives a placement from a stack that is gone. The legacy reader answers the identity for such a map, so
    the step would put the map at the world origin, one world unit across.
  * The step writes a map through `MapsStore.async_update_map` before the conversion. That writer keeps only the
    fields that stay after the conversion, so the conversion would find no legacy stack to read.

Each test runs the migration through its entry with one step outstanding and with the other steps marked as done. The
maps store, the model store, the fabric store and the calibration store are the engine's own, over data in memory.
"""
from __future__ import annotations

import copy
import math
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from padspan_engine import migrations
from padspan_engine.calibration_store import CalibrationStore
from padspan_engine.fabric_store import FabricStore
from padspan_engine.model_store import ModelStore
from tests.engine.store_fakes import maps_store_with, migration_backup

_STEPS = {
    migrations.PHOTO_DIVORCE, migrations.LIGHTS_TO_METRES, migrations.CAL_POINT_FLOORS, migrations.BARRIER_IDS,
    migrations.AUTOCAL_HYGIENE, migrations.SHEAR_SIGN, migrations.UNREADABLE_PLACEMENTS, migrations.WORLD_GAUGE,
    migrations.UNMEASURED_PLACEMENTS, migrations.TIE_INS_TO_METRES, migrations.DERIVED_PLACEMENT,
    migrations.ORPHAN_PLACEMENTS,
}
_MEASURED = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0, "scale_y_m": 15.0, "rotation_rad": 0.0,
             "shear_rad": 0.0, "floor_id": "main", "reference_measurements": [{"m": 1}]}
# A placement that nobody measured, far from the world origin and turned.
_PLACED = {"origin_x_m": 7.5, "origin_y_m": -4.0, "scale_x_m": 12.0, "scale_y_m": 9.0, "rotation_rad": 0.4,
           "floor_id": "main"}
# The stack that the conversion leaves: no field of it places the map.
_CONVERTED = {"z_level": 0, "ceiling_height_m": 2.4}
_PRISTINE = {"x_offset": 0.0, "y_offset": 0.0, "scale": 1.0, "scale_x_adj": 1.0, "rotation": 0.0, "ref_ar": 0.75}
_DRAGGED = {"x_offset": 0.3, "y_offset": -0.2, "scale": 1.1, "scale_x_adj": 1.0, "rotation": 12.0, "ref_ar": 0.75}
_LEAN = math.radians(5.0)


def _map(mid: str, stack: dict, **fields: Any) -> dict:
    return {"id": mid, "name": mid.title(), "floor_id": "main", "created": "2020-01-01T00:00:00+00:00",
            "image": {"width": 1600, "height": 1200}, "stack": {**_CONVERTED, **copy.deepcopy(stack)},
            "room_bounds": {}, "receivers": [], "beacons": [], "calibration": {"mode": "none"}, **fields}


def _model(transforms: dict, gauge: dict | None) -> ModelStore:
    mdl = ModelStore.__new__(ModelStore)
    mdl.engine = MagicMock()
    mdl.store = AsyncMock()
    mdl.data = {"map_transforms": copy.deepcopy(transforms)}
    if gauge:
        mdl.data["world_gauge"] = dict(gauge)
    mdl.fabric = None
    return mdl


def _fabric(outstanding: str, **data: Any) -> FabricStore:
    """A fabric store that marks each step but one as done."""
    fab = FabricStore.__new__(FabricStore)
    fab.engine = MagicMock()
    fab.store = AsyncMock()
    fab.data = {"floors": {}, "history": [], "scanner_positions_m": {}, "beacon_positions_m": {},
                "rf_barriers_m": [], migrations.MARKER: sorted(_STEPS - {outstanding}), **data}
    return fab


# ── A map with no legacy stack ───────────────────────────────────────────────


async def _run_on_a_converted_home(step: str, record: dict | None, **stack: Any) -> tuple[dict, dict, dict | None]:
    """Run one step on a home that the conversion has finished with.

    Gives the counts of the run, the stored map "hall" and the placement of "hall" after the run.
    """
    maps = [_map("den", {}), _map("hall", stack)]
    transforms = {"den": _MEASURED}
    if record is not None:
        transforms["hall"] = record
    mdl = _model(transforms, {"m_per_unit": 20.0, "source_map_id": "den"})
    ms = maps_store_with(maps)
    fab = _fabric(step)
    stats = await migrations.async_run_photo_divorce(MagicMock(), mdl, ms, fab, None, migration_backup)
    assert stats["steps"] == [step] and step in fab.data[migrations.MARKER], "the step under test did not run"
    assert mdl.map_transform("den") == _MEASURED
    return stats, ms.data["maps"][1], mdl.map_transform("hall")


async def test_the_photo_repair_leaves_the_placement_of_a_map_with_no_legacy_stack() -> None:
    """The record is not measured, so no other rule of the step protects it."""
    stats, _, after = await _run_on_a_converted_home(migrations.PHOTO_DIVORCE, _PLACED)
    assert after == _PLACED
    assert stats["maps_repaired"] == []


async def test_a_legacy_tie_in_on_a_map_with_no_legacy_stack_is_dropped_and_a_metre_one_stays() -> None:
    """The four fields of a legacy tie-in have no frame left, so no placement can come from them."""
    metre = {"ref_map_id": "den", "date": "2026-01-02", "origin_x_m": 5.0, "origin_y_m": -3.0, "scale_x_m": 22.0,
             "scale_y_m": 16.5, "rotation_rad": 0.21, "shear_rad": 0.0}
    legacy = {"ref_map_id": "den", "date": "2026-01-03", "x_offset": 0.25, "y_offset": 0.1, "scale": 1.4,
              "rotation": -33.0}
    stats, hall, after = await _run_on_a_converted_home(
        migrations.TIE_INS_TO_METRES, _PLACED, tie_ins=[metre, legacy])
    assert hall["stack"] == {**_CONVERTED, "tie_ins": [metre]}
    assert (stats["tie_ins_converted"], stats["tie_ins_dropped"]) == (0, 1)
    assert after == _PLACED


async def test_an_unplaced_map_with_no_legacy_stack_stays_unplaced() -> None:
    stats, _, after = await _run_on_a_converted_home(migrations.UNMEASURED_PLACEMENTS, None)
    assert after is None
    assert stats["unmeasured_placed"] == 0


async def test_an_unreadable_placement_is_not_recovered_from_a_legacy_stack_that_is_gone() -> None:
    """One scale is good, so the record stays as it is and stays a fault that a person can see."""
    broken = {**_PLACED, "scale_x_m": None}
    stats, _, after = await _run_on_a_converted_home(migrations.UNREADABLE_PLACEMENTS, broken)
    assert after == broken
    assert (stats["placements_recovered"], stats["placements_left"]) == (0, 1)


async def test_the_shear_backfill_writes_no_lean_for_a_map_with_no_legacy_stack() -> None:
    stats, _, after = await _run_on_a_converted_home(migrations.SHEAR_SIGN, _PLACED)
    assert after == _PLACED
    assert stats["shear_signed"] == 0


# ── A map with a legacy stack, before the conversion ─────────────────────────


def _legacy_home(step: str) -> tuple[ModelStore, Any, FabricStore, CalibrationStore]:
    """A home before the conversion that holds work for each step. Each map has a legacy stack."""
    tie_in = {"ref_map_id": "den", "date": "2026-01-03", "x_offset": 0.25, "y_offset": 0.1, "scale": 1.4,
              "rotation": -33.0}
    # A solved matrix that leans by minus five degrees, beside a record that holds the lean with no sign.
    solved = {"_m": [1.0, math.sin(_LEAN), 0.0, math.cos(_LEAN) / 0.75], "_m_ar": 0.75, "ref_ar": 0.75,
              "x_offset": 0.13, "y_offset": -0.07}
    maps = [
        _map("den", {**_PRISTINE, "is_master": True},
             receivers=[{"id": "rx_den", "source": "rx_den", "x": 0.5, "y": 0.5}],
             lights=[{"entity_id": "light.den", "x": 0.5, "y": 0.5}]),
        _map("hall", {**_DRAGGED, "tie_ins": [tie_in]}),
        _map("porch", solved),
        _map("loft", _DRAGGED),
        _map("shed", _DRAGGED),
    ]
    mdl = _model({
        "den": _MEASURED,
        "hall": _PLACED,
        "porch": {**_PLACED, "shear_rad": round(_LEAN, 6)},
        "loft": {**_PLACED, "scale_x_m": None},
        "deleted": _PLACED,
    }, None)
    fab = _fabric(
        step,
        scanner_positions_m={"rx_den": {"x_m": 1.0, "y_m": 1.0, "z_m": 2.4, "floor_id": "main", "origin": "map",
                                        "map_id": "den"}},
        rf_barriers_m=[{"name": "Wall", "points_m": [[0, 0], [1, 0]], "floor_id": "main", "origin": "map"}])
    mdl.fabric = fab
    cal = CalibrationStore.__new__(CalibrationStore)
    cal.engine = MagicMock()
    cal.store = AsyncMock()
    cal._model = mdl
    cal.data = {"model": {}, "points": [
        {"id": "by_hand", "map_id": "den", "x_frac": 0.5, "y_frac": 0.5, "room": "", "floor_id": ""},
        {"id": "automatic", "map_id": "den", "x_m": 1.0, "y_m": 1.0, "floor_id": "main", "label": "[auto] beacon",
         "quality": "undersampled", "scanner_readings": [{"source": "rx_den", "mean_rssi": -90}]},
    ]}
    return mdl, maps_store_with(maps), fab, cal


def _legacy_stacks(maps: list[dict]) -> dict[str, dict]:
    """Each map's stack with no tie-in, because one step rewrites the tie-ins on purpose."""
    return {m["id"]: {k: copy.deepcopy(v) for k, v in m["stack"].items() if k != "tie_ins"} for m in maps}


# Each step before the conversion, and the last step, with the counts that show that the step did its work.
_WORK = [
    (migrations.PHOTO_DIVORCE,
     ("maps_repaired", "positions_rederived", "cal_points_anchored", "legacy_keys_stripped")),
    (migrations.LIGHTS_TO_METRES, ("lights_converted",)),
    (migrations.CAL_POINT_FLOORS, ("cal_points_floored",)),
    (migrations.BARRIER_IDS, ("barriers_identified",)),
    (migrations.AUTOCAL_HYGIENE, ("autocal_pruned",)),
    (migrations.SHEAR_SIGN, ("shear_signed",)),
    (migrations.UNREADABLE_PLACEMENTS, ("placements_recovered",)),
    (migrations.WORLD_GAUGE, ("gauge_seeded",)),
    (migrations.UNMEASURED_PLACEMENTS, ("unmeasured_placed",)),
    (migrations.TIE_INS_TO_METRES, ("tie_ins_converted",)),
    (migrations.ORPHAN_PLACEMENTS, ("orphan_placements_dropped",)),
]


@pytest.mark.parametrize("step,counts", _WORK, ids=[step for step, _ in _WORK])
async def test_a_step_other_than_the_conversion_keeps_the_legacy_stack_of_each_map(
        step: str, counts: tuple[str, ...]) -> None:
    mdl, ms, fab, cal = _legacy_home(step)
    before = _legacy_stacks(ms.data["maps"])

    stats = await migrations.async_run_photo_divorce(MagicMock(), mdl, ms, fab, cal, migration_backup)

    assert stats["steps"] == [step] and step in fab.data[migrations.MARKER], "the step under test did not run"
    for count in counts:
        assert stats[count], f"the step had no work for {count}"
    assert _legacy_stacks(ms.data["maps"]) == before


async def test_each_step_of_the_migration_but_the_conversion_has_a_case_above() -> None:
    """With no step marked as done, the run lists each step, so a new step fails here until it gets its case."""
    mdl, ms, fab, cal = _legacy_home(migrations.PHOTO_DIVORCE)
    fab.data[migrations.MARKER] = []
    stats = await migrations.async_run_photo_divorce(MagicMock(), mdl, ms, fab, cal, None)
    assert set(stats["steps"]) == {step for step, _ in _WORK} | {migrations.DERIVED_PLACEMENT}
