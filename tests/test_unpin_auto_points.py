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
from unittest.mock import AsyncMock

import pytest

from custom_components.padspan_ha import ws_calibration, ws_fabric
from custom_components.padspan_ha.calibration_store import CalibrationStore
from custom_components.padspan_ha.const import DATA_CALIBRATION, DATA_MODEL, DOMAIN


def _pt(i, label, device="", x=1.0):
    return {"id": f"cp{i}", "label": label, "device_id": device, "x_m": x, "y_m": 2.0, "floor_id": "main",
            "scanner_readings": [{"source": "a", "mean_rssi": -60.0}]}


class _Conn:
    def __init__(self):
        self.result = self.error = None

    def send_result(self, _id, r):
        self.result = r

    def send_error(self, _id, code, text):
        self.error = (code, text)


@pytest.fixture
def house(monkeypatch):
    mine = [_pt(1, "by hand", "keys"), _pt(2, "Kitchen walk", "tag7"), _pt(3, "[robot] r1 Kitchen (tag 0.1 m above the floor)", "rt")]
    points = (mine + [_pt(10 + i, "[auto] Keys", "keys") for i in range(5)] + [_pt(20 + i, "[auto] [TV] Samsung", "tv") for i in range(4)]
              + [_pt(30 + i, "[auto] Bag", "bag") for i in range(3)])
    cal = CalibrationStore.__new__(CalibrationStore)
    cal.data, cal.store = {"points": list(points), "model": {}}, SimpleNamespace(async_save=AsyncMock())
    pins = {"keys": {"room": "Bedroom"}, "tv": {"room": "Living Room"}}

    async def _unpin(key):
        pins.pop(key, None)
    mdl = SimpleNamespace(beacon_positions_m=lambda: dict(pins), async_remove_beacon_position_m=_unpin)
    hass = SimpleNamespace(data={DOMAIN: {DATA_CALIBRATION: cal, DATA_MODEL: mdl}})
    backups: list = []

    async def _backup(h, note, keys, **kw):
        backups.append((note, tuple(keys)))
        return "bk_1" if house_ok["backup"] else None
    house_ok = {"backup": True}
    monkeypatch.setattr(ws_fabric, "_auto_backup", _backup)
    monkeypatch.setattr(ws_calibration, "_auto_backup", _backup)

    async def _store(h):
        return cal
    monkeypatch.setattr(ws_calibration, "_get_cal_store", _store)
    return SimpleNamespace(hass=hass, cal=cal, pins=pins, mine=mine, backups=backups, ok=house_ok)


async def _ws(handler, h, **msg):
    conn = _Conn()
    await handler.__wrapped__(h.hass, conn, {"id": 1, **msg}) if hasattr(handler, "__wrapped__") else await handler(h.hass, conn, {"id": 1, **msg})
    return conn


def _labels(h):
    return sorted(p["label"] for p in h.cal.data["points"] if p["label"].startswith("[auto]"))


async def test_unpinning_a_beacon_takes_its_automatic_points_with_it_after_a_backup(house):
    got = await _ws(ws_fabric.ws_fabric_beacon_remove, house, key="keys")
    assert got.result == {"ok": True, "auto_removed": 5} and "keys" not in house.pins
    assert house.backups == [("Before an unpinned beacon's automatic points were removed", ("padspan_ha.calibration",))]
    # Only PadSpan's own points of that beacon: the owner's own point with the same keys stays, and every other beacon's.
    assert [p for p in house.cal.data["points"] if not p["label"].startswith("[auto]")] == house.mine
    assert _labels(house) == ["[auto] Bag"] * 3 + ["[auto] [TV] Samsung"] * 4
    # Not pinned: nothing of it is touched (the leftovers are the owner's press, below).
    assert (await _ws(ws_fabric.ws_fabric_beacon_remove, house, key="bag")).result == {"ok": True, "auto_removed": 0}
    assert _labels(house).count("[auto] Bag") == 3 and len(house.backups) == 1


async def test_no_backup_no_point_removed_and_the_pin_still_goes(house):
    house.ok["backup"] = False
    got = await _ws(ws_fabric.ws_fabric_beacon_remove, house, key="keys")
    assert got.result == {"ok": True, "auto_removed": 0} and "keys" not in house.pins and len(house.cal.data["points"]) == 15


async def test_the_leftovers_of_beacons_unpinned_before_go_by_one_press(house):
    seen = (await _ws(ws_calibration.ws_calibration_get, house)).result
    assert seen["unpinned_auto"] == {"beacons": 1, "points": 3} and len(seen["points"]) == 15      # shown, nothing removed
    house.ok["backup"] = False
    refused = await _ws(ws_calibration.ws_calibration_unpinned_auto_remove, house)
    assert refused.error[0] == "backup_failed" and len(house.cal.data["points"]) == 15
    house.ok["backup"] = True
    done = (await _ws(ws_calibration.ws_calibration_unpinned_auto_remove, house)).result
    assert done == {"ok": True, "removed": 3, "unpinned_auto": {"beacons": 0, "points": 0}}
    # The pinned beacons' points stay, whatever they are called, and so do the owner's and the robot's.
    assert _labels(house) == ["[auto] Keys"] * 5 + ["[auto] [TV] Samsung"] * 4
    assert [p for p in house.cal.data["points"] if not p["label"].startswith("[auto]")] == house.mine
    again = (await _ws(ws_calibration.ws_calibration_unpinned_auto_remove, house)).result
    assert again["removed"] == 0 and len(house.backups) == 2                                         # nothing to do: no backup made


async def test_pins_that_cannot_be_read_remove_nothing(house):
    """An unreadable pin list is not an empty one: nothing is offered and the press is refused, or every pinned
    beacon's points would go."""
    def _broken():
        raise RuntimeError("pins unreadable")
    house.hass.data[DOMAIN][DATA_MODEL].beacon_positions_m = _broken
    seen = (await _ws(ws_calibration.ws_calibration_get, house)).result
    assert seen["unpinned_auto"] == {"beacons": 0, "points": 0}
    refused = await _ws(ws_calibration.ws_calibration_unpinned_auto_remove, house)
    assert refused.error[0] == "no_model" and len(house.cal.data["points"]) == 15 and not house.backups


async def test_a_receivers_own_beacon_is_pinned_at_its_receiver_not_left_over(house):
    """With Receiver beacons on, each placed receiver's own beacon is a stored pin at the receiver, and the poll takes
    its automatic points (model_store.async_sync_receiver_beacon_pins). Before it was stored, the Model tab read its
    points as left by an unpinned beacon, and its one press removed them (T0389, the owner's house: 9 kiosks, 234
    points). They count as pinned while the pin is stored, and as left over once the sync removes it."""
    from custom_components.padspan_ha.receiver_beacons import receiver_beacon_key
    rb = receiver_beacon_key("10:A0:5A:5A:5A:01")
    house.cal.data["points"] += [_pt(40 + i, "[auto] Kiosk - Master Bathroom", rb) for i in range(4)]
    house.pins[rb] = {"x_m": 3.0, "y_m": 4.0, "floor_id": "main", "kind": "receiver_beacon", "receiver": "10:A0:5A:5A:5A:01"}
    seen = (await _ws(ws_calibration.ws_calibration_get, house)).result
    assert seen["unpinned_auto"] == {"beacons": 1, "points": 3}, "only the bag's points: the kiosk's beacon is pinned"
    done = (await _ws(ws_calibration.ws_calibration_unpinned_auto_remove, house)).result
    assert done["removed"] == 3 and sum(p["device_id"] == rb for p in house.cal.data["points"]) == 4
    house.pins.pop(rb)
    seen = (await _ws(ws_calibration.ws_calibration_get, house)).result
    assert seen["unpinned_auto"] == {"beacons": 1, "points": 4}, "no pin stored now: they are left over"


async def test_a_receivers_pin_is_locked_against_each_edit(house):
    # A receiver's pin follows its receiver alone (T0389): no unpin, no move and no height reaches it, and a pin
    # cannot be made one by its kind.
    from custom_components.padspan_ha.receiver_beacons import receiver_beacon_key
    rb = receiver_beacon_key("10:A0:5A:5A:5A:01")
    pin = {"x_m": 3.0, "y_m": 4.0, "floor_id": "main", "kind": "receiver_beacon", "receiver": "10:A0:5A:5A:5A:01"}
    house.pins[rb] = dict(pin)
    gone = await _ws(ws_fabric.ws_fabric_beacon_remove, house, key=rb)
    assert gone.error[0] == "locked" and house.pins[rb] == pin and house.backups == []
    moved = await _ws(ws_fabric.ws_fabric_beacon_position_set, house, key=rb, x_m=1.0, y_m=1.0)
    assert moved.error[0] == "locked" and house.pins[rb] == pin
    high = await _ws(ws_fabric.ws_fabric_beacon_height_set, house, key=rb, z_m=2.0)
    assert high.error[0] == "locked"
    made = await _ws(ws_fabric.ws_fabric_beacon_position_set, house, key="keys", x_m=1.0, y_m=1.0, kind="receiver_beacon")
    assert made.error[0] == "locked" and house.pins["keys"] == {"room": "Bedroom"}


def test_the_panel_gets_no_receiver_pin(monkeypatch):
    """Nothing on a receiver's pin is the owner's to edit, so the model reply that every view reads leaves it out
    (T0389), as the live snapshot sets the receiver beacons aside. Run (websocket.ws_model_get), where this test read
    two lines of it as text before."""
    from unittest.mock import MagicMock
    from homeassistant.helpers import area_registry
    from custom_components.padspan_ha import websocket as WS
    from custom_components.padspan_ha.const import DATA_MODEL, DOMAIN
    from tests.test_house3d_store import _run
    monkeypatch.setattr(area_registry, "async_get", lambda h: SimpleNamespace(async_list_areas=lambda: []))
    rb = "ibeacon:fde3b150-2f64-43ba-aee9-867f75ee4a6f:346:23056"
    mdl = MagicMock()
    mdl.floors.return_value, mdl.room_meta.return_value, mdl.data = [], {}, {}
    mdl.beacon_positions_m.return_value = {
        rb: {"x_m": 3.0, "y_m": 4.0, "floor_id": "main", "kind": "receiver_beacon"},
        "ble:KEYS": {"x_m": 1.0, "y_m": 1.0, "floor_id": "main", "kind": "ble"}}
    h = MagicMock()
    h.data = {DOMAIN: {DATA_MODEL: mdl}}
    conn = MagicMock()
    _run(WS.ws_model_get(h, conn, {"id": 1, "type": "padspan_ha/model_get"}))
    reply = conn.send_result.call_args[0][1]
    assert set(reply["beacon_positions_m"]) == {"ble:KEYS"}, sorted(reply["beacon_positions_m"])
