# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A pinned beacon's automatic points go with its pin, and a receiver's own pin is locked: the commands
fabric_beacon_remove, fabric_beacon_position_set and fabric_beacon_height_set in the engine (ws_fabric.py).

The first three cases came from the legacy file tests/test_unpin_auto_points.py, and the fourth from
tests/test_shared_beacons.py. A case here runs on the engine's database, with the real model store, fabric store and
calibration store that the engine's start makes (ws_fabric_commands.py). A legacy case gave a stand-in model store a
dict of pins: a case here pins each beacon with the model store's own writer, `async_set_beacon_position_m`, and puts
the calibration points into the real calibration store's data. The automatic backup is the engine's request to the
bridge, and a case answers it.

The legacy case of the shared beacons proved a pack of beacons apart through the snapshot builder, poll by poll, so
that the record of the shared id named one beacon as the heir of the id. The case here makes that record from its
saved form (beacon_identity.SharedBeacons), with made-up addresses, because no rule of the command reads how the
record was proven.
"""
from __future__ import annotations

import copy

from padspan_engine.beacon_identity import SharedBeacons
from padspan_engine.const import DATA_SHARED_BEACONS, DOMAIN
from padspan_engine.contract import messages
from padspan_engine.receiver_beacons import receiver_beacon_key

from tests.engine.ws_fabric_commands import (BEACON_HEIGHT, BEACON_REMOVE, BEACON_SET, backups, calibration, call,  # noqa: F401
                                             house, model, opened)


def _pt(i, label, device="", x=1.0):
    return {"id": f"cp{i}", "label": label, "device_id": device, "x_m": x, "y_m": 2.0, "floor_id": "main",
            "scanner_readings": [{"source": "a", "mean_rssi": -60.0}]}


_MINE = [_pt(1, "by hand", "keys"), _pt(2, "Kitchen walk", "tag7"), _pt(3, "[robot] r1 Kitchen (tag 0.1 m above the floor)", "rt")]


async def _unpin_house(engine) -> None:
    """The legacy fixture `house`: three points of the owner's own, the automatic points of four beacons, and two of
    those beacons pinned."""
    points = (_MINE + [_pt(10 + i, "[auto] Keys", "keys") for i in range(5)] + [_pt(20 + i, "[auto] [TV] Samsung", "tv") for i in range(4)]
              + [_pt(30 + i, "[auto] Bag", "bag") for i in range(3)])
    calibration(engine).data["points"] = copy.deepcopy(points)
    await model(engine).async_set_beacon_position_m("keys", 1.0, 2.0, "main", room="Bedroom")
    await model(engine).async_set_beacon_position_m("tv", 4.0, 2.0, "main", room="Living Room")


def _labels(engine):
    return sorted(p["label"] for p in calibration(engine).data["points"] if p["label"].startswith("[auto]"))


def _pins(engine) -> dict:
    return model(engine).beacon_positions_m()


def _asked(engine) -> list[tuple]:
    return [(b["note"], tuple(b["store_keys"])) for b in backups(engine)]


# ═══ tests/test_unpin_auto_points.py ═════════════════════════════════════════

async def test_unpinning_a_beacon_takes_its_automatic_points_with_it_after_a_backup(house):
    await _unpin_house(house)
    got = await call(house, BEACON_REMOVE, key="keys")
    assert got == {"ok": True, "auto_removed": 5} and "keys" not in _pins(house)
    assert _asked(house) == [("Before an unpinned beacon's automatic points were removed", ("padspan_ha.calibration",))]
    # Only PadSpan's own points of that beacon: the owner's own point with the same keys stays, and every other beacon's.
    assert [p for p in calibration(house).data["points"] if not p["label"].startswith("[auto]")] == _MINE
    assert _labels(house) == ["[auto] Bag"] * 3 + ["[auto] [TV] Samsung"] * 4
    # Not pinned: nothing of it is touched (the leftovers are the owner's press, below).
    assert await call(house, BEACON_REMOVE, key="bag") == {"ok": True, "auto_removed": 0}
    assert _labels(house).count("[auto] Bag") == 3 and len(backups(house)) == 1


async def test_no_backup_no_point_removed_and_the_pin_still_goes(house):
    await _unpin_house(house)
    house.bridge.handler = lambda kind, data: messages.Result(ok=False, error="no backup")
    got = await call(house, BEACON_REMOVE, key="keys")
    assert got == {"ok": True, "auto_removed": 0} and "keys" not in _pins(house)
    assert len(calibration(house).data["points"]) == 15


async def test_a_receivers_pin_is_locked_against_each_edit(house):
    # A receiver's pin follows its receiver alone (T0389): no unpin, no move and no height reaches it, and a pin
    # cannot be made one by its kind.
    await _unpin_house(house)
    rb = receiver_beacon_key("02:00:00:5A:5A:01")
    await model(house).async_set_beacon_position_m(rb, 3.0, 4.0, "main", kind="receiver_beacon")
    pin = copy.deepcopy(_pins(house)[rb])
    keys_pin = copy.deepcopy(_pins(house)["keys"])
    gone = await call(house, BEACON_REMOVE, key=rb)
    assert gone["error"] == "locked" and _pins(house)[rb] == pin and backups(house) == []
    moved = await call(house, BEACON_SET, key=rb, x_m=1.0, y_m=1.0)
    assert moved["error"] == "locked" and _pins(house)[rb] == pin
    high = await call(house, BEACON_HEIGHT, key=rb, z_m=2.0)
    assert high["error"] == "locked"
    made = await call(house, BEACON_SET, key="keys", x_m=1.0, y_m=1.0, kind="receiver_beacon")
    assert made["error"] == "locked" and _pins(house)["keys"] == keys_pin


# ═══ tests/test_shared_beacons.py ════════════════════════════════════════════

FACTORY = "e2c56db5-dffb-48d2-b060-d0f5a71096e0"        # a maker's default, shared by many beacons
PACK_ID = f"ibeacon:{FACTORY}:5:6"
A, B = "02:00:00:5A:5A:01", "02:00:00:5A:5A:02"


def _auto_points(device: str, n: int, start: int = 0) -> list[dict]:
    return [{"id": f"cp_{device[-5:]}_{i}", "label": "[auto] Keys", "device_id": device, "x_m": 1.0, "y_m": 2.0,
             "floor_id": "main", "collected_at": f"2026-12-01T00:{start + i:02d}:00+00:00",
             "scanner_readings": [{"source": "kit", "mean_rssi": -60.0}]} for i in range(n)]


async def test_unpinning_it_takes_those_points_too(house) -> None:
    """The pack's id was told apart, and the beacon A has what was made on the id: its pin, and the automatic points
    taken under the id while the pack was one object."""
    house.data[DOMAIN][DATA_SHARED_BEACONS] = SharedBeacons(
        {"ids": {PACK_ID: {"why": "proven", "since": 0.0, "macs": {A: 1.0, B: 1.0}, "heir": A, "lasted": ""}}})
    heir = f"{PACK_ID}:{A}"
    await model(house).async_set_beacon_position_m(heir, 1.0, 2.0, "main", room="Kitchen")
    calibration(house).data["points"] = _auto_points(PACK_ID, 5) + _auto_points("ble:gone", 3)
    calibration(house).data["points"] += _auto_points(heir, 2, start=55)
    assert (await call(house, BEACON_REMOVE, key=heir))["auto_removed"] == 7
    assert {p["device_id"] for p in calibration(house).data["points"]} == {"ble:gone"}
