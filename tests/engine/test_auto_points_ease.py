# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Easing out the calibration points PadSpan takes by itself from pinned beacons (the owner, 2026-12-12: "see if you can
ease your way out of this, and fix it in the future", "Don't screw up peoples houses!").

A new house never starts taking them. A house that has them keeps every one, keeps taking them as before, and its owner
is told once, with a button to stop. Off means off, whatever else is on. A switch nobody pressed is never reported as
somebody's choice.
"""

from __future__ import annotations

import copy
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from padspan_engine.const import DATA_CALIBRATION, DATA_MODEL, DATA_SETTINGS, DOMAIN
from padspan_engine.presence_coordinator import PresenceCoordinator


# ── off means off ────────────────────────────────────────────────────────────

def _coord(**settings):
    hass, cal, model = MagicMock(), MagicMock(), MagicMock()
    cal.async_add_point = AsyncMock()
    model.beacon_positions_m.return_value = {"ble:B1": {"x_m": 2.0, "y_m": 3.0, "room": "Kitchen"}}
    hass.data = {DOMAIN: {DATA_CALIBRATION: cal, DATA_MODEL: model, DATA_SETTINGS: SimpleNamespace(data=settings)}}
    return PresenceCoordinator(hass), cal


BUF = {"s1": [-60.0] * 3, "s2": [-70.0] * 3}


@pytest.mark.parametrize("settings, taken", [
    ({"beacon_auto_calibrate": True}, 1),
    ({"beacon_auto_calibrate": True, "adaptive_learning_enabled": True}, 1),
    ({"beacon_auto_calibrate": False}, 0),
    ({"beacon_auto_calibrate": False, "adaptive_learning_enabled": True}, 0),
    ({"adaptive_learning_enabled": True}, 0),
    ({}, 0),
])
async def test_off_takes_none_with_adaptive_learning_on_or_off(settings, taken):
    pin = {"room": "Kitchen", "x_m": 1.0, "y_m": 2.0, "floor_id": "f1"}
    coord, cal = _coord(**settings)
    coord._beacon_autocal_buf = {"ble:B1": copy.deepcopy(BUF)}
    await coord._inject_beacon_calibration(time.monotonic() + 1e6, {"ble:B1": pin}, {"ble:B1": {"room": "Kitchen", "address": "B1"}}, {}, {})
    assert cal.async_add_point.await_count == taken
    # A map save (a restore, a revert) takes none either, from what was gathered before the press.
    coord, cal = _coord(**settings)
    coord._beacon_autocal_buf = {"ble:B1": copy.deepcopy(BUF)}
    assert await coord.inject_immediate_calibration([{"key": "ble:B1"}], "m1", "f1", {}) == taken
    assert cal.async_add_point.await_count == taken


async def test_readings_gathered_before_the_press_are_dropped():
    coord, _cal = _coord(beacon_auto_calibrate=False)
    coord._beacon_autocal_buf = {"ble:B1": copy.deepcopy(BUF)}
    await coord._inject_beacon_calibration(time.monotonic() + 1e6, {}, {}, {}, {})
    assert coord._beacon_autocal_buf == {}
