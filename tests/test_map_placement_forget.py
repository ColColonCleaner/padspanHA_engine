# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A deleted map's placement goes with it (Projects T0389 A226).

A map's delete scrubbed the calibration points, the traceback and the hidden list, and left the map's record in the
model store's `map_transforms`. Every reader that walks all the records still counted it: the setup status's "the
plan has a scale" and Health's Map Transforms and Scale Calibration. The delete and the delete with a migration now
take it, and migration step 14 takes the ones left before, only while the maps store lists a map."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.padspan_ha import ai_wizard, migrations
from custom_components.padspan_ha.const import DATA_MAPS, DATA_MODEL, DOMAIN
from custom_components.padspan_ha.fabric_store import FabricStore
from custom_components.padspan_ha.migrations import MARKER, ORPHAN_PLACEMENTS, async_run_photo_divorce
from custom_components.padspan_ha.model_store import ModelStore
from custom_components.padspan_ha.ws_maps import ws_maps_delete, ws_maps_delete_migrate
from tests.conftest import maps_store_with, migration_backup

_GAUGE = {"m_per_unit": 20.0, "source_map_id": "gone"}
_PLACED = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 20.0, "scale_y_m": 15.0,
           "rotation_rad": 0.0, "shear_rad": 0.0, "reference_measurements": [{"m": 1}]}


def _mdl(transforms: dict, moved: dict | None = None) -> ModelStore:
    s = ModelStore.__new__(ModelStore)
    s.hass = MagicMock()
    s.store = AsyncMock()
    s.store.async_save = AsyncMock()
    s.data = {"map_transforms": transforms, "world_gauge": dict(_GAUGE), "plans_moved_from": dict(moved or {})}
    s.fabric = None
    return s


class _Maps:
    def __init__(self, maps: dict) -> None:
        self.maps = maps

    def get_map(self, mid):
        return self.maps.get(mid)

    def list_maps(self):
        return list(self.maps.values())

    async def async_update_map(self, mid, **kw):
        self.maps[mid].update(kw)

    async def async_delete_map(self, mid):
        self.maps.pop(mid, None)


def _hass(ms, mdl) -> MagicMock:
    hass = MagicMock()
    hass.data = {DOMAIN: {DATA_MAPS: ms, DATA_MODEL: mdl}}
    return hass


@pytest.mark.asyncio
async def test_a_deleted_map_takes_its_placement_with_it():
    ms = _Maps({"a": {"id": "a", "room_bounds": {}, "receivers": [], "beacons": []},
                "b": {"id": "b", "room_bounds": {}, "receivers": [], "beacons": []}})
    mdl = _mdl({"a": dict(_PLACED), "b": dict(_PLACED)})
    hass = _hass(ms, mdl)
    await ws_maps_delete(hass, MagicMock(), {"id": 1, "map_id": "a"})
    assert "a" not in ms.maps
    assert list(mdl.data["map_transforms"]) == ["b"]
    # The setup status no longer reads a scale from a map that is gone.
    await ws_maps_delete(hass, MagicMock(), {"id": 2, "map_id": "b"})
    state = {"model": {"map_transforms": mdl.data["map_transforms"]}}
    assert ai_wizard.has_scale(state) is False


@pytest.mark.asyncio
async def test_a_map_deleted_into_another_takes_its_placement_with_it():
    ms = _Maps({
        "src": {"id": "src", "room_bounds": {}, "receivers": [], "beacons": []},
        "tgt": {"id": "tgt", "room_bounds": {}, "receivers": [], "beacons": []},
    })
    mdl = _mdl({"src": dict(_PLACED), "tgt": dict(_PLACED)})
    await ws_maps_delete_migrate(_hass(ms, mdl), MagicMock(), {"id": 1, "map_id": "src", "target_map_id": "tgt"})
    assert list(ms.maps) == ["tgt"]
    assert list(mdl.data["map_transforms"]) == ["tgt"]


@pytest.mark.asyncio
async def test_a_failed_forget_never_fails_the_delete():
    ms = _Maps({"a": {"id": "a", "room_bounds": {}, "receivers": [], "beacons": []}})
    mdl = _mdl({"a": dict(_PLACED)})
    mdl.async_forget_map = AsyncMock(side_effect=RuntimeError("store write failed"))
    conn = MagicMock()
    await ws_maps_delete(_hass(ms, mdl), conn, {"id": 1, "map_id": "a"})
    assert "a" not in ms.maps
    conn.send_result.assert_called_once()


_ALL_BUT_14 = ["fabric_photo_divorce", "lights_to_metres", "cal_point_floors", "barrier_ids", "autocal_hygiene",
               "shear_sign", "unreadable_placements", "world_gauge_seed", "unmeasured_placements",
               "tie_ins_to_metres", "derived_world_placement"]


def _fab() -> FabricStore:
    f = FabricStore.__new__(FabricStore)
    f.hass = MagicMock()
    f.store = AsyncMock()
    f.store.async_save = AsyncMock()
    f.data = {"floors": {}, "history": [], "scanner_positions_m": {}, "beacon_positions_m": {},
              "rf_barriers_m": [], MARKER: list(_ALL_BUT_14)}
    return f


def _map(mid: str) -> dict:
    return {"id": mid, "name": mid, "floor_id": "main", "created": "2020-01-01T00:00:00+00:00",
            "image": {"width": 1600, "height": 1200}, "stack": {"z_level": 0, "ceiling_height_m": 2.4},
            "room_bounds": {}, "receivers": [], "beacons": [], "calibration": {"mode": "none"}}


@pytest.mark.asyncio
async def test_step_14_takes_the_placements_of_maps_deleted_before():
    assert set(_ALL_BUT_14) | {ORPHAN_PLACEMENTS} >= {migrations.DERIVED_PLACEMENT, migrations.PHOTO_DIVORCE}
    mdl = _mdl({"live": dict(_PLACED), "gone": dict(_PLACED), "gone2": dict(_PLACED)})
    fab = _fab()
    stats = await async_run_photo_divorce(MagicMock(), mdl, maps_store_with([_map("live")]), fab, None,
                                          migration_backup)
    assert list(mdl.data["map_transforms"]) == ["live"]
    assert stats["orphan_placements_dropped"] == ["gone", "gone2"]
    assert mdl.data["world_gauge"] == _GAUGE
    assert ORPHAN_PLACEMENTS in fab.data[MARKER]


@pytest.mark.asyncio
async def test_step_14_waits_while_the_maps_store_lists_no_map():
    mdl = _mdl({"a": dict(_PLACED), "b": dict(_PLACED)})
    fab = _fab()
    await async_run_photo_divorce(MagicMock(), mdl, maps_store_with([]), fab, None, migration_backup)
    assert sorted(mdl.data["map_transforms"]) == ["a", "b"], "an empty list can be a store that did not load"
    assert ORPHAN_PLACEMENTS not in fab.data[MARKER], "the step did not run, so it gets another turn"
