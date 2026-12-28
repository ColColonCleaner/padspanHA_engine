"""A slow cycle does not stall Home Assistant, and never runs twice at once (#91).

The case of the legacy file tests/test_slow_cycle.py that uses the snapshot harness: the snapshot build hands the
event loop back between its parts. The house, the receiver and the advert are those of the engine form of the
harness, tests/engine/golden_snapshot.py.
"""

from __future__ import annotations

import asyncio

from padspan_engine import bluetooth_live as _bl
from padspan_engine import snapshot_builder as SB
from tests.engine import golden_snapshot as gs
from tests.engine import room_speed_sim as sim


def test_the_snapshot_build_hands_the_event_loop_back_between_its_parts() -> None:
    clock = sim.Clock()
    scanners = {gs.KITCHEN: gs.ESPHomeScanner(gs.KITCHEN, "Kitchen Proxy", "active")}
    manager = sim.FakeManager(list(scanners.values()))
    engine, _stores = gs._house()
    bl_box: list = [None]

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

    loop = asyncio.new_event_loop()
    engine.bound_loop = loop
    try:
        with gs._pinned(clock, manager, list(scanners.values()), bl_box, [gs.PrivateBLEResolver(engine)]):
            bl = bl_box[0] = _bl.BluetoothLive(engine)
            gs._hear(gs._h(1.0, "C4:00:00:00:00:E1", {gs.KITCHEN: -50}, name="Doorbell"), clock, scanners, bl)
            clock.t = 2.0
            turns = loop.run_until_complete(_run())
    finally:
        loop.close()
        engine.database.close()
    # After the radios, Home Assistant's registries, the merges and the object
    # list: four turns at least for anything else waiting on the loop.
    assert turns >= 4, turns
