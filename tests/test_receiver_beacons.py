"""Receivers as pinned beacons (receiver_beacons.py). Each placed receiver that sends the receiver iBeacon
becomes a pin at its own position. The beacon's major holds 0x0100 plus the receiver's third address octet
from the end, and its minor the last two octets."""

from __future__ import annotations

import importlib.util
import sys

from tests.product_source import module_file

_PATH = module_file("receiver_beacons.py")
_spec = importlib.util.spec_from_file_location("receiver_beacons", _PATH)
RB = importlib.util.module_from_spec(_spec)
sys.modules["receiver_beacons"] = RB
_spec.loader.exec_module(RB)

UUID = "fde3b150-2f64-43ba-aee9-867f75ee4a6f"


def test_the_key_takes_the_major_and_the_minor_from_the_last_three_octets() -> None:
    assert RB.receiver_beacon_key("90:A9:5A:5A:5A:0B") == f"ibeacon:{UUID}:{0x015A}:23051"
    assert RB.receiver_beacon_key("90-a9-5a-5a-5a-0b") == f"ibeacon:{UUID}:{0x015A}:23051"


def test_two_kiosks_whose_addresses_end_in_the_same_two_octets_get_two_keys() -> None:
    # Kiosk1 and Kiosk8 (Projects T0389).
    one, two = RB.receiver_beacon_key("90:AA:5A:11:5A:0C"), RB.receiver_beacon_key("90:A9:5A:22:5A:0C")
    assert one != two and one.endswith(":23052") and two.endswith(":23052")


def test_a_source_that_is_no_address_has_no_key() -> None:
    assert RB.receiver_beacon_key("hci0") is None
    assert RB.receiver_beacon_key("") is None
    assert RB.receiver_beacon_key(None) is None


def test_each_placed_receiver_gets_a_pin_at_its_own_position() -> None:
    pos = {"90:A9:5A:5A:5A:0B": {"x_m": 1.5, "y_m": 2.0, "z_m": 1.2, "floor_id": "main"},
           "90:AA:5A:5A:5A:0E": {"x_m": 4.0, "y_m": 0.5, "floor_id": "basement"}}
    pins = RB.receiver_beacon_pins(pos, {}, room_of=lambda x, y, f: {"main": "Office"}.get(f, ""))
    a = pins[f"ibeacon:{UUID}:{0x015A}:23051"]
    assert (a["x_m"], a["y_m"], a["z_m"], a["floor_id"], a["room"]) == (1.5, 2.0, 1.2, "main", "Office")
    assert a["kind"] == "receiver_beacon" and a["receiver"] == "90:A9:5A:5A:5A:0B"
    b = pins[f"ibeacon:{UUID}:{0x015A}:{0x5A0E}"]
    assert b["room"] == "" and "z_m" not in b


def test_a_pin_that_the_owner_set_wins() -> None:
    pos = {"90:A9:5A:5A:5A:0B": {"x_m": 1.5, "y_m": 2.0, "floor_id": "main"}}
    key = f"ibeacon:{UUID}:{0x015A}:23051"
    assert RB.receiver_beacon_pins(pos, {key: {"x_m": 9, "y_m": 9}}) == {}


def test_two_receivers_with_one_key_get_no_pin() -> None:
    pos = {"AA:AA:AA:5A:5A:11": {"x_m": 1, "y_m": 1, "floor_id": "main"},
           "93:AC:5A:5A:5A:11": {"x_m": 5, "y_m": 5, "floor_id": "main"},
           "CC:CC:CC:CC:00:01": {"x_m": 2, "y_m": 2, "floor_id": "main"}}
    pins = RB.receiver_beacon_pins(pos, {})
    assert list(pins) == [f"ibeacon:{UUID}:{0x01CC}:1"]


def test_a_receiver_with_no_position_gets_no_pin() -> None:
    pos = {"90:A9:5A:5A:5A:0B": {"x_m": None, "y_m": 2.0, "floor_id": "main"}, "x": "not a dict"}
    assert RB.receiver_beacon_pins(pos, {}) == {}


def test_a_room_lookup_that_fails_leaves_the_pin_without_a_room() -> None:
    def boom(x, y, f):
        raise KeyError("no geometry")
    pos = {"90:A9:5A:5A:5A:0B": {"x_m": 1.5, "y_m": 2.0, "floor_id": "main"}}
    assert RB.receiver_beacon_pins(pos, {}, room_of=boom)[f"ibeacon:{UUID}:{0x015A}:23051"]["room"] == ""


def test_the_advertising_data_is_the_ibeacon_that_the_key_names() -> None:
    adv = RB.receiver_beacon_adv_data("90:A9:5A:5A:5A:0B")
    assert adv.hex() == "1aff4c000215fde3b1502f6443baaee9867f75ee4a6f015a5a0bc5"


# ── Stored and locked (T0389): each receiver's beacon is a stored pin that follows its receiver ──

_KIOSK = "90:A9:5A:5A:5A:0B"
_KEY = f"ibeacon:{UUID}:{0x015A}:23051"
_ROOM = (lambda x, y, f: "Office" if x < 3 else "Hall")


def test_a_placed_receiver_gets_a_stored_pin_then_nothing_while_it_stays() -> None:
    pos = {_KIOSK: {"x_m": 1.5, "y_m": 2.0, "floor_id": "main"}}
    changed, gone = RB.receiver_pin_changes(pos, {}, True, _ROOM)
    assert gone == [] and changed[_KEY]["kind"] == RB.RECEIVER_PIN_KIND and changed[_KEY]["room"] == "Office"
    assert RB.receiver_pin_changes(pos, {_KEY: changed[_KEY]}, True, _ROOM) == ({}, []), "no difference: no write"


def test_the_pin_follows_its_receiver_and_its_room() -> None:
    stored = RB.receiver_pin_changes({_KIOSK: {"x_m": 1.5, "y_m": 2.0, "floor_id": "main"}}, {}, True, _ROOM)[0]
    changed, gone = RB.receiver_pin_changes({_KIOSK: {"x_m": 4.0, "y_m": 2.0, "floor_id": "main"}}, stored, True, _ROOM)
    assert gone == [] and (changed[_KEY]["x_m"], changed[_KEY]["room"]) == (4.0, "Hall")


def test_a_gone_receiver_or_the_setting_off_removes_only_receiver_pins() -> None:
    owner = {"keys": {"x_m": 1.0, "y_m": 1.0, "floor_id": "main", "kind": "ble"}}
    stored = {**owner, **RB.receiver_pin_changes({_KIOSK: {"x_m": 1.5, "y_m": 2.0, "floor_id": "main"}}, owner, True)[0]}
    assert RB.receiver_pin_changes({}, stored, True) == ({}, [_KEY]), "the receiver is no longer placed"
    assert RB.receiver_pin_changes({_KIOSK: {"x_m": 1.5, "y_m": 2.0, "floor_id": "main"}}, stored, False) == ({}, [_KEY])


def test_a_pin_the_owner_set_for_the_key_stays_the_owners() -> None:
    owner = {_KEY: {"x_m": 9.0, "y_m": 9.0, "floor_id": "main", "kind": ""}}
    assert RB.receiver_pin_changes({_KIOSK: {"x_m": 1.5, "y_m": 2.0, "floor_id": "main"}}, owner, True) == ({}, [])
    assert not RB.is_receiver_pin(owner[_KEY]) and RB.is_receiver_pin({"kind": "receiver_beacon"})
