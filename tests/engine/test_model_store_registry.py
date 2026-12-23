# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The model store reads Home Assistant's areas and devices from the engine's views, and it keeps its document in the
engine's database (model_store.py, ha_views.py).

The legacy functions `async_sync_from_ha` and `async_sync_from_snapshot` imported Home Assistant's registry helpers.
In the engine they import the classes of the same names in ha_views.py, and no legacy test covered either function.
"""
from __future__ import annotations

import asyncio
import copy

import pytest

from padspan_engine import model_store
from padspan_engine.const import DEFAULT_FLOOR_ID, MODEL_STORE_KEY
from padspan_engine.context import Engine
from padspan_engine.model_store import ModelStore
from padspan_engine.storage import db
from padspan_engine.storage.stored import Store

AREAS = [{"id": "hall", "name": "Hall", "floor_id": "ground"}, {"id": "den", "name": "Den"}, {"id": "loft", "name": "Loft", "floor_id": "upper"}]
DEVICES = [
    # A receiver of an integration that reads Bluetooth, in an area with a floor.
    {"id": "dev-hall", "name": "hall-proxy", "area_id": "hall", "identifiers": [["esphome", "5A5A00000001"]], "config_entry_id": "entry-1"},
    # The name that a person gave wins, and an area with no floor gives the default floor.
    {"id": "dev-den", "name": "den-proxy", "name_by_user": "Den proxy", "area_id": "den", "identifiers": [["bluetooth", "02:00:00:5A:5A:02"]]},
    # No Bluetooth integration, and no scanner of that name: not a receiver.
    {"id": "dev-lamp", "name": "Loft lamp", "area_id": "loft", "identifiers": [["example_lights", "lamp-1"]]},
    # No Bluetooth integration, but the store knows a scanner of that name.
    {"id": "dev-known", "name": "loft-radio", "area_id": "loft", "identifiers": [["example_radio", "radio-1"]]},
    # No area, an area that the registry does not hold, and no name.
    {"id": "dev-nowhere", "name": "spare-proxy", "identifiers": [["esphome", "5A5A00000003"]]},
    {"id": "dev-gone", "name": "gone-proxy", "area_id": "attic", "identifiers": [["esphome", "5A5A00000004"]]},
    {"id": "dev-noname", "area_id": "hall", "identifiers": [["esphome", "5A5A00000005"]]},
]


@pytest.fixture
def engine(tmp_path, monkeypatch):
    # The legacy default document holds one scanners table for each store that never loaded. A copy for each test
    # keeps one test's scanners out of the next.
    monkeypatch.setattr(model_store, "DEFAULT_DATA", copy.deepcopy(model_store.DEFAULT_DATA))
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    engine = Engine(database=connection, data_dir=tmp_path / "data")
    engine.areas.replace(AREAS)
    engine.devices.replace(DEVICES)
    yield engine
    connection.close()


def _stored(engine: Engine) -> dict:
    return asyncio.run(Store(engine.database, MODEL_STORE_KEY).async_load())


def test_the_sync_from_home_assistant_reads_the_engines_devices_and_areas(engine) -> None:
    async def run() -> dict:
        store = ModelStore(engine)
        await store.async_setup()
        store.data["scanners"] = {
            "loft-radio": {"room": "Old room", "floor_id": "main", "source_type": "ha_sync"},
            "hall-proxy": {"room": "Pantry", "floor_id": "cellar", "source_type": "manual"},
        }
        await store.async_sync_from_ha()
        return store.data["scanners"]

    scanners = asyncio.run(run())
    assert scanners == {
        "hall-proxy": {"room": "Pantry", "floor_id": "cellar", "source_type": "manual"},      # a manual entry stays
        "Den proxy": {"room": "Den", "floor_id": DEFAULT_FLOOR_ID, "source_type": "ha_sync"},
        "loft-radio": {"room": "Loft", "floor_id": "upper", "source_type": "ha_sync"},
    }
    assert _stored(engine)["scanners"] == scanners, "the sync did not save the document in the engine's database"


def test_the_sync_from_home_assistant_adds_a_receiver_with_its_areas_floor(engine) -> None:
    async def run() -> dict:
        store = ModelStore(engine)
        await store.async_setup()
        await store.async_sync_from_ha()
        return store.data["scanners"]

    assert asyncio.run(run()) == {
        "hall-proxy": {"room": "Hall", "floor_id": "ground", "source_type": "ha_sync"},
        "Den proxy": {"room": "Den", "floor_id": DEFAULT_FLOOR_ID, "source_type": "ha_sync"},
    }


def test_the_sync_from_a_snapshot_takes_each_rooms_floor_from_the_engines_areas(engine) -> None:
    async def run() -> dict:
        store = ModelStore(engine)
        await store.async_setup()
        store.data["scanners"] = {"den-radio": {"room": "Pantry", "floor_id": "cellar", "source_type": "manual"}}
        await store.async_sync_from_snapshot([
            {"source": "hall-radio", "area_name": "Hall"},
            {"source": "loft-radio", "area": "Loft"},
            {"source": "den-radio", "area_name": "Den"},
            {"source": "yard-radio", "area_name": "Yard"},
            {"source": "no-area-radio"},
        ])
        return store.data["scanners"]

    scanners = asyncio.run(run())
    assert scanners == {
        "den-radio": {"room": "Pantry", "floor_id": "cellar", "source_type": "manual"},
        "hall-radio": {"room": "Hall", "floor_id": "ground", "source_type": "ha_sync"},
        "loft-radio": {"room": "Loft", "floor_id": "upper", "source_type": "ha_sync"},
        "yard-radio": {"room": "Yard", "floor_id": DEFAULT_FLOOR_ID, "source_type": "ha_sync"},
    }
    assert _stored(engine)["scanners"] == scanners


def test_a_new_store_reads_the_document_that_the_last_store_saved(engine) -> None:
    async def run() -> tuple[dict, dict]:
        first = ModelStore(engine)
        await first.async_setup()
        await first.async_sync_from_ha()
        second = ModelStore(engine)
        await second.async_setup()
        return first.data["scanners"], second.data["scanners"]

    saved, loaded = asyncio.run(run())
    assert saved and loaded == saved
