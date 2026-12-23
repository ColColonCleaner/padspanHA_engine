# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A plan's beacons each hold their own id (model_store.async_rederive_map_fracs, T0389).

The id took a key's first 12 characters, `ble:` and three address octets, the maker's part. Two devices from
one maker shared it: Washing Machine (ble:50:A4:5A:5A:5A:06) and Dryer (ble:50:A4:5A:5A:5A:05) both held
bk_ble:40:CA:63, and selecting one in Calibration → Beacon Tune selected both. The id now holds the whole
key, and a plan saved with the short ids heals at the next re-derive.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from padspan_engine.model_store import ModelStore

WASHER, DRYER = "ble:50:A4:5A:5A:5A:06", "ble:50:A4:5A:5A:5A:05"


def _model(pins):
    return SimpleNamespace(
        scanner_positions_m=lambda: {},
        rf_barriers_m=lambda: [],
        beacon_positions_m=lambda: pins,
        metres_to_map_frac=lambda x, y, mid: (x / 10, y / 10),
    )


def _run(model, plan):
    return asyncio.run(ModelStore.async_rederive_map_fracs(model, "m1", plan))


def test_two_beacons_from_one_maker_get_two_ids() -> None:
    plan = {"id": "m1", "beacons": []}
    _run(_model({WASHER: {"x_m": 1, "y_m": 1}, DRYER: {"x_m": 2, "y_m": 2}}), plan)
    ids = [b["id"] for b in plan["beacons"]]
    assert ids == [f"bk_{WASHER}", f"bk_{DRYER}"]


def test_a_plan_saved_with_one_id_twice_heals() -> None:
    plan = {"id": "m1", "beacons": [{"id": "bk_ble:40:CA:63", "key": WASHER, "x": 0.1, "y": 0.1},
                                    {"id": "bk_ble:40:CA:63", "key": DRYER, "x": 0.2, "y": 0.2}]}
    count = _run(_model({}), plan)
    ids = [b["id"] for b in plan["beacons"]]
    assert len(set(ids)) == 2 and ids[1] == f"bk_{DRYER}"
    assert count >= 1      # so _redraw_plan_pins saves the healed plan
