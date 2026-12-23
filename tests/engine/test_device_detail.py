# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""One name, maker and type for each device, what it is, and the limits on reading it.

Byte strings marked "house" are as heard at a real house on 2026-11-02, with key
bytes cut. See tests/js/device_lists.mjs for how the lists gather them.
"""

from __future__ import annotations

import json
import shutil

import pytest
from padspan_engine import device_detail as DD
_NODE = shutil.which("node")
ADDR = "4C:11:22:33:44:55"


def _hex(*body):
    return " ".join(f"0x{b:02X}" for b in body)


def _obj(**over):
    return {"key": f"ble:{ADDR}", "kind": "ble", "address": ADDR, "name": ADDR, **over}


def _name(**over):
    d = DD.describe(_obj(**over))
    return d["best_name"], d["name_source"]


# ── n7: the ladder ────────────────────────────────────────────────────────────

FULL = dict(user_label="My tag", private_ble_name="Alice's iPhone", device={"name": "HA thing", "manufacturer": "Acme"},
            name="CP27", company_name="Samsung", maker_source="company_id")


@pytest.mark.parametrize("drop,want", [
    ((), ("My tag", "label")),
    (("user_label",), ("Alice's iPhone", "device")),
    (("user_label", "private_ble_name"), ("HA thing", "device")),
    (("user_label", "private_ble_name", "device"), ("CP27", "broadcast")),
])
def test_a_stronger_source_replaces_a_weaker(drop, want):
    assert _name(**{k: v for k, v in FULL.items() if k not in drop}) == want


def test_then_the_maker_then_unnamed_and_never_the_address():
    assert _name(company_name="Samsung", maker_source="company_id") == ("Samsung device", "maker")
    assert _name(maker_guess="Espressif") == ("Probably Espressif device", "maker")
    assert _name() == ("Unnamed device", "none")


def test_a_service_owner_is_never_called_the_maker():
    d = DD.describe(_obj(service_owner="Neurostim OAB"))
    assert (d["best_name"], d["name_source"]) == ("Uses a service from Neurostim OAB", "service")
    assert d["maker"] is None and d["service_owner"] == "Neurostim OAB"
    assert d["how_known"].startswith("Uses a service from Neurostim OAB. Other makers' devices")
    # A real maker comes first, and a "probably" comes after the owner.
    assert _name(service_owner="X", company_name="Feasycom", maker_source="address") == ("Feasycom device", "maker")
    assert _name(service_owner="X", maker_guess="Y") == ("Uses a service from X", "service")


@pytest.mark.parametrize("raw,want", [
    ("\x00", ("Unnamed device", "none")),                   # one house object's name
    (" \x00 ", ("Unnamed device", "none")),
    ("CP27-D1DB (9D:D1:DB)", ("CP27-D1DB", "broadcast")),   # PadSpan's own tail
    ("Proxy (AA:BB:CC:DD:EE:FF)", ("Proxy", "broadcast")),  # Home Assistant's
    ("aa:bb:cc:dd:ee:ff", ("Unnamed device", "none")),      # an address, not a name
    ("iBeacon e2c56db5", ("iBeacon e2c56db5", "beacon")),
    ("iBeacon 99a58376 (D2:68:50)", ("iBeacon 99a58376", "beacon")),
])
def test_what_isnt_a_real_name(raw, want):
    assert _name(name=raw) == want


def test_a_generated_name_saved_as_a_label_doesnt_beat_a_real_one():
    # house: user_label literally "iBeacon e2c56db5", as saved by an old version.
    assert _name(user_label="iBeacon e2c56db5", name="iBeacon e2c56db5") == ("iBeacon e2c56db5", "beacon")
    assert _name(user_label="iBeacon e2c56db5", name="CP27-BC88") == ("CP27-BC88", "broadcast")


def test_espresense_s_own_id_isnt_a_broadcast_name():
    i = "apple:1005:9-26"
    assert _name(name=i, espresense_id=i)[1] == "none"


def test_an_ibeacon_s_name_field_holding_the_label_isnt_a_broadcast_name():
    assert DD.broadcast_name(_obj(kind="ibeacon", name="Bronco", user_label="Bronco")) == ""


def test_a_receiver_s_own_beacon_is_named_after_its_receiver():
    # The beacon a kiosk sends (receiver_beacons.py): named after its receiver, never "iBeacon fde3b150", and said to
    # be PadSpan's receiver beacon, from a sender that changes address. A user's own label still wins (T0389).
    rb = {"source": "10:A0:5A:5A:5A:01", "name": "Kiosk - Master Bathroom"}
    o = _obj(kind="ibeacon", name="Kiosk - Master Bathroom's own beacon", receiver_beacon_of=rb)
    assert _name(kind="ibeacon", name="iBeacon fde3b150", receiver_beacon_of=rb) == ("Kiosk - Master Bathroom's own beacon", "receiver")
    what, how, rotates = DD.what_it_is(o)
    assert what == "PadSpan receiver beacon" and "UUID" in how and rotates is True
    assert _name(kind="ibeacon", user_label="Bath kiosk tag", receiver_beacon_of=rb) == ("Bath kiosk tag", "label")


def test_padspan_s_own_ha_device_doesnt_read_back():
    own = {"device_id": "x", "name": "MaschineBOX", "manufacturer": "PadSpan HA", "model": "BLE Presence Tracker"}
    assert _name(device=own, name="CP27-BC88") == ("CP27-BC88", "broadcast")
    o = _obj(device=own)
    DD.apply_detail(o)
    assert o["device"] is None
    other = {"device_id": "y", "name": "Test Beacon Feasycom", "manufacturer": ""}
    o = _obj(device=other)
    DD.apply_detail(o)
    assert o["device"] == other and o["best_name"] == "Test Beacon Feasycom"


def test_apply_detail_only_adds_fields():
    """`name` stays: the same-name merge reads it. So does everything calibration reads."""
    before = _obj(name="EX90", rssi=-60, sources=[{"source": "s", "rssi": -60, "age_s": 1}], padspan_id="ps_1",
                  manufacturer_data={"76": _hex(0x10, 0x05, 1, 2, 3, 4, 5)}, company_name="Apple",
                  maker_source="company_id", device_type="Nearby Info", room="Hall", x_m=1.0, y_m=2.0)
    after = json.loads(json.dumps(before))
    DD.apply_detail(after)
    assert {k: after[k] for k in before} == before
    assert set(after) - set(before) <= {"best_name", "name_source", "what_it_is", "address_kind"}


# ── n8: what it is ────────────────────────────────────────────────────────────

APPLE = {
    # house, Find My status byte in the third place
    "airtag_separated": (_hex(0x12, 0x19, 0x10, *[0x11] * 25), "AirTag"),
    "airtag_near": (_hex(0x12, 0x02, 0x14, 0x03), "AirTag"),
    "accessory": (_hex(0x12, 0x02, 0x24, 0x01), "Find My accessory"),
    "apple_device": (_hex(0x12, 0x02, 0x00, 0x01), "Apple device"),
    "airpods_case": (_hex(0x12, 0x02, 0x2E, 0x02, 0x07, 0x11, 0x06, 0x39, *[0x22] * 15), "AirPods or Beats"),
    "airpods_open": (_hex(0x07, 0x19, 0x01, 0x14, 0x20, *[0x33] * 22), "AirPods or Beats"),
    "bits_3": (_hex(0x12, 0x02, 0x34, 0x01), "AirPods or Beats"),
    "nearby_info": (_hex(0x10, 0x05, 0x03, 0x18, 1, 2, 3), "Apple device"),
    "handoff_then_nearby": (_hex(0x0C, 0x0E, 0x00, *[0x44] * 13, 0x10, 0x06, 0x45, 0x1D, 1, 2, 3, 4), "Apple device"),
    "homekit": (_hex(0x06, 0x03, 1, 2, 3), "Apple Home accessory"),
    "ibeacon": (_hex(0x02, 0x15, *[0x55] * 21), "iBeacon"),
    "airplay": (_hex(0x09, 0x06, 1, 2, 3, 4, 5, 6, 0x16, 0x01, 0x02), None),
}


@pytest.mark.parametrize("case", APPLE)
def test_apple(case):
    payload, want = APPLE[case]
    assert DD.what_it_is(_obj(manufacturer_data={"76": payload}))[0] == want


def test_find_my_bits_stay_quiet_with_the_setting_off():
    p = {"76": APPLE["airtag_separated"][0]}
    assert DD.what_it_is(_obj(manufacturer_data=p), False)[0] == "Find My device"
    assert DD.what_it_is(_obj(manufacturer_data={"76": APPLE["airpods_open"][0]}), False)[0] == "AirPods or Beats"


@pytest.mark.parametrize("kind,want", [
    (1, "Xbox"), (6, "iPhone"), (7, "iPad"), (8, "Android device"), (9, "Windows PC"), (11, "Windows phone"),
    (12, "Linux computer"), (13, "Windows IoT device"), (14, "Surface Hub"), (15, "Windows laptop"), (16, "Windows tablet"),
])
def test_microsoft_cdp(kind, want):
    # MS-CDP: scenario 1, then version in the high 3 bits and type in the low 5.
    assert DD.what_it_is(_obj(manufacturer_data={"6": _hex(0x01, 0x20 | kind, 0x20, 0x00)}))[0] == want


def test_microsoft_house_bytes_and_other_scenarios():
    assert DD.what_it_is(_obj(manufacturer_data={"6": _hex(0x01, 0x09, 0x20)}))[0] == "Windows PC"  # house, 170 objects
    assert DD.what_it_is(_obj(manufacturer_data={"6": _hex(0x03, 0x00, 0x80)}))[0] is None          # Swift Pair
    assert DD.what_it_is(_obj(manufacturer_data={"6": _hex(0x01, 0x1F)}))[0] is None                # unknown type


SVC = "0000{}-0000-1000-8000-00805f9b34fb"


@pytest.mark.parametrize("data,uuids,want", [
    ({SVC.format("fe2c"): _hex(0xAA, 0xBB, 0xCC)}, [], "Fast Pair accessory"),
    ({SVC.format("feaa"): _hex(0x40, 1, 2)}, [], "Find Hub tag"),
    ({SVC.format("feaa"): _hex(0x41, 1, 2)}, [], "Find Hub tag"),
    ({SVC.format("feaa"): _hex(0x00, 1, 2)}, [], "Eddystone beacon"),
    ({SVC.format("feaa"): _hex(0x10, 1, 2)}, [], "Eddystone beacon"),
    ({SVC.format("feaa"): _hex(0x20, 1, 2)}, [], "Eddystone beacon"),
    ({SVC.format("feaa"): _hex(0x30, 1, 2)}, [], "Eddystone beacon"),
    ({SVC.format("feaa"): _hex(0x77, 1, 2)}, [], None),
    ({}, [SVC.format("feaa")], "Eddystone beacon"),
    ({SVC.format("fd5a"): _hex(0x14, 1, 2)}, [], "Samsung SmartTag"),
    ({SVC.format("fd5a"): _hex(0x40, 1, 2)}, [], None),
    ({SVC.format("feed"): _hex(0x02, 0x00, 1)}, [], "Tile"),
    ({}, [SVC.format("feed")], "Tile"),
    ({SVC.format("fe95"): _hex(0x30, 0x58, 0x5B, 0x05, 1)}, [], "Xiaomi Temperature/Humidity Sensor LYWSD03MMC"),
    ({SVC.format("fe95"): _hex(0x30, 0x58, 0xFB, 0x50, 1)}, [], "Linptech Human Presence Sensor ES3"),
    ({SVC.format("fe95"): _hex(0x30, 0x58, 0xFE, 0xFF, 1)}, [], "MiBeacon device"),
])
def test_services(data, uuids, want):
    assert DD.what_it_is(_obj(service_data=data, service_uuids=uuids))[0] == want


@pytest.mark.parametrize("over,want", [
    ({"name": "SBBT-002C"}, "Shelly BLU Button1"),
    ({"name": "SBDW-002C"}, "Shelly BLU Door/Window"),
    ({"manufacturer_data": {"2985": _hex(1, 2)}}, "Shelly device"),
    ({"name": "ShellyPlus1PM-AABB", "manufacturer_data": {"2985": _hex(1, 2)}}, "Shelly device"),
    ({"name": "SBXX-999", "manufacturer_data": {"2985": _hex(1, 2)}}, "Shelly BLU device"),
    ({"manufacturer_data": {"1177": _hex(5, 2)}}, "RuuviTag"),
    ({"manufacturer_data": {"1660": _hex(5, 2)}}, "Tile"),
    ({"name": "GVH5075_1A2B"}, "Govee H5075"),
    ({"name": "Govee_H5074_1A2B"}, "Govee H5074"),
    ({"name": "GV5121_ABCD"}, "Govee 5121"),
    ({"name": "Govern"}, None),
    ({"espresense_id": "tile:aabbccddeeff"}, "Tile"),
    ({"espresense_id": "smarttag:x"}, "Samsung SmartTag"),
    ({"espresense_id": "apple:findmy"}, "Find My device"),
    ({"espresense_id": "msft:cdp:0920"}, "Windows PC"),
    ({"espresense_id": "md:1234:5"}, None),
    ({"kind": "ibeacon", "manufacturer_data": {"17496": _hex(0x02, 0x15, 1)}}, "iBeacon"),
])
def test_the_rest(over, want):
    assert DD.what_it_is(_obj(**over))[0] == want


def test_a_cut_short_or_odd_payload_says_nothing_and_raises_nothing():
    for bad in ("", "0x12", "0x12 0x19", "0x07 0xFF 0x01", "zz", "0x10 0x05 0x01"):
        DD.describe(_obj(manufacturer_data={"76": bad, "6": bad}, service_data={SVC.format("fe95"): bad}))
    DD.describe(_obj(manufacturer_data={"76": b"\x12\x02\x10", 6: [1, 9]}))


def test_how_known_reads_as_the_plan_says():
    how = DD.describe(_obj(manufacturer_data={"76": APPLE["airtag_separated"][0]}, company_name="Apple", maker_source="company_id"))["how_known"]
    assert how == "Apple, from its company number. AirTag, from its Find My broadcast."
    assert DD.describe(_obj())["how_known"] == "Nothing in its broadcast says who made it or what it is."
    assert DD.describe(_obj(company_name="Espressif", maker_source="address"))["how_known"] == "Espressif, from its address."


# ── n12: the limits ───────────────────────────────────────────────────────────

def test_only_the_kind_is_read_never_what_someone_is_doing():
    """Change every state byte: locked, on a call, driving, earbuds in, lid open.
    What it says stays the same, and nothing else comes out of describe()."""
    fields = set()
    for state in range(256):
        nearby = DD.describe(_obj(manufacturer_data={"76": _hex(0x10, 0x05, state, state, 1, 2, 3)}))
        pairing = DD.describe(_obj(manufacturer_data={"76": _hex(0x07, 0x19, 0x01, 0x14, 0x20, *[state] * 22)}))
        assert nearby["what_it_is"] == "Apple device" and pairing["what_it_is"] == "AirPods or Beats"
        fields |= set(nearby) | set(pairing)
    assert fields == {"best_name", "name_source", "maker", "service_owner", "what_it_is", "how_known", "address_kind"}


NEARBY_ACTION = bytes([0x0F, 0x11, 0xC0, 0x08, 1, 2, 3, 0xAA, 0xAA, 0xAA, 0xBB, 0xBB, 0xBB, 0xCC, 0xCC, 0xCC, 0xDD, 0xDD, 0xDD])
AIRDROP = bytes([0x05, 0x12, *[0] * 8, 0x01, 0xAA, 0xAA, 0xBB, 0xBB, 0xCC, 0xCC, 0xDD, 0xDD, 0x00])
TETHER = bytes([0x0D, 0x04, 0xAA, 0xBB, 0xCC, 0xDD])


@pytest.mark.parametrize("block", [NEARBY_ACTION, AIRDROP, TETHER])
def test_hashes_of_a_person_s_identifiers_are_not_kept(block):
    out = DD.scrub_apple_block(block + bytes([0x10, 0x02, 0x77, 0x88]))
    assert len(out) == len(block) + 4 and out[:2] == block[:2]
    assert not {0xAA, 0xBB, 0xCC, 0xDD} & set(out), "the hash bytes are gone"
    assert out[-4:] == bytes([0x10, 0x02, 0x77, 0x88]), "the next record is left alone"


def test_nearby_action_keeps_its_type_for_the_merge_and_nothing_stored_changes_shape():
    out = DD.scrub_apple_block(NEARBY_ACTION)
    assert out[:4] == NEARBY_ACTION[:4], "D5 groups by type and length"
    for keep in (APPLE["airtag_separated"][0], APPLE["nearby_info"][0]):
        assert DD.scrub_apple_hex(keep) == keep


# ── n9: Fixed or Rotating ─────────────────────────────────────────────────────

@pytest.mark.parametrize("first,said,rotates,want", [
    ("F0", "public", False, "fixed"),
    ("4C", "public", False, "fixed"),   # looks rotating; the radio says otherwise
    ("4C", "random", False, "rotating"),
    ("1C", "random", False, "rotating"),
    ("C4", "random", False, "fixed"),   # static
    ("C4", "random", True, "rotating"),  # Find My's key: static-looking, rotates
    ("84", "random", False, None),       # reserved
    ("C4", None, False, None),           # no radio has said: no guess from the bits
])
def test_address_kind(first, said, rotates, want):
    o = _obj(address=f"{first}:11:22:33:44:55")
    if said:
        o["address_type"] = said
    assert DD.address_kind(o, rotates) == want


def test_address_kind_for_the_other_kinds():
    assert DD.address_kind({"kind": "private_ble"}) == "rotating"
    split = {"kind": "ibeacon", "address": "ibeacon:x", "all_addresses": ["48:87:2D:9D:D1:DB"], "address_type": "public"}
    assert DD.address_kind(split) == "fixed"
    many = {"kind": "ibeacon", "address": "ibeacon:x", "all_addresses": ["A", "B"], "address_type": "random"}
    assert DD.address_kind(many) is None


def test_a_find_my_broadcast_counts_as_rotating():
    o = _obj(address="D2:C9:36:D3:E6:1F", address_type="random", manufacturer_data={"76": APPLE["airtag_separated"][0]})
    assert DD.describe(o)["address_kind"] == "rotating"


# ── The lists and helpers, in node ────────────────────────────────────────────

@pytest.mark.skipif(_NODE is None, reason="node is not installed")
def test_padspan_own_device_never_takes_another_device_address() -> None:
    """From Home Assistant 2026.8 PadSpan's own device for a tracked address lists
    the same Bluetooth connection as the device it tracks (sensor.py). apply_detail
    drops PadSpan's own device, so if it took the address the object would read as
    its maker ("Woan Technology device"), not by its Home Assistant name."""
    switchbot = {"device_id": "a", "name": "Climate - Kitchen Island Front", "manufacturer": "SwitchBot", "model": "Meter"}
    own = {"device_id": "b", "name": "Climate - Kitchen Island Front", "manufacturer": "PadSpan HA", "model": ""}
    assert DD.takes_address(None, own)
    assert DD.takes_address(None, switchbot)
    assert not DD.takes_address(switchbot, own)
    assert DD.takes_address(own, switchbot)
    other = {"device_id": "c", "name": "Other", "manufacturer": "Shelly", "model": ""}
    assert DD.takes_address(switchbot, other)
    obj = {"kind": "ble", "address": "D1:B0:5A:5A:5A:16", "company_name": "Woan Technology"}
    held = {}
    for entry in (switchbot, own):
        if DD.takes_address(held.get(obj["address"]), entry):
            held[obj["address"]] = entry
    obj["device"] = held[obj["address"]]
    DD.apply_detail(obj)
    assert obj["best_name"] == "Climate - Kitchen Island Front"
