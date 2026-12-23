# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The store of stable device identities on the engine's database (device_registry.py).

The legacy tests of the class moved with it, and they give it a stand-in for its store. These cases use the real
database: a device that a person named is in the devices table, and a second store loads it.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.device_registry import DEVICE_REGISTRY_STORE_KEY, DeviceRegistry
from padspan_engine.object_store import ObjectStore
from padspan_engine.storage import db, stored

TAG = "02:00:00:5A:5A:21"
PASSER_BY = "02:00:00:5A:5A:22"


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield Engine(database=connection, data_dir=tmp_path / "data")
    stored.Store.waiting.clear()
    connection.close()


async def test_a_named_device_is_in_the_database_and_a_second_store_loads_it(engine) -> None:
    registry = DeviceRegistry(engine)
    await registry.async_load()
    assert registry.device_count() == 0
    padspan_id = registry.resolve_or_create(TAG, persist=True)
    await registry.async_set_label(padspan_id, "Example keys")
    assert padspan_id.startswith("ps_") and registry.get_label_by_key(TAG) == "Example keys"
    # The store's whole document is in the engine's database, under the store's legacy name.
    held = await stored.Store(engine.database, DEVICE_REGISTRY_STORE_KEY).async_load()
    assert held["devices"][padspan_id]["label"] == "Example keys"
    again = DeviceRegistry(engine)
    await again.async_load()
    assert again.resolve(TAG) == padspan_id and again.get_label(padspan_id) == "Example keys"
    assert again.find_by_label("Example keys") == padspan_id and again.device_count() == 1


async def test_a_device_that_nobody_named_stays_out_of_the_database(engine) -> None:
    registry = DeviceRegistry(engine)
    await registry.async_load()
    first = registry.resolve_or_create(PASSER_BY)
    # The same address gives the same id again, with no save.
    assert registry.resolve_or_create(PASSER_BY) == first and registry.device_count() == 0
    await registry.async_flush_dirty()
    assert await stored.Store(engine.database, DEVICE_REGISTRY_STORE_KEY).async_load() is None
    again = DeviceRegistry(engine)
    await again.async_load()
    assert again.resolve(PASSER_BY) is None


async def test_a_label_migration_with_nothing_new_writes_nothing(engine) -> None:
    """The legacy store wrote its file at each start. A save of the engine's store stamps its row with the time, so
    a start with no change must not save: the process's test of ten restarts compares the whole database."""
    labels = ObjectStore(engine)
    await labels.async_load()
    await labels.async_set(TAG, "Example keys")
    registry = DeviceRegistry(engine)
    await registry.async_load()
    assert await registry.async_migrate_from_object_store(labels) == {"migrated": 1, "merged": 0, "skipped": 0}

    def _stamp() -> list:
        return engine.database.execute("SELECT updated_at FROM json_rows WHERE name = ?", (DEVICE_REGISTRY_STORE_KEY,)).fetchall()

    first = _stamp()
    assert len(first) == 1
    again = DeviceRegistry(engine)
    await again.async_load()
    assert await again.async_migrate_from_object_store(labels) == {"migrated": 0, "merged": 0, "skipped": 1}
    assert _stamp() == first and again.get_label_by_key(TAG) == "Example keys"


async def test_a_refused_identity_is_counted_for_the_bridges_report_when_the_report_is_on(engine) -> None:
    registry = DeviceRegistry(engine)
    await registry.async_load()
    first = registry.resolve_or_create(TAG, persist=True)
    second = registry.resolve_or_create(PASSER_BY, persist=True)
    # The tag's address belongs to the first device, so the second device does not get it. With the report off,
    # the engine counts nothing.
    await registry.async_add_identity(second, "mac", TAG)
    assert registry.resolve(TAG) == first and engine.counts == {}
    engine.data[DOMAIN] = {DATA_SETTINGS: SimpleNamespace(data={"telemetry_enabled": True})}
    await registry.async_add_identity(second, "mac", TAG)
    assert registry.resolve(TAG) == first and engine.counts == {"device_identity_refused": 1}
