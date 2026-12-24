# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's start makes each store that the engine holds and the Bluetooth feed (start.py).

The legacy integration did this in `_ensure_stores` and `_async_start_live_feeds`. These cases use the engine's real
database and a config folder with an empty `.storage`, which is a new install.
"""
from __future__ import annotations

import pytest

from padspan_engine import bluetooth_live, live_snapshot, snapshot_builder, start
from padspan_engine.adaptive_store import AdaptiveStore
from padspan_engine.calibration_store import CalibrationStore
from padspan_engine.const import (
    DATA_ADAPTIVE, DATA_CALIBRATION, DATA_DEVICE_REGISTRY, DATA_FABRIC, DATA_MODEL, DATA_OBJECTS, DATA_SETTINGS, DOMAIN,
)
from padspan_engine.context import Engine
from padspan_engine.device_registry import DeviceRegistry
from padspan_engine.contract import messages
from padspan_engine.fabric_store import FabricStore
from padspan_engine.model_store import ModelStore
from padspan_engine.object_store import ObjectStore
from padspan_engine.settings_store import SettingsStore
from padspan_engine.storage import db, stored

PARTS = ["settings", "model", "objects", "adaptive", "calibration", "device_registry", "bluetooth_live", "presence_coordinator"]


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    (tmp_path / "config" / ".storage").mkdir(parents=True)
    yield Engine(database=connection, data_dir=tmp_path / "data", config_dir=tmp_path / "config")
    stored.Store.waiting.clear()
    connection.close()


async def test_the_start_makes_each_store_and_the_feed_under_its_legacy_key(engine) -> None:
    started = await start.start(engine)
    assert started.failed == {} and started.ready == PARTS
    held = engine.data[DOMAIN]
    kinds = {DATA_SETTINGS: SettingsStore, DATA_MODEL: ModelStore, DATA_FABRIC: FabricStore, DATA_OBJECTS: ObjectStore,
             DATA_ADAPTIVE: AdaptiveStore, DATA_CALIBRATION: CalibrationStore, DATA_DEVICE_REGISTRY: DeviceRegistry}
    for key, kind in kinds.items():
        assert isinstance(held[key], kind), key
    # The calibration store reads the model, and the feed's ingest feeds the engine's one feed.
    assert held[DATA_CALIBRATION]._model is held[DATA_MODEL]
    assert started.ingest.live is bluetooth_live.get_bluetooth_live(engine)
    # The solver's input is the snapshot build.
    assert held[live_snapshot.DATA_SOURCE] is snapshot_builder._live_snapshot
    assert started.as_dict() == {"ready": PARTS, "failed": {}, "ingest": {"records": 0, "unknown_paths": 0, "content_missing": 0}}


async def test_the_two_rules_of_the_settings_that_wait_for_the_calibration_points_run_at_the_start(engine) -> None:
    await start.start(engine)
    settings = engine.data[DOMAIN][DATA_SETTINGS].data
    # A new house has no saved walk and no point from a pinned beacon.
    assert settings["room_walk_default_v1_applied"] is True and settings["calibration_room_walk"] is True
    assert settings["beacon_auto_by"] in ("start", "chosen", "kept")
    # Both are in the database, so the next start reads them.
    again = await SettingsStore(engine).async_load()
    assert again["room_walk_default_v1_applied"] is True and again["beacon_auto_by"] == settings["beacon_auto_by"]


async def test_a_store_that_does_not_load_costs_no_other_store_its_load(engine, monkeypatch, caplog) -> None:
    async def _broken(_self) -> None:
        raise ValueError("a made-up fault")

    monkeypatch.setattr(ObjectStore, "async_load", _broken)
    started = await start.start(engine)
    assert started.failed == {"objects": "ValueError: a made-up fault"}
    assert started.ready == [part for part in PARTS if part != "objects"] and started.ingest is not None
    assert DATA_OBJECTS not in engine.data[DOMAIN] and DATA_CALIBRATION in engine.data[DOMAIN]
    assert "PadSpan store failed to load: objects: ValueError: a made-up fault" in caplog.text


async def test_a_second_start_keeps_each_store_and_the_feed(engine) -> None:
    await start.start(engine)
    first = dict(engine.data[DOMAIN])
    second = await start.start(engine)
    assert second.ready == PARTS
    for key in (DATA_SETTINGS, DATA_MODEL, DATA_OBJECTS, DATA_ADAPTIVE, DATA_CALIBRATION, DATA_DEVICE_REGISTRY, bluetooth_live.DATA_KEY):
        assert engine.data[DOMAIN][key] is first[key], key


async def test_the_registry_of_device_identities_takes_each_label_of_the_object_store_at_the_start(engine) -> None:
    labels = ObjectStore(engine)
    await labels.async_load()
    await labels.async_set("02:00:00:5A:5A:21", "Example keys")
    started = await start.start(engine)
    assert started.failed == {}
    registry = engine.data[DOMAIN][DATA_DEVICE_REGISTRY]
    assert isinstance(registry, DeviceRegistry)
    assert registry.get_label_by_key("02:00:00:5A:5A:21") == "Example keys" and registry.device_count() == 1


async def test_a_batch_reaches_the_feed_through_the_starts_ingest(engine) -> None:
    started = await start.start(engine)
    batch = messages.Batch(now=100.0, wall=1_790_000_000.0, records=[
        [messages.PATH_CALLBACK, "02:00:00:5A:5A:01", "02:00:00:5A:5A:F1", -60, 99.5,
         {"name": "", "manufacturer_data": {"65535": "0102"}, "service_data": {}, "service_uuids": [], "connectable": False}]])
    started.ingest.apply(batch)
    assert started.as_dict()["ingest"]["records"] == 1
    assert "02:00:00:5A:5A:01" in bluetooth_live.get_bluetooth_live(engine)._seen_by_source
