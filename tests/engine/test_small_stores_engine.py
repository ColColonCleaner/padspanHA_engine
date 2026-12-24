# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The movement history and Lost and Found on the engine's database (movement_store.py, lost_and_found_store.py).

The legacy tests of each class give it a stand-in for its store. These cases use the real database: what one store
saved, a second store loads, and a store with nothing to load starts empty and writes nothing.
"""
from __future__ import annotations

import pytest

from padspan_engine.const import LOST_AND_FOUND_STORE_KEY, MOVEMENT_STORE_KEY
from padspan_engine.context import Engine
from padspan_engine.lost_and_found_store import LostAndFoundStore
from padspan_engine.movement_store import MovementStore
from padspan_engine.storage import db, stored

TAG = "02:00:00:5A:5A:31"


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield Engine(database=connection, data_dir=tmp_path / "data")
    stored.Store.waiting.clear()
    connection.close()


async def test_a_move_is_in_the_database_and_a_second_movement_store_loads_it(engine) -> None:
    store = MovementStore(engine)
    assert await store.async_load() == []
    # A load with nothing to load writes nothing.
    assert await stored.Store(engine.database, MOVEMENT_STORE_KEY).async_load() is None
    await store.record(TAG, "Hall", "Kitchen", label="Example keys", padspan_id="ps_0000000000aa")
    again = MovementStore(engine)
    entries = await again.async_load()
    assert [(e["device"], e["from"], e["to"], e["label"], e["padspan_id"]) for e in entries] == [
        (TAG, "Hall", "Kitchen", "Example keys", "ps_0000000000aa")]
    assert again.get_history(TAG) == entries and again.get_history("another device") == []


async def test_a_last_room_is_in_the_database_and_a_second_lost_and_found_store_loads_it(engine) -> None:
    store = LostAndFoundStore(engine)
    assert await store.async_load() == {}
    assert await stored.Store(engine.database, LOST_AND_FOUND_STORE_KEY).async_load() is None
    await store.record(TAG, "Kitchen", label="Example keys", seen_at=1_790_000_000.0)
    # The store saves a moment later, to join several records in one write. The engine writes what waits at its stop.
    stored.flush_all()
    again = LostAndFoundStore(engine)
    records = await again.async_load()
    assert set(records) == {TAG} and records[TAG]["room"] == "Kitchen" and records[TAG]["label"] == "Example keys"
    await again.forget(TAG)
    stored.flush_all()
    assert await LostAndFoundStore(engine).async_load() == {}
