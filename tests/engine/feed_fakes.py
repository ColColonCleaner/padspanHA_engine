# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A real engine feed for the tests that came from the legacy suite.

A legacy test of the Bluetooth feed made a `BluetoothLive` with a stand-in for
Home Assistant, put a fake of habluetooth's manager into `sys.modules`, and
ran on this machine's clocks. `live_feed` gives the same three things in the
engine's form, so such a test keeps its fakes and its assertions:

    the clocks     the feed's module reads the module `time`, so a test can patch `time.monotonic` as before
    the manager    the reseed reads the test's fake manager in place of the engine's copy of the receivers' lists
    the receivers  the receiver list that the input message `receivers` gives the engine
"""
from __future__ import annotations

import time
from types import SimpleNamespace
from typing import Any, Iterable


def live_feed(monkeypatch, manager: Any = None, receivers: Iterable[Any] = (), settings: dict[str, Any] | None = None):
    """The feed's module and a BluetoothLive of it."""
    from padspan_engine import bluetooth_live as BL
    from padspan_engine.const import DATA_SETTINGS, DOMAIN

    monkeypatch.setattr(BL, "time", time)
    counts: dict[str, int] = {}

    def bump(event: str, n: int = 1) -> None:
        counts[event] = counts.get(event, 0) + n

    data = {DOMAIN: {DATA_SETTINGS: SimpleNamespace(data=dict(settings))} if settings is not None else {}}
    bl = BL.BluetoothLive(SimpleNamespace(data=data, counts=counts, bump=bump))
    if manager is not None:
        bl.lists = manager
    bl.receivers = list(receivers)
    return BL, bl
