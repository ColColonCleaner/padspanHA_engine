# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Runs the engine's snapshot build on the house of the set `snapshot_builds`, at each recorded moment (CONVERSION_PLAN.md, section 13).

The legacy harness `tests/golden_snapshot.py` made one fixed house, handed a
fixed list of advertisements to the legacy feed, and ran the legacy snapshot
build at six moments. `tools/write_sets.py` wrote what this module reads:

    script.jsonl   the advertisements as batches, the receivers of Home Assistant's scanner list, and a `tick` at
                   each build with the two clock readings
    inputs.json    the house: Home Assistant's side with the keys of the contract's input messages, and each store
                   of the product with its content (tools/capture_house.py)

`replay_builds` gives the engine's views that house through the same input
messages that the bridge sends, makes each store as the harness made it, feeds
the script into the engine's ingest, and runs the engine's build at each tick.
It takes the record that the harness takes: the whole snapshot, and what the
build kept for the next one. The engine's build did what the legacy build did
when each record equals the line of `records.jsonl` for its build.

Each clock that the build and the feed read is the script's clock, as in the
harness, which also put its clock in the place of `time.time` for each module.
"""
from __future__ import annotations

import asyncio
import copy
import json
from collections import OrderedDict
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from typing import Any
from unittest.mock import patch

from padspan_engine import bluetooth_live, findmy, ha_views, inputs, label_follow, snapshot_builder as SB
from padspan_engine.const import (
    DATA_BEACON_LAST_MACS, DATA_CALIBRATION, DATA_DEVICE_REGISTRY, DATA_MODEL, DATA_OBJECT_HISTORY, DATA_OBJECTS, DATA_SETTINGS,
    DOMAIN,
)
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.device_registry import DeviceRegistry
from padspan_engine.ingest import Ingest
from padspan_engine.object_store import ObjectStore
from padspan_engine.private_ble_resolver import PrivateBLEResolver
from padspan_engine.storage import db
from tests.engine.reference import replay
from tests.engine.reference.recorder import line, plain


class BuildClock:
    """The script's clock, with the names of the `time` module that the build reads."""

    def __init__(self, monotonic_at_0: float) -> None:
        self.monotonic_at_0 = monotonic_at_0
        self.monotonic_s = monotonic_at_0
        self.wall_s = 0.0

    def set(self, now: float, wall: float) -> None:
        self.monotonic_s, self.wall_s = now, wall

    def monotonic(self) -> float:
        return self.monotonic_s

    def time(self) -> float:
        return self.wall_s

    def perf_counter(self) -> float:
        """The harness's clock gives its own seconds here, from 0 at the run's start."""
        return self.monotonic_s - self.monotonic_at_0

    thread_time = perf_counter

    def now(self) -> datetime:
        return datetime.fromtimestamp(self.wall_s, tz=timezone.utc)


class Disk:
    """A store's place, as the harness's stand-in: what a save wrote is what a load gives."""

    def __init__(self, saved: Any = None) -> None:
        self.saved = saved
        self.saves = 0

    async def async_load(self) -> Any:
        return copy.deepcopy(self.saved)

    async def async_save(self, data: Any) -> None:
        self.saved, self.saves = copy.deepcopy(data), self.saves + 1

    def async_delay_save(self, function: Any, delay: float = 0) -> None:
        self.saved, self.saves = copy.deepcopy(function()), self.saves + 1


def make_house(house: dict[str, Any], data_dir: Path, database: Any = None) -> tuple[Engine, dict[str, Disk]]:
    """The engine with the harness's house: its views from input messages, and its stores as the harness made them.
    With no `database`, the engine opens its database in `data_dir`."""
    if database is None:
        database = db.open_database(data_dir / db.DATABASE_NAME)
    engine = Engine(database=database, data_dir=data_dir)

    async def _job(function, *args):
        return function(*args)

    engine.async_add_executor_job = _job  # type: ignore[method-assign]
    # Home Assistant's side, through the input messages of the contract.
    inputs.take_home(engine, house["home"])
    for kind, data in (("areas", {"areas": house["areas"], "floors": []}), ("devices", {"devices": house["devices"]}),
                       ("entities", {"entities": house["entities"]}),
                       ("entity_states", {"states": [{key: state[key] for key in ("entity_id", "state", "attributes")} for state in house["states"]]}),
                       ("config_entries", {"entries": house["config_entries"]})):
        if not ha_views.apply_input(engine, kind, data):
            raise replay.ScriptError(f"no view of the engine takes the input kind {kind}")
    settings = copy.deepcopy(house["settings"])
    labels = ObjectStore.__new__(ObjectStore)
    labels.engine, labels._data = engine, copy.deepcopy(house["labels"])
    ids = DeviceRegistry.__new__(DeviceRegistry)
    ids.engine, ids._devices, ids._index, ids._dirty = engine, copy.deepcopy(house["device_registry"]), {}, False
    ids._ephemeral = OrderedDict()
    ids._rebuild_index()
    stores = {"history": Disk(copy.deepcopy(house["object_history_file"])), "findmy": Disk(), "links": Disk()}
    engine.data[DOMAIN] = {
        DATA_SETTINGS: NS(data=settings, get=lambda key, default=None: settings.get(key, default)),
        DATA_OBJECTS: labels,
        DATA_DEVICE_REGISTRY: ids,
        DATA_CALIBRATION: NS(data=copy.deepcopy(house["calibration"])),
        DATA_MODEL: NS(beacon_positions_m=lambda: copy.deepcopy(house["model"]["beacon_positions_m"])),
        "_obj_hist_store": stores["history"],
        SB._FINDMY: findmy.FindMyBridge(), SB._FINDMY_STORE: stores["findmy"],
        SB._LABEL_LINKS: label_follow.LabelLinks(), SB._LABEL_LINKS_STORE: stores["links"],
        "presence_coordinator": NS(data=copy.deepcopy(house["coordinator_data"])),
    }
    return engine, stores


def replay_builds(folder: Path, data_dir: Path, builds: int | None = None) -> list[dict[str, Any]]:
    """The record of each build of the set in `folder`, from the engine's snapshot build."""
    house = json.loads((folder / "inputs.json").read_text(encoding="utf-8"))
    engine, stores = make_house(house, data_dir)
    resolver = PrivateBLEResolver(engine)
    resolver._devices = [{"canonical_id": key["canonical_id"], "name": key["name"], "irk_bytes": bytes.fromhex(key["irk"])}
                         for key in house["phone_keys"]]
    ingest = Ingest(bluetooth_live.BluetoothLive(engine))
    clock = BuildClock(house["clock"]["monotonic_at_0"])
    records: list[dict[str, Any]] = []

    async def _resolver(_engine: Engine) -> PrivateBLEResolver:
        return resolver

    loop = asyncio.new_event_loop()
    engine.bound_loop = loop
    try:
        with ExitStack() as patches:
            patches.enter_context(patch.object(SB, "time", clock))
            patches.enter_context(patch.object(SB.dt_util, "utcnow", clock.now))
            patches.enter_context(patch.object(SB, "get_bluetooth_live", lambda _engine: ingest.live))
            patches.enter_context(patch.object(SB, "_get_ble_resolver", _resolver))
            patches.enter_context(patch("time.time", clock.time))
            for kind, value in replay.read_script(folder / "script.jsonl"):
                if kind == "batch":
                    ingest.apply(messages.from_dict(messages.Batch, value))
                elif kind == "input":
                    ingest.receivers(messages.from_dict(messages.Input, value).data)
                else:
                    # The build reads the feed itself. The feed's clock and the build's clock take the tick's readings.
                    bluetooth_live.time.set(value["now"], value["wall"])
                    clock.set(value["now"], value["wall"])
                    snapshot = loop.run_until_complete(SB._build_live_snapshot(engine))
                    SB.ensure_ads_enriched(engine, snapshot)        # the build as a screen gets it
                    held = engine.data[DOMAIN]
                    records.append(plain({
                        "at_s": value["now"] - house["clock"]["monotonic_at_0"],
                        "snapshot": snapshot,
                        "kept_for_the_next_build": {
                            "object_history": held.get(DATA_OBJECT_HISTORY),
                            "beacon_last_addresses": held.get(DATA_BEACON_LAST_MACS),
                            "find_my_links": held[SB._FINDMY].to_state(),
                            "name_links": held[SB._LABEL_LINKS].to_state(),
                            "saved_files": {name: {"saves": disk.saves, "saved": disk.saved} for name, disk in stores.items()},
                        },
                    }))
                    if builds is not None and len(records) >= builds:
                        break
    finally:
        loop.close()
        engine.database.close()
    return records


def lines(records: list[dict[str, Any]]) -> list[str]:
    """Each record as a line of `records.jsonl`."""
    return [line(record) for record in records]
