# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The one-shot upgrade repairs (migrations.py) on the engine's own model and fabric stores, in its database.

The legacy tests of the migration give it a stand-in for each store. These cases give it the engine's ModelStore and
FabricStore, so each marker and each converted light is in the database, and a second store loads it. The maps
store has not moved into the engine, so the cases that need one give it a small stand-in with the two names that the
migration reads of it: `data` and `async_update_map`.
"""
from __future__ import annotations

import copy
from typing import Any

import pytest

from padspan_engine import migrations, model_store
from padspan_engine.const import FABRIC_STORE_KEY, MAPS_STORE_KEY, MODEL_STORE_KEY
from padspan_engine.context import Engine
from padspan_engine.fabric_store import FabricStore
from padspan_engine.model_store import ModelStore
from padspan_engine.storage import db, stored

# A plan of 10m by 10m at the origin, as a record that a person measured, so the record stands in the conversion.
_RECORD = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0, "scale_y_m": 10.0, "rotation_rad": 0.0,
           "shear_rad": 0.0, "floor_id": "main", "reference_measurements": [{"note": "example"}]}
_GAUGE = {"m_per_unit": 10.0, "source_map_id": "m1"}


class _Maps:
    """The two names of the legacy maps store that the migration reads, for a list of maps with no stack."""

    def __init__(self, maps: list[dict]) -> None:
        self.data = {"maps": maps}
        self.updated: list[tuple[str, dict]] = []

    async def async_update_map(self, map_id: str, **fields: Any) -> None:
        self.updated.append((map_id, fields))


@pytest.fixture
def engine(tmp_path, monkeypatch):
    # The legacy default document is one dict for each store that never loaded. A copy for each test keeps one
    # test's data out of the next.
    monkeypatch.setattr(model_store, "DEFAULT_DATA", copy.deepcopy(model_store.DEFAULT_DATA))
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield Engine(database=connection, data_dir=tmp_path / "data")
    stored.Store.waiting.clear()
    connection.close()


async def _stores(engine: Engine) -> tuple[ModelStore, FabricStore]:
    mdl = ModelStore(engine)
    await mdl.async_setup()
    fab = FabricStore(engine)
    await fab.async_setup()
    mdl.attach_fabric(fab)
    return mdl, fab


async def test_with_no_gauge_the_steps_that_ran_are_in_the_database_and_the_rest_wait(engine) -> None:
    mdl, fab = await _stores(engine)
    fab.data["rf_barriers_m"] = [{"name": "Example wall", "points": [[0, 0], [1, 0]]}]
    await fab.store.async_save(fab.data)
    stats = await migrations.async_run_photo_divorce(engine, mdl, None, fab, None, None)
    assert stats["barriers_identified"] == 1 and stats["gauge_m_per_unit"] is None
    # A second fabric store reads the markers and the barrier's id from the database.
    again = FabricStore(engine)
    await again.async_setup()
    assert again.data[migrations.MARKER] == sorted([migrations.BARRIER_IDS, migrations.UNREADABLE_PLACEMENTS])
    barrier_id = again.data["rf_barriers_m"][0]["id"]
    assert barrier_id.startswith("bar_")
    # Each step that needs a gauge, a maps store or a calibration store waits for the next start.
    second = await migrations.async_run_photo_divorce(engine, mdl, None, again, None, None)
    assert second["barriers_identified"] == 0 and migrations.BARRIER_IDS not in second["steps"]
    assert migrations.DERIVED_PLACEMENT in second["steps"] and migrations.PHOTO_DIVORCE in second["steps"]
    assert again.data["rf_barriers_m"][0]["id"] == barrier_id


async def test_the_snapshot_callback_gets_the_engine_and_the_three_stores_and_the_lights_reach_the_database(engine) -> None:
    mdl, fab = await _stores(engine)
    mdl.data["world_gauge"] = dict(_GAUGE)
    mdl.data["map_transforms"] = {"m1": dict(_RECORD)}
    await mdl.store.async_save(mdl.data)
    maps = _Maps([{"id": "m1", "name": "Example plan", "floor_id": "main",
                   "lights": [{"entity_id": "light.example_lamp", "x": 0.5, "y": 0.25, "shape": "bar"}]}])
    calls: list[tuple[Any, str, list]] = []

    async def _backup(owner: Any, note: str, store_keys: list) -> str:
        calls.append((owner, note, list(store_keys)))
        return "example-backup"

    stats = await migrations.async_run_photo_divorce(engine, mdl, maps, fab, None, _backup)
    # The callback takes the object that the migration was given, which is the engine's object in the engine.
    assert len(calls) == 1 and calls[0][0] is engine
    assert calls[0][2] == [MAPS_STORE_KEY, MODEL_STORE_KEY, FABRIC_STORE_KEY]
    assert stats["conversion_backup_id"] == "example-backup" and stats["lights_converted"] == 1
    assert stats["conversion"]["record_won"] == 1 and maps.updated == [("m1", {"stack": {}})]
    again = FabricStore(engine)
    await again.async_setup()
    lamp = again.data["light_positions_m"]["light.example_lamp"]
    assert (lamp["x_m"], lamp["y_m"], lamp["floor_id"], lamp["shape"]) == (5.0, 2.5, "main", "bar")
    assert again.data[migrations.DERIVED_PLACEMENT_MAPS] == ["m1"]
    assert {migrations.DERIVED_PLACEMENT, migrations.LIGHTS_TO_METRES, migrations.WORLD_GAUGE} <= set(again.data[migrations.MARKER])
    # The measured record stands, and a second model store reads it from the database.
    model_again = ModelStore(engine)
    await model_again.async_setup()
    assert model_again.map_transform("m1")["reference_measurements"] == _RECORD["reference_measurements"]


async def test_with_no_snapshot_the_conversion_waits_and_its_marker_stays_out_of_the_database(engine) -> None:
    mdl, fab = await _stores(engine)
    mdl.data["world_gauge"] = dict(_GAUGE)
    mdl.data["map_transforms"] = {"m1": dict(_RECORD)}
    maps = _Maps([{"id": "m1", "name": "Example plan", "floor_id": "main"}])

    async def _no_backup(owner: Any, note: str, store_keys: list) -> None:
        return None

    stats = await migrations.async_run_photo_divorce(engine, mdl, maps, fab, None, _no_backup)
    assert stats["conversion"] is None and maps.updated == []
    again = FabricStore(engine)
    await again.async_setup()
    assert migrations.DERIVED_PLACEMENT not in again.data[migrations.MARKER]
    assert migrations.DERIVED_PLACEMENT_MAPS not in again.data
