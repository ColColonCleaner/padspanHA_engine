"""A slow cycle does not stall Home Assistant, and never runs twice at once (#91).

The case of the legacy file tests/test_slow_cycle.py that uses the walk simulator: the snapshot build hands the
event loop back between its parts. The legacy case built on the house of the legacy harness tests/golden_snapshot.py.
Here the house is that harness's house as the reference set `snapshot_builds` holds it, made by
reference/build_replay.py, and one receiver hears one device through the engine form of the simulator's bridge.
"""

from __future__ import annotations

import asyncio
import json
from contextlib import ExitStack
from types import SimpleNamespace as NS
from unittest.mock import patch

from padspan_engine import bluetooth_live as _bl
from padspan_engine import snapshot_builder as SB
from padspan_engine.ingest import Ingest
from padspan_engine.private_ble_resolver import PrivateBLEResolver
from tests.engine import room_speed_sim as sim
from tests.engine.reference import build_replay
from tests.legacy_worktree import needs_legacy_worktree

# The legacy harness's kitchen proxy: its source and what Home Assistant's scanner list says of it.
KITCHEN = "AA:00:00:00:00:01"
KITCHEN_PROXY = {"source": KITCHEN, "name": "Kitchen Proxy", "connectable": False, "scanning": True, "scan_mode": "active",
                 "requested_scan_mode": "active", "adapter": None, "class_name": "ESPHomeScanner", "esphome_version": None}


@needs_legacy_worktree
def test_the_snapshot_build_hands_the_event_loop_back_between_its_parts(reference_set, tmp_path) -> None:
    clock = sim.Clock()
    scanners = {KITCHEN: NS(source=KITCHEN, discovered_devices_and_advertisement_data={}, discovered_device_timestamps={})}
    manager = sim.FakeManager(list(scanners.values()))
    house = json.loads((reference_set("snapshot_builds") / "inputs.json").read_text(encoding="utf-8"))
    engine, _stores = build_replay.make_house(house, tmp_path)
    ingest = Ingest(_bl.BluetoothLive(engine))
    bridge = sim.Bridge(ingest, clock, manager)
    resolver = PrivateBLEResolver(engine)

    async def _resolver(_engine):
        return resolver

    async def _run() -> int:
        turns = [0]
        stop = asyncio.Event()

        async def _other():
            while not stop.is_set():
                turns[0] += 1
                await asyncio.sleep(0)

        other = asyncio.create_task(_other())
        await asyncio.sleep(0)
        turns[0] = 0
        await SB._build_live_snapshot(engine)
        n = turns[0]
        stop.set()
        await other
        return n

    with ExitStack() as patches:
        patches.enter_context(patch.object(_bl, "time", _bl.BridgeClock()))
        patches.enter_context(patch.object(SB, "time", clock))
        patches.enter_context(patch.object(SB.dt_util, "utcnow", clock.now))
        patches.enter_context(patch.object(SB, "get_bluetooth_live", lambda _engine: ingest.live))
        patches.enter_context(patch.object(SB, "_get_ble_resolver", _resolver))
        patches.enter_context(patch("time.time", clock.time))
        # One advert of a doorbell at 1s, heard by the kitchen proxy: in its own list and through the callback.
        clock.t = 1.0
        scanners[KITCHEN].discovered_devices_and_advertisement_data["C4:00:00:00:00:E1"] = (
            NS(address="C4:00:00:00:00:E1", name="Doorbell", details={}),
            NS(rssi=-50, local_name="Doorbell", tx_power=None, service_uuids=[], service_data={}, manufacturer_data={}))
        scanners[KITCHEN].discovered_device_timestamps["C4:00:00:00:00:E1"] = clock.monotonic()
        bridge.callback("C4:00:00:00:00:E1", KITCHEN, -50, clock.monotonic(), sim.callback_content("Doorbell", None, {}, {}, [], False))
        clock.t = 2.0
        bridge.receivers({"receivers": [KITCHEN_PROXY], "callbacks": False, "per_address": False})
        bridge.read_lists()
        loop = asyncio.new_event_loop()
        engine.bound_loop = loop
        try:
            turns = loop.run_until_complete(_run())
        finally:
            loop.close()
            engine.database.close()
    # After the radios, Home Assistant's registries, the merges and the object
    # list: four turns at least for anything else waiting on the loop.
    assert turns >= 4, turns
