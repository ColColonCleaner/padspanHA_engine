# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Removing a receiver removes its saved position too.

fabric_scanner_remove removed only the receiver's metadata ("scanners"), so its
placed position stayed in the fabric, and the Mapping page kept drawing a
receiver that had been turned off or taken away (T0389 in the fork's notes).
"""

from __future__ import annotations

import asyncio

from padspan_engine.model_store import ModelStore


class _Store:
    def __init__(self) -> None:
        self.saves = 0

    async def async_save(self, data) -> None:
        self.saves += 1


class _Fabric:
    def __init__(self, positions: dict) -> None:
        self.positions = positions
        self.calls: list[dict] = []

    def scanner_positions_m(self) -> dict:
        return dict(self.positions)

    async def async_spatial_update(self, **kw) -> dict:
        self.calls.append(kw)
        for src in kw.get("remove_scanners") or []:
            self.positions.pop(src, None)
        return {}


def _model(positions: dict) -> ModelStore:
    mdl = object.__new__(ModelStore)
    mdl.data = {"scanners": {"AA:BB:CC:DD:EE:01": {"name": "Old Shelly"}}}
    mdl.store = _Store()
    mdl.fabric = _Fabric(positions)
    return mdl


def test_removing_a_receiver_removes_its_placed_position() -> None:
    mdl = _model({"AA:BB:CC:DD:EE:01": {"x_m": 1.0, "y_m": 2.0, "floor_id": "main"},
                  "AA:BB:CC:DD:EE:02": {"x_m": 3.0, "y_m": 4.0, "floor_id": "main"}})
    asyncio.run(mdl.async_remove_scanner("AA:BB:CC:DD:EE:01"))
    assert "AA:BB:CC:DD:EE:01" not in mdl.data["scanners"]
    assert "AA:BB:CC:DD:EE:01" not in mdl.fabric.positions
    assert "AA:BB:CC:DD:EE:02" in mdl.fabric.positions


def test_removing_an_unplaced_receiver_leaves_the_fabric_alone() -> None:
    mdl = _model({"AA:BB:CC:DD:EE:02": {"x_m": 3.0, "y_m": 4.0, "floor_id": "main"}})
    asyncio.run(mdl.async_remove_scanner("AA:BB:CC:DD:EE:01"))
    assert mdl.fabric.calls == []
    assert "AA:BB:CC:DD:EE:01" not in mdl.data["scanners"]
