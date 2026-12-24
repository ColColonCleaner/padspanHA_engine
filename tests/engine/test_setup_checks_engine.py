# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The accuracy tips (setup_checks.setup_tips) on the engine's own objects.

The legacy tests of the tips give them a stand-in with the stores' documents. These cases put the engine's
ModelStore and FabricStore, loaded from the engine's database, into `engine.data[DOMAIN]`, where the tips read them.
The maps store has not moved into the engine. A case that needs a plan puts a holder of the maps document in its
place, and a case with no holder shows what the tips say while the engine holds no maps store.
"""
from __future__ import annotations

import copy
from types import SimpleNamespace

import pytest

from padspan_engine import model_store
from padspan_engine.const import DATA_FABRIC, DATA_MAPS, DATA_MODEL, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.fabric_store import FabricStore
from padspan_engine.model_store import ModelStore
from padspan_engine.setup_checks import setup_tips
from padspan_engine.storage import db, stored

TWO_FLOORS = [{"id": "main", "name": "Main"}, {"id": "upper", "name": "Upper"}]
ONE_HEIGHT = {"rx_hall": {"x_m": 1.0, "y_m": 1.0, "z_m": 2.4, "floor_id": "main"},
              "rx_loft": {"x_m": 3.0, "y_m": 2.0, "z_m": 2.4, "floor_id": "upper"}}
# A plan of a nearly square picture, placed 4m by 5.7m and never measured: out of shape.
PLAN = {"id": "m1", "name": "Example plan", "image": {"width": 975, "height": 945}, "receivers": [{"id": "rx_hall"}]}
OUT_OF_SHAPE = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 4.0, "scale_y_m": 5.7, "rotation_rad": 0.0}


@pytest.fixture
def engine(tmp_path, monkeypatch):
    # The legacy default document is one dict for each store that never loaded. A copy for each test keeps one
    # test's data out of the next.
    monkeypatch.setattr(model_store, "DEFAULT_DATA", copy.deepcopy(model_store.DEFAULT_DATA))
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield Engine(database=connection, data_dir=tmp_path / "data")
    stored.Store.waiting.clear()
    connection.close()


async def _home(engine: Engine, *, floors: list, scanners: dict, transforms: dict | None = None,
                gauge: dict | None = None) -> None:
    """Saves the stores' documents to the database, and puts stores that load them into engine.data[DOMAIN]."""
    mdl, fab = ModelStore(engine), FabricStore(engine)
    await mdl.async_setup()
    await fab.async_setup()
    mdl.data["floors"] = floors
    mdl.data["map_transforms"] = transforms or {}
    if gauge is not None:
        mdl.data["world_gauge"] = gauge
    fab.data["scanner_positions_m"] = scanners
    await mdl.store.async_save(mdl.data)
    await fab.store.async_save(fab.data)
    loaded_mdl, loaded_fab = ModelStore(engine), FabricStore(engine)
    await loaded_mdl.async_setup()
    await loaded_fab.async_setup()
    engine.data[DOMAIN] = {DATA_MODEL: loaded_mdl, DATA_FABRIC: loaded_fab}


async def test_the_tips_read_the_engines_model_and_fabric_stores(engine) -> None:
    await _home(engine, floors=TWO_FLOORS, scanners=ONE_HEIGHT)
    assert setup_tips(engine) == ["floor_heights", "receiver_heights"]
    # A floor with a storey height, and receivers at two heights: each tip goes.
    await _home(engine, floors=[{**TWO_FLOORS[0], "floor_to_floor_m": 2.8}, TWO_FLOORS[1]],
                scanners={**ONE_HEIGHT, "rx_loft": {**ONE_HEIGHT["rx_loft"], "z_m": 0.4}})
    assert setup_tips(engine) == []
    # One indoor floor and Outside is no home of two floors.
    await _home(engine, floors=[TWO_FLOORS[0], {"id": "__outside__"}], scanners=ONE_HEIGHT)
    assert setup_tips(engine) == []


async def test_with_no_maps_store_in_the_engine_the_plan_tips_are_not_given(engine) -> None:
    """The scale tip and the shape tip need the maps store, which stays in the legacy integration until it moves.
    Without it the tips say nothing about a plan, also where the model store holds no world gauge."""
    await _home(engine, floors=[TWO_FLOORS[0]], scanners={}, transforms={"m1": dict(OUT_OF_SHAPE)})
    assert DATA_MAPS not in engine.data[DOMAIN]
    assert setup_tips(engine) == []


async def test_with_a_plan_the_scale_tip_reads_the_model_stores_world_gauge(engine) -> None:
    await _home(engine, floors=[TWO_FLOORS[0]], scanners={})
    engine.data[DOMAIN][DATA_MAPS] = SimpleNamespace(data={"maps": [dict(PLAN)]})
    assert setup_tips(engine) == ["scale"]
    await _home(engine, floors=[TWO_FLOORS[0]], scanners={}, gauge={"m_per_unit": 0.01, "source_map_id": "m1"},
                transforms={"m1": dict(OUT_OF_SHAPE)})
    engine.data[DOMAIN][DATA_MAPS] = SimpleNamespace(data={"maps": [dict(PLAN)]})
    assert setup_tips(engine) == ["plan_shape"]
