# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A pinned beacon's automatic points go with its pin.

The owner's house, 2026-12-11: 513 of its 690 calibration points were automatic points of keys, a phone, a toiletry
bag and two cars, each pinned once (most by a save nobody meant as a pin, before 0.38.278) and unpinned weeks before.
Nothing took them out, so every estimate went on believing a spot those things had long left. Unpinning a beacon now
removes its automatic points after a backup, and the ones left by beacons unpinned before are removed by one press on
Calibration's Model tab. PadSpan never guesses which beacon is where it was pinned, and nothing changes in a house by
itself (the owner, 2026-12-12: "Don't screw up peoples houses!").
"""

from __future__ import annotations

from types import SimpleNamespace


async def test_the_sync_stores_each_receiver_pin_once_and_keeps_it_at_its_receiver():
    # model_store.async_sync_receiver_beacon_pins (T0389): one fabric write for each difference, none while nothing
    # changed, and every receiver pin removed when the setting goes off.
    from padspan_engine.model_store import ModelStore
    from padspan_engine.receiver_beacons import receiver_beacon_key
    kiosk = "10:A0:5A:5A:5A:01"
    rb = receiver_beacon_key(kiosk)
    scanners = {kiosk: {"x_m": 3.0, "y_m": 4.0, "floor_id": "main"}}
    stored = {"keys": {"x_m": 1.0, "y_m": 1.0, "floor_id": "main", "kind": "ble"}}
    writes = []

    async def _update(**kw):
        writes.append(kw)
        stored.update(kw.get("set_beacons") or {})
        for k in kw.get("remove_beacons") or []:
            stored.pop(k, None)
    mdl = SimpleNamespace(fabric=SimpleNamespace(async_spatial_update=_update), scanner_positions_m=lambda: scanners,
                          beacon_positions_m=lambda: dict(stored), beacon_room_from_geometry=lambda x, y, f: "Office")
    sync = ModelStore.async_sync_receiver_beacon_pins
    assert await sync(mdl, True) == 1 and stored[rb]["kind"] == "receiver_beacon" and stored[rb]["room"] == "Office"
    assert await sync(mdl, True) == 0 and len(writes) == 1, "nothing changed: no write"
    scanners[kiosk]["x_m"] = 5.0
    assert await sync(mdl, True) == 1 and stored[rb]["x_m"] == 5.0, "the receiver moved: its pin follows"
    assert await sync(mdl, False) == 1 and rb not in stored and "keys" in stored, "the setting off: only it goes"
    assert {w["op"] for w in writes} == {"receiver_beacon_sync"}
