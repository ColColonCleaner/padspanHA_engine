"""Unit tests for FabricStore — the independent room-geometry ground truth.

Covers the two (and only two) geometry writers, the committed-floor guards,
the one-time legacy import, and ModelStore's read-through. The invariant
under test throughout: after a floor is built, no map/transform state can
reach room geometry — only commit_floor (bootstrap/overwrite) and
correct_room may write.
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from padspan_engine.fabric_store import FabricStore, _norm_geometry
from padspan_engine.model_store import ModelStore


def _make_fabric(data: dict | None = None) -> FabricStore:
    fab = FabricStore.__new__(FabricStore)
    fab.engine = MagicMock()
    fab.store = AsyncMock()
    fab.store.async_save = AsyncMock()
    fab.data = data if data is not None else {"floors": {}, "history": []}
    return fab


def _make_model(transforms: dict | None = None) -> ModelStore:
    mdl = ModelStore.__new__(ModelStore)
    mdl.engine = MagicMock()
    mdl.store = AsyncMock()
    mdl.store.async_save = AsyncMock()
    mdl.data = {"map_transforms": transforms or {}}
    mdl.fabric = None
    return mdl


_SQUARE = {"type": "poly", "points_m": [[0, 0], [4, 0], [4, 3], [0, 3]]}


# ---------------------------------------------------------------------------
# ModelStore read-through
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_model_store_reads_through_fabric() -> None:
    fab = _make_fabric()
    await fab.async_correct_room("main", "Kitchen", _SQUARE)
    await fab.async_correct_room("upper", "Loft",
                                 {"type": "circle", "cx_m": 2, "cy_m": 2, "r_m": 1})
    mdl = _make_model()
    mdl.data.update({"floors": [], "room_meta": {}, "room_geometry_m": {"Stale": {}}})
    mdl.attach_fabric(fab)

    geo = mdl.room_geometry_m()
    assert set(geo) == {"Kitchen", "Loft"}                    # never the stale legacy copy
    assert mdl.snapshot()["room_geometry_m"] == geo

    cents = mdl.room_centroids_m()
    assert cents["Kitchen"] == (pytest.approx(2.0), pytest.approx(1.5), "main")
    assert cents["Loft"] == (2.0, 2.0, "upper")

    assert mdl.beacon_room_from_geometry(2.0, 1.5, "main") == "Kitchen"
    assert mdl.beacon_room_from_geometry(2.0, 1.5, "upper") == "Loft"
    assert mdl.beacon_room_from_geometry(50.0, 50.0, "main") == ""
    assert mdl.has_spatial_model() is True


def test_model_store_without_fabric_is_empty_not_stale() -> None:
    mdl = _make_model()
    mdl.data["room_geometry_m"] = {"Stale": {"type": "poly", "floor_id": "main",
                                             "points_m": [[0, 0], [1, 0], [1, 1]]}}
    # No fabric attached: loud empty, never the legacy cache.
    assert mdl.room_geometry_m() == {}
    assert mdl.beacon_room_from_geometry(0.5, 0.5, "main") == ""


# ---------------------------------------------------------------------------
# Pass 2: spatial ground truth (scanners / beacons / barriers)
# ---------------------------------------------------------------------------


def _spatial_fabric() -> FabricStore:
    return _make_fabric({
        "floors": {}, "scanner_positions_m": {}, "beacon_positions_m": {},
        "rf_barriers_m": [], "light_positions_m": {}, "history": [],
    })


@pytest.mark.asyncio
async def test_placement_is_ground_truth_across_a_transform_change() -> None:
    """The doctrine, end to end, with no photo anywhere in it.

    A person placed this scanner in metres. Re-placing, re-measuring or
    deleting the floor plan underneath it cannot move it, because no code
    path converts image coordinates into fabric coordinates any more.
    """
    transforms = {"m1": {"origin_x_m": 0, "origin_y_m": 0, "scale_x_m": 10,
                         "scale_y_m": 10, "rotation_rad": 0, "floor_id": "main"}}
    mdl = _make_model(transforms)
    fab = _spatial_fabric()
    mdl.fabric = fab
    await mdl.async_set_scanner_position_m("rx", 5.0, 5.0, 2.4, "main")
    before = json.dumps(fab.data, sort_keys=True)

    m = {"id": "m1", "floor_id": "main", "stack": {},
         "receivers": [{"id": "rx", "source": "rx", "x": 0.5, "y": 0.5}], "beacons": []}
    transforms["m1"]["scale_x_m"] = 20        # the photo is re-placed...
    transforms["m1"]["scale_y_m"] = 20
    await mdl.async_rederive_map_fracs("m1", m)   # ...and redrawn from metres

    assert json.dumps(fab.data, sort_keys=True) == before
    assert fab.scanner_positions_m()["rx"]["x_m"] == pytest.approx(5.0)
    assert m["receivers"][0]["x"] == pytest.approx(0.25)   # the PIN moved


@pytest.mark.asyncio
async def test_rederive_draws_only_this_maps_floor() -> None:
    """Floors stack on the same footprint: every upstairs and basement
    scanner and beacon "lands inside" the main plan, and was appended to it
    and saved, drawn on the wrong floor from then on."""
    transforms = {"m1": {"origin_x_m": 0, "origin_y_m": 0, "scale_x_m": 10,
                         "scale_y_m": 10, "rotation_rad": 0, "floor_id": "main"}}
    mdl = _make_model(transforms)
    mdl.fabric = _spatial_fabric()
    await mdl.async_set_scanner_position_m("rx_main", 2.0, 2.0, 2.4, "main")
    await mdl.async_set_scanner_position_m("rx_up", 3.0, 3.0, 2.4, "upstairs")
    m = {"id": "m1", "floor_id": "main", "stack": {}, "receivers": [], "beacons": []}
    await mdl.async_rederive_map_fracs("m1", m)
    assert [rx["source"] for rx in m["receivers"]] == ["rx_main"]


def test_model_spatial_reads_loud_empty_without_fabric() -> None:
    mdl = _make_model()
    mdl.fabric = None
    assert mdl.scanner_positions_m() == {}
    assert mdl.beacon_positions_m() == {}
    assert mdl.rf_barriers_m() == []


@pytest.mark.asyncio
async def test_unmeasured_map_gets_no_invented_scale() -> None:
    """The 20 m fabrication is gone, and so is the derivation that carried it.

    `async_derive_transforms` walked every map on boot and wrote a placement
    for any that had `px_per_meter`, taking its ORIGIN from the stack — the
    other stored copy of the placement — and `(0,0)` for whichever map carried
    the master flag. It is deleted: a map's placement is written by the person
    who measures or places it, once, and boot does not guess one.
    """
    from padspan_engine.model_store import ModelStore

    assert not hasattr(ModelStore, "async_derive_transforms")
    mdl = _make_model()
    assert mdl.data.get("map_transforms", {}) == {}


@pytest.mark.asyncio
async def test_rederive_uses_the_maps_own_floor() -> None:
    """Moving a map in the Stack table can leave the old stack.floor_id
    beside the new floor_id; preferring the stack's added the wrong floor's
    devices and skipped the right one's."""
    transforms = {"m1": {"origin_x_m": 0, "origin_y_m": 0, "scale_x_m": 10,
                         "scale_y_m": 10, "rotation_rad": 0, "floor_id": "upstairs"}}
    mdl = _make_model(transforms)
    mdl.fabric = _spatial_fabric()
    await mdl.async_set_scanner_position_m("rx_up", 3.0, 3.0, 2.4, "upstairs")
    await mdl.async_set_scanner_position_m("rx_main", 2.0, 2.0, 2.4, "main")
    m = {"id": "m1", "floor_id": "upstairs", "stack": {"floor_id": "main"}, "receivers": [], "beacons": []}
    await mdl.async_rederive_map_fracs("m1", m)
    assert [rx["source"] for rx in m["receivers"]] == ["rx_up"]   # not the old floor's
