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

from custom_components.padspan_ha.model_store import ModelStore
from custom_components.padspan_ha.receiver_beacons import RECEIVER_PIN_KIND, is_receiver_placement

RX_KEY = "ibeacon:fde3b150-2f64-43ba-aee9-867f75ee4a6f:346:23056"
TAG = "ble:50:A4:5A:5A:5A:06"


def _model(pins):
    return SimpleNamespace(scanner_positions_m=lambda: {}, rf_barriers_m=lambda: [], beacon_positions_m=lambda: pins,
                           metres_to_map_frac=lambda x, y, mid: (x / 10, y / 10))


def test_the_poll_calls_the_cleanup_once() -> None:
    src = (__import__("pathlib").Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha"
           / "presence_coordinator.py").read_text(encoding="utf-8")
    assert "async_remove_beacons(is_receiver_placement)" in src and "_rx_placements_cleared = True" in src


async def _noop() -> None:
    return None


def _done(_value):
    return _noop()
