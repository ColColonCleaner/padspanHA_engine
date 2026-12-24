# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The house's floors in order (the engine's starter_house.py).

Each case is new. The legacy function read Home Assistant's floor registry, and the engine's reads the engine's view
of it, which the bridge fills with the input `areas`.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from padspan_engine import quiet_errors as Q
from padspan_engine.const import DATA_MODEL, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.starter_house import house_floors
from padspan_engine.storage import db, stored


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    engine = Engine(database=connection, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {}
    yield engine
    stored.Store.waiting.clear()
    connection.close()


def test_the_floors_of_home_assistants_registry_come_by_level_and_then_by_name(engine) -> None:
    engine.floors.replace([{"floor_id": "upper", "name": "Upper", "level": 1}, {"floor_id": "yard", "name": "Yard"},
                           {"floor_id": "main", "name": "Main", "level": 0}, {"floor_id": "cellar", "name": "Cellar", "level": -1}])
    # A floor with no level counts as level 0 for the order, and its level stays None.
    assert house_floors(engine) == [{"id": "cellar", "name": "Cellar", "level": -1}, {"id": "main", "name": "Main", "level": 0},
                                    {"id": "yard", "name": "Yard", "level": None}, {"id": "upper", "name": "Upper", "level": 1}]


def test_with_no_floor_in_the_registry_the_model_stores_own_list_is_the_house(engine) -> None:
    own = [{"id": "ground", "name": "Ground", "level": 0, "floor_to_floor_m": 2.7}]
    engine.data[DOMAIN][DATA_MODEL] = SimpleNamespace(floors=lambda: list(own))
    assert house_floors(engine) == own
    engine.floors.replace([{"floor_id": "main", "name": "Main", "level": 0}])
    assert house_floors(engine) == [{"id": "main", "name": "Main", "level": 0}]


def test_with_no_registry_floor_and_no_model_store_the_house_has_the_main_floor(engine) -> None:
    assert house_floors(engine) == [{"id": "main", "name": "Main Floor"}]


def test_a_registry_that_fails_counts_one_quiet_error_and_gives_the_model_stores_list(engine, monkeypatch) -> None:
    def broken() -> list:
        raise RuntimeError("no registry")

    monkeypatch.setattr(engine.floors, "async_list_floors", broken)
    before = Q.COUNTS.get("websocket:model_get_floors", 0)
    assert house_floors(engine) == [{"id": "main", "name": "Main Floor"}]
    assert Q.COUNTS["websocket:model_get_floors"] == before + 1
