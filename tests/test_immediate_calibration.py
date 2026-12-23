# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A map save carrying beacons must not write one-reading auto points.

inject_immediate_calibration saved each scanner's smoothed RSSI as a single
sample; async_add_point then kept one scanner and marked the point
undersampled — the exact auto point the AUTOCAL_HYGIENE migration deletes.
Restore-from-backup and the migration Revert both send beacons through
maps_update, so each one wrote a fresh bad point per live beacon.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.padspan_ha.const import DOMAIN, DATA_CALIBRATION, DATA_MODEL, DATA_SETTINGS
from custom_components.padspan_ha.presence_coordinator import PresenceCoordinator


def _coord():
    hass = MagicMock()
    cal = MagicMock()
    cal.async_add_point = AsyncMock()
    cal.async_prune_auto_points = AsyncMock()
    model = MagicMock()
    model.beacon_positions_m.return_value = {"ble:B1": {"x_m": 2.0, "y_m": 3.0, "room": "Kitchen"}}
    hass.data = {DOMAIN: {DATA_CALIBRATION: cal, DATA_MODEL: model,
                          DATA_SETTINGS: SimpleNamespace(data={"beacon_auto_calibrate": True})}}   # off: test_auto_points_ease.py
    coord = PresenceCoordinator(hass)
    return coord, cal


@pytest.mark.asyncio
async def test_the_report_counts_a_pin_room_kept_off_an_auto_point():
    """#149 from the field: autocal_pin_room_dropped, from both paths. A pin
    whose room the live object carries, or with no room, is not counted."""
    import time
    from custom_components.padspan_ha.telemetry import _DATA_COUNTERS
    buf = {"s1": [-60.0] * 3, "s2": [-70.0] * 3}
    for pin_room, want in (("Car Keys", 2), ("Kitchen", None), ("", None)):
        coord, cal = _coord()
        dom = coord.hass.data[DOMAIN]
        dom[DATA_SETTINGS] = SimpleNamespace(data={"telemetry_enabled": True, "beacon_auto_calibrate": True})
        coord.data = {"ble:B1": {"room": "Kitchen", "address": "B1"}}
        coord._beacon_autocal_buf = {"ble:B1": {k: list(v) for k, v in buf.items()}}
        pinned = {"ble:B1": {"room": pin_room, "x_m": 1.0, "y_m": 2.0, "floor_id": "f1"}}
        await coord._inject_beacon_calibration(time.monotonic() + 1e6, pinned, coord.data, {}, {})
        dom[DATA_MODEL].beacon_positions_m.return_value = {"ble:B1": {"x_m": 2.0, "y_m": 3.0, "room": pin_room}}
        coord._beacon_autocal_buf["ble:B1"] = {k: list(v) for k, v in buf.items()}
        assert await coord.inject_immediate_calibration([{"key": "ble:B1"}], "m1", "f1", {}) == 1
        assert cal.async_add_point.await_count == 2
        assert (dom.get(_DATA_COUNTERS) or {}).get("autocal_pin_room_dropped") == want, pin_room
