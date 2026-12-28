# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's start makes each store that the engine holds and the Bluetooth feed (start.py).

The legacy integration did this in `_ensure_stores` and `_async_start_live_feeds`. These cases use the engine's real
database and a config folder with an empty `.storage`, which is a new install.
"""
from __future__ import annotations

import copy

import pytest

from padspan_engine import bluetooth_live, ha_views, live_snapshot, migrations, snapshot_builder, start, ws_fabric
from padspan_engine import quiet_errors as Q
from padspan_engine.adaptive_store import AdaptiveStore
from padspan_engine.calibration_store import CalibrationStore
from padspan_engine.capture_store import CaptureStore
from padspan_engine.const import (
    CAPTURE_STORE_KEY, DATA_ADAPTIVE, DATA_CALIBRATION, DATA_CAPTURE, DATA_DEVICE_REGISTRY, DATA_FABRIC, DATA_FORENSICS, DATA_MAPS,
    DATA_MODEL, DATA_OBJECTS, DATA_SETTINGS, DATA_TRACEBACK, DOMAIN, MAPS_STORE_KEY,
)
from padspan_engine.context import Engine
from padspan_engine.device_registry import DeviceRegistry
from padspan_engine.contract import messages
from padspan_engine.fabric_store import FabricStore
from padspan_engine.forensics_store import ForensicsStore
from padspan_engine.model_store import ModelStore
from padspan_engine.object_store import ObjectStore
from padspan_engine.settings_store import SettingsStore
from padspan_engine.storage import db, snapshots, stored
from padspan_engine.traceback_store import TracebackStore

PARTS = ["settings", "maps", "model", "objects", "movement", "lost_and_found", "forensics", "adaptive", "calibration", "traceback", "device_registry",
         "capture", "coordinator", "bluetooth_live", "presence_coordinator"]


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
             DATA_ADAPTIVE: AdaptiveStore, DATA_CALIBRATION: CalibrationStore, DATA_DEVICE_REGISTRY: DeviceRegistry,
             DATA_TRACEBACK: TracebackStore, DATA_FORENSICS: ForensicsStore}
    for key, kind in kinds.items():
        assert isinstance(held[key], kind), key
    # The calibration store reads the model, and the feed's ingest feeds the engine's one feed.
    assert held[DATA_CALIBRATION]._model is held[DATA_MODEL]
    assert started.ingest.live is bluetooth_live.get_bluetooth_live(engine)
    # The solver's input is the snapshot build, through the function that gives a poll no build twice.
    assert held[live_snapshot.DATA_SOURCE] is snapshot_builder._solver_snapshot
    assert started.as_dict() == {"ready": PARTS, "failed": {}, "ingest": {"records": 0, "unknown_paths": 0, "content_missing": 0,
                                                                                    "mqtt": 0, "mqtt_off": 0, "mqtt_unknown": 0}}


async def test_the_engines_stop_closes_a_capture_session_that_records_as_the_legacy_unload_did(engine) -> None:
    await start.start(engine)
    capture = engine.data[DOMAIN][DATA_CAPTURE]
    assert isinstance(capture, CaptureStore) and not capture.recording
    await start.stop(engine)                                    # with no session, the stop writes nothing
    assert await stored.Store(engine.database, CAPTURE_STORE_KEY).async_load() is None
    session = capture.start_session({"t": "hdr", "sv": 1, "ver": "test", "dm": "sample", "poll_s": 5.0, "vw": 2, "vt": 2},
                                    minutes=5, sources=["example_receiver"], source_to_area={"example_receiver": "Office"},
                                    source_to_floor={"example_receiver": "main"})
    assert capture.recording
    await start.stop(engine)
    assert not capture.recording
    # A new store reads the closed row from the database: the next start has no open session to close as interrupted.
    again = CaptureStore(engine)
    await again.async_load()
    (row,) = again.list_sessions()
    assert (row["id"], row["open"], row["stop_reason"]) == (session, False, "unload")


async def test_the_start_runs_the_upgrade_repairs_and_a_start_with_no_change_saves_no_store_again(engine, tmp_path) -> None:
    started = await start.start(engine)
    assert "upgrade_repairs" not in started.failed and isinstance(started.repairs, dict)
    # A new house has no measured plan, so the steps that need the house's scale wait, and no conversion runs.
    assert started.repairs["gauge_m_per_unit"] is None and started.repairs["conversion"] is None
    fabric = engine.data[DOMAIN][DATA_FABRIC]
    markers = set(fabric.data[migrations.MARKER])
    assert {migrations.BARRIER_IDS, migrations.UNREADABLE_PLACEMENTS} <= markers
    assert not {migrations.DERIVED_PLACEMENT, migrations.PHOTO_DIVORCE} & markers
    made = engine.data[DOMAIN][start.DATA_SNAPSHOTS]
    assert made.folder == tmp_path / "data" / snapshots.FOLDER and snapshots.list_snapshots(made.folder) == []

    def stamps() -> list:
        return engine.database.execute("SELECT name, updated_at FROM json_rows ORDER BY name").fetchall()

    before = stamps()
    engine.data.pop(DOMAIN)
    again = await start.start(engine)
    assert isinstance(again.repairs, dict) and stamps() == before, "a start with no change saved a store"


_PLAN = {"id": "g1", "name": "Measured", "floor_id": "main", "image": {"filename": "other.png", "width": 640, "height": 480, "sha256": "gg"},
         "updated": "2026-11-09", "room_bounds": {}, "beacons": [], "lights": [], "stack": {"z_level": 0, "ceiling_height_m": 2.4},
         "receivers": [{"id": "r1", "source": "example_receiver", "x": 0.9, "y": 0.9, "room": ""}]}
_PLACEMENT = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0, "scale_y_m": 8.0, "rotation_rad": 0.0, "floor_id": "main"}


async def test_the_start_redraws_a_placed_plans_pin_from_its_receivers_metres_as_the_legacy_setup_did(engine) -> None:
    """Port of tests/test_redraw_plan_pins.py::test_the_plans_are_redrawn_at_each_start, which read the call in the
    legacy setup's text. This case runs two starts on the real stores: a pin that a write left apart from its
    receiver's metres stands at the metres' place after the next start, in memory and in the database."""
    await start.start(engine)
    held = engine.data[DOMAIN]
    model, maps = held[DATA_MODEL], held[DATA_MAPS]
    maps.data["maps"] = [copy.deepcopy(_PLAN)]
    await maps.store.async_save(maps.data)
    await model.async_set_map_transform("g1", dict(_PLACEMENT), reanchor=True)
    await model.async_set_scanner_position_m("example_receiver", 2.0, 2.0, 2.4, "main")
    (pin,) = maps.get_map("g1")["receivers"]
    assert (pin["x"], pin["y"]) == (0.9, 0.9), "no write of this case redrew the pin, so the next start has work"
    stored.flush_all()
    engine.data.pop(DOMAIN)
    again = await start.start(engine)
    assert again.failed == {}
    (pin,) = engine.data[DOMAIN][DATA_MAPS].get_map("g1")["receivers"]
    assert (pin["source"], pin["x"], pin["y"]) == ("example_receiver", 0.2, 0.25)
    stored.flush_all()
    (saved,) = (await stored.Store(engine.database, MAPS_STORE_KEY).async_load())["maps"][0]["receivers"]
    assert (saved["x"], saved["y"]) == (0.2, 0.25)

    # The next start finds each pin at its metres' place, so it saves no store: a restart leaves the database as it was.
    def stamps() -> list:
        return engine.database.execute("SELECT name, updated_at FROM json_rows ORDER BY name").fetchall()

    before = stamps()
    engine.data.pop(DOMAIN)
    await start.start(engine)
    stored.flush_all()
    assert stamps() == before, "a start with no pin to move saved a store"


async def test_the_start_redraws_the_pins_after_the_upgrade_repairs_with_the_model_of_this_start(engine, monkeypatch) -> None:
    """New: the legacy setup ran the redraw after the upgrade repairs, with the model store of its object table."""
    order: list[str] = []
    repairs = start.run_upgrade_repairs

    async def _repairs(eng: Engine):
        order.append("repairs")
        return await repairs(eng)

    async def _redraw(eng: Engine, mdl) -> None:
        assert mdl is eng.data[DOMAIN][DATA_MODEL]
        order.append("redraw")

    monkeypatch.setattr(start, "run_upgrade_repairs", _repairs)
    monkeypatch.setattr(ws_fabric, "_redraw_plan_pins", _redraw)
    await start.start(engine)
    assert order == ["repairs", "redraw"]


async def test_a_pin_redraw_that_fails_at_the_start_is_counted_and_costs_the_start_nothing(engine, monkeypatch) -> None:
    """New: a fault of the redraw gives one count of the quiet error site, as the legacy setup's block did."""
    async def _fails(eng: Engine, mdl) -> None:
        raise RuntimeError("a made-up fault of the redraw")

    monkeypatch.setattr(ws_fabric, "_redraw_plan_pins", _fails)
    before = Q.COUNTS.get("setup:redraw_plan_pins", 0)
    started = await start.start(engine)
    assert started.failed == {} and started.ready == PARTS
    assert Q.COUNTS["setup:redraw_plan_pins"] == before + 1


async def test_the_one_way_conversion_of_the_placements_runs_after_a_snapshot_of_the_database(engine) -> None:
    """The step deletes what it reads. The legacy build gave it an automatic backup, and the engine gives it a
    snapshot of its database. With no snapshot, the step does not run."""
    await start.start(engine)
    held = engine.data[DOMAIN]
    # A plan of 10m by 10m that a person measured, with one light on it, and the house's scale from that plan.
    held[DATA_MODEL].data["world_gauge"] = {"m_per_unit": 10.0, "source_map_id": "m1"}
    held[DATA_MODEL].data["map_transforms"] = {"m1": {
        "origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0, "scale_y_m": 10.0, "rotation_rad": 0.0, "shear_rad": 0.0,
        "floor_id": "main", "reference_measurements": [{"note": "example"}]}}
    await held[DATA_MODEL].store.async_save(held[DATA_MODEL].data)
    held[DATA_MAPS].data = {"maps": [{"id": "m1", "name": "Example plan", "floor_id": "main",
                                      "lights": [{"entity_id": "light.example_lamp", "x": 0.5, "y": 0.25, "shape": "bar"}]}]}
    await held[DATA_MAPS].store.async_save(held[DATA_MAPS].data)

    # With no snapshots object, as an engine with a database in memory has, the conversion waits.
    made = held.pop(start.DATA_SNAPSHOTS)
    waiting = await start.run_upgrade_repairs(engine)
    assert waiting["conversion"] is None and migrations.DERIVED_PLACEMENT not in held[DATA_FABRIC].data[migrations.MARKER]
    assert snapshots.list_snapshots(made.folder) == []

    held[start.DATA_SNAPSHOTS] = made
    done = await start.run_upgrade_repairs(engine)
    (snapshot,) = snapshots.list_snapshots(made.folder)
    assert snapshot.reason == "upgrade" and done["conversion_backup_id"] == snapshot.name
    assert (done["conversion"]["converted"], done["conversion"]["record_won"]) == (1, 1)
    assert migrations.DERIVED_PLACEMENT in held[DATA_FABRIC].data[migrations.MARKER]
    # The snapshot holds the database as it was before the conversion: the light is still on the plan's record.
    copy = engine.data_dir / "before.db"
    snapshots.restore_to(snapshot.path, copy)
    before = db.open_database(copy)
    try:
        saved = await stored.Store(before, MAPS_STORE_KEY).async_load()
        assert saved["maps"][0]["lights"][0]["entity_id"] == "light.example_lamp"
    finally:
        before.close()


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


DEVICES = {"devices": [
    {"id": "d1", "name": "kitchen-proxy", "area_id": "kitchen", "identifiers": [["esphome", "kitchen-proxy"]]},
    {"id": "d2", "name": "Example lamp", "area_id": "kitchen", "identifiers": [["example_lights", "1"]]},     # no Bluetooth proxy
    {"id": "d3", "name": "hall-proxy", "identifiers": [["esphome", "hall-proxy"]]},                            # no area
]}
AREAS = {"areas": [{"id": "kitchen", "name": "Kitchen", "floor_id": "ground"}], "floors": [{"floor_id": "ground", "name": "Ground", "level": 0}]}


async def test_the_models_sync_from_home_assistant_runs_once_when_the_views_hold_a_device_and_an_area(engine) -> None:
    """The legacy setup ran this sync at its start, when Home Assistant's registries were whole. The engine's views
    are empty until the bridge's first inputs arrive."""
    await start.start(engine)
    model = engine.data[DOMAIN][DATA_MODEL]
    assert model.sync_mode() == "auto" and not model.data.get("scanners")
    assert await start.sync_model_from_views(engine) is False             # the views are empty
    assert ha_views.apply_input(engine, "devices", DEVICES)
    assert await start.sync_model_from_views(engine) is False             # devices, and no area yet
    assert ha_views.apply_input(engine, "areas", AREAS)
    assert await start.sync_model_from_views(engine) is True
    # The one Bluetooth proxy with an area is a scanner of the model, with that area as its room.
    assert model.data["scanners"] == {"kitchen-proxy": {"room": "Kitchen", "floor_id": "ground", "source_type": "ha_sync"}}
    # It runs once after a start, as in the legacy setup.
    assert await start.sync_model_from_views(engine) is False
    # The model saved the scanner, so a second model store loads it.
    again = ModelStore(engine)
    await again.async_setup()
    assert again.data["scanners"] == model.data["scanners"]


async def test_a_model_in_the_mode_manual_takes_no_scanner_from_home_assistant(engine) -> None:
    await start.start(engine)
    model = engine.data[DOMAIN][DATA_MODEL]
    await model.async_set_sync_mode("manual")
    ha_views.apply_input(engine, "devices", DEVICES)
    ha_views.apply_input(engine, "areas", AREAS)
    assert await start.sync_model_from_views(engine) is False and not model.data.get("scanners")


async def test_a_batch_reaches_the_feed_through_the_starts_ingest(engine) -> None:
    started = await start.start(engine)
    batch = messages.Batch(now=100.0, wall=1_790_000_000.0, records=[
        [messages.PATH_CALLBACK, "02:00:00:5A:5A:01", "02:00:00:5A:5A:F1", -60, 99.5,
         {"name": "", "manufacturer_data": {"65535": "0102"}, "service_data": {}, "service_uuids": [], "connectable": False}]])
    started.ingest.apply(batch)
    assert started.as_dict()["ingest"]["records"] == 1
    assert "02:00:00:5A:5A:01" in bluetooth_live.get_bluetooth_live(engine)._seen_by_source
