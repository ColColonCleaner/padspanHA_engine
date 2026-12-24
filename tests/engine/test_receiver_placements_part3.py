# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A receiver's own beacon is never a beacon placed on a plan (receiver_beacons.is_receiver_placement, T0389).

Since the receivers' own beacons became stored pins of kind receiver_beacon, a plan's re-derive drew each one onto
the plan as an ordinary placed beacon, and Calibration listed them with Relocate and Unplace. The owner, with a
screenshot of Calibration: "The receiver beacons are still visible and listed." The re-derive now drops such a
placement and adds none, a plan save keeps none, and each start removes those already stored."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from padspan_engine.receiver_beacons import RECEIVER_PIN_KIND, is_receiver_placement

RX_KEY = "ibeacon:fde3b150-2f64-43ba-aee9-867f75ee4a6f:346:23056"
TAG = "ble:50:A4:5A:5A:5A:06"


def test_a_plan_save_keeps_no_receiver_beacon(tmp_path) -> None:
    from padspan_engine.maps_store import MapsStore
    store = MapsStore.__new__(MapsStore)
    saved: list = []
    store.data = {"maps": [{"id": "m1", "beacons": []}]}
    store.store = SimpleNamespace(async_save=lambda d: _done(saved.append(d)))
    asyncio.run(store.async_update_map("m1", beacons=[{"key": RX_KEY, "kind": RECEIVER_PIN_KIND, "x": 0.1, "y": 0.1},
                                                      {"key": TAG, "kind": "ble", "x": 0.2, "y": 0.2}]))
    assert [b["key"] for b in store.data["maps"][0]["beacons"]] == [TAG]


def test_each_start_removes_the_stored_ones() -> None:
    from padspan_engine.maps_store import MapsStore
    store = MapsStore.__new__(MapsStore)
    store.data = {"maps": [{"id": "m1", "beacons": [{"key": RX_KEY, "kind": RECEIVER_PIN_KIND}, {"key": TAG, "kind": "ble"}]}]}
    store.store = SimpleNamespace(async_save=lambda d: _done(None))
    assert asyncio.run(store.async_remove_beacons(is_receiver_placement)) == 1
    assert [b["key"] for b in store.data["maps"][0]["beacons"]] == [TAG]


async def _noop() -> None:
    return None


def _done(_value):
    return _noop()
