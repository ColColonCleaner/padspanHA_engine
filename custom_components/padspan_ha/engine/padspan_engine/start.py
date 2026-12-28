# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's start: its stores and its Bluetooth feed (CONVERSION_PLAN.md, section 7).

The legacy integration made and loaded its stores in `_ensure_stores` of its
`__init__.py`, and its feeds in `_async_start_live_feeds`. The engine's process
calls `start` once, after the INIT frame and the import of the legacy data.
`start` makes each store that the engine package holds, in the legacy order,
and puts each one into the engine's object table under its legacy key. Then it
makes the feed and the feed's ingest, which takes the bridge's batches, and
the solver, whose tick the process runs.

A store that does not load costs no other store its load, as in the legacy
setup: its error goes to the log and into `Started.failed`.

One legacy step runs later than in the legacy setup. In its sync mode `auto`,
the legacy model store read Home Assistant's devices and areas at its setup,
and it took each Bluetooth proxy with an area as a scanner. The engine's views
of them are empty until the bridge's first inputs arrive, so a sync here would
find no device. `sync_model_from_views` runs that sync once, when the views
hold a device and an area.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

from . import live_snapshot, migrations, plan_carry, snapshot_builder
from .adaptive_store import AdaptiveStore
from .bluetooth_live import async_setup_bluetooth_live, get_bluetooth_live
from .calibration_store import CalibrationStore
from .capture_store import CaptureStore
from .const import (
    DATA_ADAPTIVE, DATA_CALIBRATION, DATA_CAPTURE, DATA_COORDINATOR, DATA_DEVICE_REGISTRY, DATA_FABRIC, DATA_FORENSICS, DATA_LOST_AND_FOUND,
    DATA_MAPS, DATA_MODEL, DATA_MOVEMENT, DATA_OBJECTS, DATA_SETTINGS, DATA_TRACEBACK, DOMAIN,
)
from .context import Engine
from .coordinator import BRIDGE_SETTINGS, PadSpanCoordinator
from .device_registry import DeviceRegistry
from .fabric_store import FabricStore
from .forensics_store import ForensicsStore
from .ingest import Ingest
from .lost_and_found_store import LostAndFoundStore
from .maps_store import MapsStore
from .model_store import ModelStore
from .movement_store import MovementStore
from .object_store import ObjectStore
from .presence_coordinator import PresenceCoordinator
from .quiet_errors import note as _quiet_error
from .settings_store import SettingsStore
from .storage import db
from .storage.snapshots import FOLDER as SNAPSHOT_FOLDER, Snapshots
from .traceback_store import TracebackStore

_LOGGER = logging.getLogger(__name__)
FEED = "bluetooth_live"
SOLVER = "presence_coordinator"
MODEL_SYNCED = "_model_synced_from_views"       # the object table's mark that the model's sync ran since this start
DATA_SNAPSHOTS = "_snapshots"                   # the object table's key of the database's snapshots


@dataclass
class Started:
    """What `start` made: the feed's ingest, each part that is ready, and each part that failed with its error."""

    ingest: Ingest | None = None
    solver: PresenceCoordinator | None = None
    ready: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    # What the upgrade repairs did at this start (migrations.py), or None when they did not run.
    repairs: dict[str, Any] | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"ready": list(self.ready), "failed": dict(self.failed),
                "ingest": dict(self.ingest.counts) if self.ingest is not None else None}


async def _settings(engine: Engine) -> SettingsStore:
    store = SettingsStore(engine)
    await store.async_load()
    return store


async def _maps(engine: Engine) -> MapsStore:
    # The floor plans' records load, and each picture that an old release left in the public folder `www/` moves to
    # the private one. The pictures stay in Home Assistant's config folder.
    store = MapsStore(engine)
    await store.async_setup()
    return store


async def _model(engine: Engine) -> ModelStore:
    model = ModelStore(engine)
    await model.async_setup()
    # The fabric holds the room geometry and the spatial ground truth. At its first load it takes the model's legacy
    # copies once, and the model reads each of them through the fabric after that.
    fabric = FabricStore(engine)
    await fabric.async_setup(
        legacy_geometry=model.data.get("room_geometry_m"),
        legacy_spatial={
            "scanner_positions_m": model.data.get("scanner_positions_m"),
            "beacon_positions_m": model.data.get("beacon_positions_m"),
            "rf_barriers_m": model.data.get("rf_barriers_m"),
        },
    )
    model.attach_fabric(fabric)
    engine.data[DOMAIN][DATA_FABRIC] = fabric
    return model


async def _objects(engine: Engine) -> ObjectStore:
    store = ObjectStore(engine)
    await store.async_load()
    return store


async def _movement(engine: Engine) -> MovementStore:
    store = MovementStore(engine)
    await store.async_load()
    return store


async def _lost_and_found(engine: Engine) -> LostAndFoundStore:
    store = LostAndFoundStore(engine)
    await store.async_load()
    return store


async def _forensics(engine: Engine) -> ForensicsStore:
    # The presence sessions load and nothing is written. The process runs the sampler after the start.
    store = ForensicsStore(engine)
    await store.async_load()
    return store


async def _adaptive(engine: Engine) -> AdaptiveStore:
    store = AdaptiveStore(engine)
    await store.async_load()
    return store


async def _calibration(engine: Engine) -> CalibrationStore:
    held = engine.data[DOMAIN]
    store = CalibrationStore(engine)
    model = held.get(DATA_MODEL)
    if model:
        store.set_model_store(model)
    # The data loads now, and the forest trains in the background.
    await store.async_setup_fast()
    settings = held.get(DATA_SETTINGS)
    if settings is not None:
        # Walk a room on by default, once, now that the saved walks are there to see. A save of the settings that
        # fails must not keep the calibration from its load: the rule runs again at the next start.
        try:
            await settings.async_room_walk_default_once(store.data.get("points", []))
        except Exception:  # noqa: BLE001
            _quiet_error("setup:room_walk_default")
        # And whether this house has points from pinned beacons: a house that never had one never starts to take
        # them, and a house that has them goes on as it was.
        try:
            await settings.async_auto_points_once(store.data.get("points", []))
        except Exception:  # noqa: BLE001
            _quiet_error("setup:auto_points")
    return store


async def _traceback(engine: Engine) -> TracebackStore:
    # The Traceback history is the table `traceback_frames`, which the import of the legacy data filled before the
    # start. The load reads the last minutes into memory and writes nothing.
    store = TracebackStore(engine)
    await store.async_load()
    return store


async def _device_registry(engine: Engine) -> DeviceRegistry:
    registry = DeviceRegistry(engine)
    await registry.async_load()
    # Each label of the object store that the registry does not hold yet goes into it. This runs at each start, and
    # it skips a key that the registry knows.
    objects = engine.data[DOMAIN].get(DATA_OBJECTS)
    if objects and objects.all():
        stats = await registry.async_migrate_from_object_store(objects)
        if stats["migrated"] or stats["merged"]:
            _LOGGER.info("DeviceRegistry migration: %d devices, %d merged, %d skipped",
                         stats["migrated"], stats["merged"], stats["skipped"])
    return registry


async def _capture(engine: Engine) -> CaptureStore:
    # The recorder's manifest loads, and a session that a stop of the engine cut off is closed in it. No session
    # records until a person starts one.
    store = CaptureStore(engine)
    await store.async_load()
    return store


async def _coordinator(engine: Engine) -> PadSpanCoordinator:
    """The holder of the config entry's values and of the saved room list, as the legacy setup of the config entry
    made it. The config entry's values come from the bridge's input `bridge_settings`: the holder takes the last such
    message that came before this start, and each later one as it comes."""
    held = engine.data.get(DOMAIN, {})
    coord = PadSpanCoordinator()
    coord.take_config(held.get(BRIDGE_SETTINGS) or {})
    coord.ensure_defaults()

    # Restore the persisted room_tag_map.  It is saved into SettingsStore by the
    # set_room_tag_map service; without this load the coordinator starts empty on
    # every restart/reload, which blanks the Diagnostics check and the room→object
    # map the UI falls back to.
    try:
        _settings = held.get(DATA_SETTINGS)
        if _settings and not coord.room_tag_map:
            _saved_rtm = _settings.get("room_tag_map") or {}
            if isinstance(_saved_rtm, dict) and _saved_rtm:
                coord.room_tag_map = {
                    str(room): [str(k) for k in keys]
                    for room, keys in _saved_rtm.items()
                    if isinstance(keys, (list, tuple))
                }
                _LOGGER.info("Restored persisted room_tag_map (%d rooms)", len(coord.room_tag_map))
    except Exception as err:
        _LOGGER.exception("Failed to restore persisted room_tag_map: %s", err)

    # Ensure room metadata exists for all rooms
    try:
        mdl = held.get(DATA_MODEL)
        if mdl:
            await mdl.async_ensure_rooms(list(coord.room_tag_map.keys()))
    except Exception as err:
        _LOGGER.exception("ModelStore room ensure failed: %s", err)

    coord.mark_success()
    return coord


# Each store with its key in the engine's object table, in the legacy order: the settings, the floor plans and the
# model first, because the calibration store reads the settings and the model, and the registry of device identities after the device labels, because
# it takes each label that it does not hold yet. The legacy setup made the capture recorder after its first stores, the
# Forensics sessions after the lost-and-found store, and the Traceback history after the calibration store, in its
# deferred stores. The holder of the config entry's values is the last one: the legacy setup of the config entry made it
# after each store, and it reads the settings and the model.
STORES: tuple[tuple[str, Callable[[Engine], Awaitable[Any]]], ...] = (
    (DATA_SETTINGS, _settings),
    (DATA_MAPS, _maps),
    (DATA_MODEL, _model),
    (DATA_OBJECTS, _objects),
    (DATA_MOVEMENT, _movement),
    (DATA_LOST_AND_FOUND, _lost_and_found),
    (DATA_FORENSICS, _forensics),
    (DATA_ADAPTIVE, _adaptive),
    (DATA_CALIBRATION, _calibration),
    (DATA_TRACEBACK, _traceback),
    (DATA_DEVICE_REGISTRY, _device_registry),
    (DATA_CAPTURE, _capture),
    (DATA_COORDINATOR, _coordinator),
)


async def sync_model_from_views(engine: Engine) -> bool:
    """The legacy model store's sync at its setup. In the store's mode `auto`, each Bluetooth proxy of Home
    Assistant's device registry that has an area becomes a scanner of the house model, with that area as its room.

    The legacy setup ran it once, at its start. The engine's views of the devices and the areas are empty until the
    bridge's first inputs arrive, so the process calls this after each input of those two kinds, and it runs once:
    at the first call that finds a model in the mode `auto`, a device and an area. True when it ran.
    """
    held = engine.data.get(DOMAIN, {})
    model = held.get(DATA_MODEL)
    if model is None or held.get(MODEL_SYNCED) or model.sync_mode() != "auto":
        return False
    if not engine.devices.devices or not engine.areas.async_list_areas():
        return False
    held[MODEL_SYNCED] = True
    try:
        await model.async_sync_from_ha()
    except Exception as err:  # noqa: BLE001 - as the legacy setup: the model stays as it loaded
        _quiet_error("setup:init_model")
        _LOGGER.debug("Fabric HA sync on startup skipped: %s", err)
    return True


async def snapshot_before_a_change(engine: Engine, note: str, store_keys: list) -> str | None:
    """The snapshot that a change which the engine cannot undo asks for first: the name of a new snapshot of the
    whole database, or None when no snapshot was written.

    The legacy build gave such a change its automatic backup of the named stores (`ws_backup._auto_backup`), and the
    change refuses to run with no backup. PadSpan's own backups are the bridge's, and they hold bridge stores too. The
    stores that the engine's own changes name are all in its database, so its snapshot holds each of them.
    """
    held = engine.data.get(DOMAIN, {}).get(DATA_SNAPSHOTS)
    if held is None:
        return None
    snapshot = await held.take(engine, "upgrade")
    if snapshot is None:
        _LOGGER.warning("No snapshot before '%s': %s", note, held.failed)
        return None
    _LOGGER.info("Snapshot %s before '%s' (%s)", snapshot.name, note, ", ".join(str(key) for key in store_keys))
    return snapshot.name


async def run_upgrade_repairs(engine: Engine) -> dict[str, Any] | None:
    """The one-shot repairs of an upgraded install (migrations.py), as the legacy setup ran them at each start. Each
    step marks itself as done. The step that converts the stored placements deletes what it reads, so it runs only
    after a snapshot of the database. Gives the repairs' counts, or None when the model or the fabric did not load."""
    held = engine.data.get(DOMAIN, {})
    model, maps, fabric, calibration = held.get(DATA_MODEL), held.get(DATA_MAPS), held.get(DATA_FABRIC), held.get(DATA_CALIBRATION)
    if calibration and model and not calibration._model:
        calibration.set_model_store(model)
    if not (model and fabric):
        return None
    return await migrations.async_run_photo_divorce(engine, model, maps, fabric, calibration, snapshot_before_a_change)


async def redraw_plan_pins(engine: Engine) -> None:
    """Each placed plan's pins follow the metres (ws_fabric._redraw_plan_pins, T0389). A pin that a move in
    Mapping → Edit, or a write before this rule, left apart from its metres is redrawn at each start. The legacy setup
    ran this after the upgrade repairs. The step asks the bridge for nothing, so the start runs it, before the first
    poll. A failure costs the start nothing: the next start redraws the pins."""
    try:
        from .ws_fabric import _redraw_plan_pins  # noqa: PLC0415

        await _redraw_plan_pins(engine, engine.data.get(DOMAIN, {}).get(DATA_MODEL))
    except Exception as err:  # noqa: BLE001
        _quiet_error("setup:redraw_plan_pins")
        _LOGGER.debug("Plan pins not redrawn at start: %s", err)


async def strip_ignored(engine: Engine) -> dict[str, int] | None:
    """Each ignored device loses every place it holds (ignored_strip.py, T0389), also one ignored before this rule. A
    start with nothing left to remove changes nothing. The legacy setup ran this after its stores. The removal of
    calibration points asks the bridge for a backup first, and that answer comes through the frame loop, so the
    process runs this as a task after the start, never inside it. Gives the counts, or None after a failure."""
    try:
        from .ignored_strip import async_strip_ignored  # noqa: PLC0415

        _ex = (getattr(engine.data.get(DOMAIN, {}).get(DATA_SETTINGS), "data", None) or {}).get("excluded_objects") or []
        return await async_strip_ignored(engine, _ex)
    except Exception as err:  # noqa: BLE001 - a failure costs the start nothing: the strip runs again at the next start
        _quiet_error("setup:strip_ignored")
        _LOGGER.debug("Ignored devices not stripped at start: %s", err)
        return None


async def move_heights(engine: Engine) -> dict[str, int] | None:
    """Live Aboard's heights join the placement records (house3d_heights.py): a no-op once done, and nothing at all
    while Live Aboard is off. The legacy setup ran this after the strip of the ignored devices. The first copy asks
    the bridge for a backup, so the process runs this after the start too. Gives the count, or None after a failure."""
    try:
        from .house3d_heights import async_move_heights  # noqa: PLC0415

        return await async_move_heights(engine)
    except Exception as err:  # noqa: BLE001 - a failure costs the start nothing: a later start tries again
        _LOGGER.warning("Live Aboard heights move failed (non-fatal): %s", err)
        return None


async def after_start(engine: Engine) -> dict[str, Any]:
    """The steps of the legacy setup that ask the bridge for a backup, in the legacy order: the strip of the ignored
    devices, then the copy of Live Aboard's heights. The backup's answer comes through the frame loop, which does not
    turn while the start runs, so the engine's process runs these once after the start, as one task of its loop.
    Each step catches its own failure."""
    return {"strip_ignored": await strip_ignored(engine), "move_heights": await move_heights(engine)}


async def stop(engine: Engine) -> None:
    """What the legacy unload did for the parts that the engine holds. The process calls it once, at the engine's stop.

    The Forensics sessions that are not saved yet go into the database at once, with no wait for the save interval,
    as the legacy stop and unload saved them. The Traceback frames that wait in memory go into the database, as the
    legacy stop and unload flushed them to the segment files. A capture session that records is closed with the reason
    `unload`, so its manifest row is closed and its last lines are in its file. Without this, the next load closes the
    row as interrupted.
    """
    try:
        fs_store = engine.data.get(DOMAIN, {}).get(DATA_FORENSICS)
        if fs_store is not None:
            await fs_store.async_save_if_due(force=True)
    except Exception as err:  # noqa: BLE001 - the engine stops
        _quiet_error("setup:stop_forensics")
        _LOGGER.debug("Forensics save at stop failed: %s", err)
    try:
        tb_store = engine.data.get(DOMAIN, {}).get(DATA_TRACEBACK)
        if tb_store is not None:
            await tb_store.async_flush()
            _LOGGER.debug("Traceback flushed to the database (%d frames)", len(tb_store.frames))
    except Exception as err:  # noqa: BLE001 - the engine stops
        _quiet_error("setup:stop_traceback")
        _LOGGER.debug("Traceback flush error: %s", err)
    try:
        capture = engine.data.get(DOMAIN, {}).get(DATA_CAPTURE)
        if capture is not None and capture.recording:
            await capture.async_stop(reason="unload")
            _LOGGER.debug("Capture session closed on unload")
    except Exception as err:  # noqa: BLE001 - the engine stops
        _quiet_error("setup:unload_capture")
        _LOGGER.debug("Capture teardown error: %s", err)


def model_synced(engine: Engine) -> bool:
    """Whether the model's sync from Home Assistant ran since this start."""
    return bool(engine.data.get(DOMAIN, {}).get(MODEL_SYNCED))


async def start(engine: Engine) -> Started:
    """Makes each store and the feed. A part that the object table holds already stays as it is."""
    held = engine.data.setdefault(DOMAIN, {})
    started = Started()
    for key, make in STORES:
        if key in held:
            started.ready.append(key)
            continue
        try:
            held[key] = await make(engine)
        except Exception as err:  # noqa: BLE001 - one store that does not load must not cost the others theirs
            _LOGGER.error("PadSpan store failed to load: %s: %s: %s", key, type(err).__name__, err)
            started.failed[key] = f"{type(err).__name__}: {err}"
            continue
        started.ready.append(key)
    # Live Aboard on by default, once (settings_store.free_basics_3d_once). The legacy settings load ran it. The rule
    # waits for the bridge's answer on the licence key, so it runs here only when an input `features` came before the
    # start, and each later input `features` runs it again.
    settings = held.get(DATA_SETTINGS)
    if isinstance(settings, SettingsStore):
        await settings.async_free_basics_3d_quiet()
    # The model store's note of a moved plan also takes the sub-zones' places (plan_carry.py). The legacy websocket
    # registration made this call after the stores were made.
    plan_carry.attach(engine)
    # The forest trains in the background, and only when the positioning setting uses it.
    calibration = held.get(DATA_CALIBRATION)
    if calibration is not None:
        try:
            calibration.rf_train_if_used()
        except Exception as err:  # noqa: BLE001 - the feed must still start
            _LOGGER.error("PadSpan's forest did not start its training: %s: %s", type(err).__name__, err)
            started.failed["forest"] = f"{type(err).__name__}: {err}"
    # The database's snapshots (storage/snapshots.py). A database in memory, as a replay has, has no file to copy.
    if DATA_SNAPSHOTS not in held and (Path(engine.data_dir) / db.DATABASE_NAME).is_file():
        held[DATA_SNAPSHOTS] = Snapshots(engine.database, Path(engine.data_dir) / db.DATABASE_NAME, Path(engine.data_dir) / SNAPSHOT_FOLDER)
    # The upgrade repairs, once the stores that they read are there. The legacy setup ran them in the background after
    # its stores. The engine runs them before its first poll, so no poll reads a house that is half repaired. A
    # failure costs the start nothing, as in the legacy setup: the repairs run again at the next start.
    try:
        started.repairs = await run_upgrade_repairs(engine)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Photo divorce migration failed (non-fatal): %s", err)
        started.failed["upgrade_repairs"] = f"{type(err).__name__}: {err}"
    # Each placed plan's pins follow the metres, after the repairs, as in the legacy setup.
    await redraw_plan_pins(engine)
    # The legacy setup loaded the alert store here. The engine makes no rule set of the Follow alerts at its start: the
    # bridge's first input of the kind `alert_rules` puts it into the object table (alert_rules.py). Until then no
    # alert goes, and the carry of a shared beacon id waits, as it waited while the legacy store loaded.
    # The solver takes its input from the live snapshot, through its short cache (live_snapshot.py). A solve never
    # takes the live snapshot of the solve before it, so a solve interval under the cache's time still gets new readings.
    held.setdefault(live_snapshot.DATA_SOURCE, snapshot_builder._solver_snapshot)
    try:
        started.ingest = Ingest(get_bluetooth_live(engine) or await async_setup_bluetooth_live(engine), engine)
        started.ready.append(FEED)
    except Exception as err:  # noqa: BLE001
        _quiet_error("setup:feeds_bluetooth")
        _LOGGER.error("PadSpan's Bluetooth feed did not start: %s: %s", type(err).__name__, err)
        started.failed[FEED] = f"{type(err).__name__}: {err}"
    # The solver, under the key that the legacy setup gave it. It runs no poll here: the process starts its tick.
    try:
        started.solver = held.get(SOLVER) or PresenceCoordinator(engine)
        held[SOLVER] = started.solver
        started.ready.append(SOLVER)
    except Exception as err:  # noqa: BLE001
        _LOGGER.error("PadSpan's solver did not start: %s: %s", type(err).__name__, err)
        started.failed[SOLVER] = f"{type(err).__name__}: {err}"
    return started
