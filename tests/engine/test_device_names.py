# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Getting device makers right (the device detail plan's n1-n6, n13, n14).

The official lists behind every maker, what each list may be used for, the
wrong labels on Bluetooth → Advertisements, the tool that regenerates the
tables, and how much the usage report can see of all this. Merging and the
device identifiers have their own file (test_merge_guard.py).
"""

from __future__ import annotations

import pytest

from padspan_engine import ble_enrichment as BE
from padspan_engine import device_tables as DT


# ── n1: the official company list ───────────────────────────────────────────

@pytest.mark.parametrize("cid,name", [
    (0x004C, "Apple"), (0x0006, "Microsoft"), (0x00E0, "Google"), (0x0075, "Samsung Electronics"),
    (0x0059, "Nordic Semiconductor"), (0x004D, "Staccato Communications"), (0x00CC, "Beats Electronics"),
    (0x00C4, "LG Electronics"), (0x01DA, "Logitech International"), (0x0087, "Garmin International"),
    (0x006B, "Polar Electro"), (0x02B2, "Oura Health"), (0x03FF, "Withings"), (0x0100, "TomTom International"),
    (0x067C, "Tile"), (0x0BA9, "Allterco Robotics"), (0x0499, "Ruuvi Innovations"),
])
def test_a_company_number_reads_as_bluetooth_sig_lists_it(cid, name) -> None:
    assert BE.lookup_company(cid) == name


def test_the_whole_list_is_there() -> None:
    assert DT.table_sizes()["companies"] >= 4000
    assert DT.company(0xFFFF) is None


def test_samsung_is_samsung_not_beats() -> None:
    assert BE.enrich_object({"manufacturer_data": {"117": "0x01 0x02"}})["company_name"] == "Samsung Electronics"


# ── n2: who holds a service UUID ────────────────────────────────────────────

@pytest.mark.parametrize("uuid,owner", [
    ("fef3", "Google"), ("FCF1", "Google"), ("0xfd5a", "Samsung Electronics"), ("fcb2", "Apple"),
    ("feb9", "LG Electronics"), ("0000fef3-0000-1000-8000-00805f9b34fb", "Google"),
])
def test_a_service_uuid_names_its_owner(uuid, owner) -> None:
    assert BE.lookup_service_owner(uuid) == owner
    assert DT.table_sizes()["members"] >= 700


@pytest.mark.parametrize("field,value", [
    ("service_uuids", ["0000fef3-0000-1000-8000-00805f9b34fb"]),
    ("service_data", {"0000fef3-0000-1000-8000-00805f9b34fb": "0x01"}),
    ("service_data", {"fcf1": "0x01"}),
])
def test_an_object_with_only_a_service_gets_an_owner_not_a_maker(field, value) -> None:
    o = BE.enrich_object({field: value})
    assert o["company_name"] is None and "maker_source" not in o and o["service_owner"] == "Google"
    assert o["service_names"] == [], "the same word again as a service says nothing"
    assert "Google" in o["service_uuid_map"].values()


def test_the_company_number_beats_the_service_owner() -> None:
    o = BE.enrich_object({"manufacturer_data": {"76": "0x10 0x05"}, "service_uuids": ["fef3"]})
    assert o["company_name"] == "Apple" and o["maker_source"] == "company_id"


@pytest.mark.parametrize("uuid", [
    "abcd1800-1111-2222-3333-444455556666",   # read as Generic Access
    "1234fe2c-1111-2222-3333-444455556666",   # read as Google Fast Pair
    "0000fef3-1111-2222-3333-444455556666",   # the right start, not on the Bluetooth base
    "abcd1800-0000-1000-8000-00805f9b34fb",   # a 32-bit UUID on the base
    "3e1d50cd-7e3e-427d-8e1c-b78aa87fe624",   # the house's disputed one: no owner
])
def test_a_128_bit_uuid_off_the_bluetooth_base_matches_nothing(uuid) -> None:
    assert BE.lookup_service_uuid(uuid) is None and BE.lookup_service_owner(uuid) is None
    assert BE.enrich_object({"service_uuids": [uuid], "service_data": {uuid: "0x01"}})["company_name"] is None


@pytest.mark.parametrize("uuid,service", [
    ("feaa", "Eddystone"), ("fe2c", "Google Fast Pair"), ("fcd2", "BTHome"), ("fd6f", "Exposure Notification"),
    ("fcb2", "Apple"),
])
def test_an_open_format_says_what_it_is_not_who_made_it(uuid, service) -> None:
    """Anyone's hardware sends these. A Feasycom beacon with Eddystone isn't Google."""
    o = BE.enrich_object({"service_uuids": [uuid], "service_data": {uuid: "0x00"}})
    assert o.get("service_owner") is None and o["company_name"] is None and o["service_names"] == [service]
    assert BE.enrich_object({"espresense_id": f"sd:{uuid}"}).get("service_owner") is None


def test_an_open_format_doesnt_hide_a_real_owner_beside_it() -> None:
    assert BE.enrich_object({"service_uuids": ["feaa", "fef3"]})["service_owner"] == "Google"
    assert BE.enrich_object({"service_uuids": ["feaa", "fd5a"]})["service_owner"] == "Samsung Electronics"


def test_a_16_bit_uuid_on_the_base_still_matches() -> None:
    assert BE.lookup_service_uuid("0000180f-0000-1000-8000-00805f9b34fb") == "Battery"


# ── n4: the built-in address list ───────────────────────────────────────────

def test_the_list_has_all_three_block_sizes_and_the_longest_match_wins() -> None:
    assert DT.table_sizes()["mac_blocks"] >= 50000
    assert DT.address_maker("F0:18:98:12:34:56") == "Apple"       # MA-L, 24 bits
    table = (DT._mac._blocks[28], DT._mac._blocks[36])
    assert len(table[0][0]) > 5000 and len(table[1][0]) > 5000


@pytest.mark.parametrize("bits", [28, 36])
def test_a_smaller_block_answers_inside_its_parent(bits) -> None:
    prefixes, ids = DT._mac._blocks[bits]
    addr48 = prefixes[len(prefixes) // 2] << (48 - bits)
    digits = f"{addr48:012X}"
    mac = ":".join(digits[i:i + 2] for i in range(0, 12, 2))
    assert DT.address_maker(mac) == DT._mac._name(ids[len(prefixes) // 2])
    assert DT.address_maker(mac) != "IEEE Registration Authority"


def test_no_row_reads_as_a_non_maker() -> None:
    names = DT._mac._names.decode("utf-8").split("\n")
    assert len(names) > 10000 and len(set(names)) == len(names)
    lower = {n.lower() for n in names}
    assert "ieee registration authority" not in lower and "private" not in lower and "" not in lower


@pytest.mark.parametrize("address", ["", None, "ibeacon:abc", "AA:BB", "ZZ:ZZ:ZZ:ZZ:ZZ:ZZ"])
def test_something_that_isnt_an_address_has_no_maker(address) -> None:
    assert DT.address_maker(address) is None


@pytest.fixture
def maker(monkeypatch):
    """Every address in a known block, so only the rule decides."""
    monkeypatch.setattr(DT, "address_maker", lambda address: "Maker")


def test_a_confirmed_public_address_gets_a_maker(maker) -> None:
    o = {"company_name": None}
    BE.apply_address_maker(o, "F0:18:98:12:34:56", "public")
    assert o["company_name"] == "Maker" and o["maker_source"] == "address" and "maker_guess" not in o


@pytest.mark.parametrize("first", ["40", "7C", "C0", "C4", "F0", "00", "DA", "4E", "01", "33"])
def test_a_confirmed_random_address_never_gets_one_whatever_its_bits(maker, first) -> None:
    o = {"company_name": None}
    BE.apply_address_maker(o, f"{first}:11:22:33:44:55", "random")
    assert o == {"company_name": None}


@pytest.mark.parametrize("first", ["40", "7C", "C0", "C4", "F0", "00"])
def test_an_unconfirmed_address_only_gets_a_probably(maker, first) -> None:
    o = {"company_name": None}
    BE.apply_address_maker(o, f"{first}:11:22:33:44:55", None)
    assert o["company_name"] is None and o["maker_guess"] == "Maker"


@pytest.mark.parametrize("first", ["DA", "4E", "01", "33"])
def test_bits_ieee_doesnt_assign_rule_out_an_unconfirmed_address(maker, first) -> None:
    o = {"company_name": None}
    BE.apply_address_maker(o, f"{first}:11:22:33:44:55", None)
    assert o == {"company_name": None}


def test_a_radio_saying_public_outweighs_the_bits(maker) -> None:
    """The bits only said no faster while something was sent. A radio saw this one."""
    o = {"company_name": None}
    BE.apply_address_maker(o, "DA:11:22:33:44:55", "public")
    assert o["company_name"] == "Maker"


def test_what_the_broadcast_said_comes_first(maker) -> None:
    o = {"company_name": "Apple", "maker_source": "company_id"}
    BE.apply_address_maker(o, "F0:18:98:12:34:56", "public")
    assert o == {"company_name": "Apple", "maker_source": "company_id"}


def test_an_advert_row_doesnt_keep_an_old_probably(maker) -> None:
    """Advert rows are bluetooth_live's own records, enriched again each build."""
    row = {"address": "F0:18:98:12:34:56"}
    BE.enrich_object(row)
    BE.apply_address_maker(row, row["address"], None)
    assert row["maker_guess"] == "Maker"
    BE.enrich_object(row)
    BE.apply_address_maker(row, row["address"], "random")
    assert "maker_guess" not in row and row["company_name"] is None


# ── n5: ESPresense's id and what can't be confirmed ─────────────────────────

@pytest.mark.parametrize("device_id,maker", [
    ("apple:1005:9-26", "Apple"), ("apple:findmy", "Apple"), ("msft:cdp:0901", "Microsoft"),
    ("tile:aabbccddeeff", "Tile"), ("md:0075:12", "Samsung Electronics"), ("md:0059:8-12", "Nordic Semiconductor"),
    # No maker in these. A service number says whose service, see below.
    ("sd:fef3", None), ("sd:fd5a12", None),
    ("iBeacon:e2c56db5-1-2", None), ("name:living-room-tv", None), ("ad:180f", None), ("aabbccddeeff", None),
    ("md:zzzz:1", None), ("sd:", None), ("sd:fef3abcd-0000-1000-8000-00805f9b34fb", None), ("", None), (None, None),
])
def test_espresenses_id_says_who_made_it(device_id, maker) -> None:
    o = BE.enrich_object({"espresense_id": device_id, "manufacturer_data": {}, "service_uuids": [], "service_data": {}})
    assert o["company_name"] == maker
    assert o.get("maker_source") == ("espresense" if maker else None)


@pytest.mark.parametrize("device_id,owner", [("sd:fef3", "Google"), ("sd:fd5a12", "Samsung Electronics"), ("sd:", None),
                                             ("sd:fef3abcd-0000-1000-8000-00805f9b34fb", None), ("md:0075:12", None)])
def test_espresenses_id_says_whose_service(device_id, owner) -> None:
    assert BE.enrich_object({"espresense_id": device_id}).get("service_owner") == owner


def test_espresense_rows_carry_the_id_through_to_a_maker(maker) -> None:
    """What the MQTT feed sends looks like this: no broadcast fields at all."""
    row = {"address": "APPLE:1005:9-26", "espresense_id": "apple:1005:9-26",
           "manufacturer_data": {}, "service_data": {}, "service_uuids": []}
    BE.enrich_object(row)
    BE.apply_address_maker(row, row["address"], None)
    assert row["company_name"] == "Apple" and "maker_guess" not in row


def test_a_tasmota_row_gets_a_probably(maker) -> None:
    """Address, name and signal: all Tasmota sends (tasmota_ble.py)."""
    row = {"address": "A4:C1:38:00:00:01", "name": "", "manufacturer_data": {}, "service_data": {}, "service_uuids": []}
    BE.enrich_object(row)
    BE.apply_address_maker(row, row["address"], None)
    assert row["company_name"] is None and row["maker_guess"] == "Maker"


@pytest.mark.parametrize("payload", [
    "0x02 0x15 0xE2 0xC5 0x6D 0xB5", b"\x02\x15\xe2\xc5", [0x02, 0x15, 0xE2],
])
def test_an_ibeacon_isnt_apple(payload) -> None:
    for key in ("76", 76):
        o = BE.enrich_object({"manufacturer_data": {key: payload}})
        assert o["company_name"] is None and o["device_type"] == "iBeacon"


def test_an_ibeacon_still_gets_a_maker_from_elsewhere() -> None:
    o = BE.enrich_object({"manufacturer_data": {"76": "0x02 0x15 0x00", "117": "0x01"}})
    assert o["company_name"] == "Samsung Electronics"
    o = BE.enrich_object({"manufacturer_data": {"76": "0x02 0x15 0x00"}, "service_data": {"fef3": "0x01"}})
    assert o["company_name"] is None and o["service_owner"] == "Google"


def test_other_apple_broadcasts_are_still_apple() -> None:
    assert BE.enrich_object({"manufacturer_data": {"76": "0x10 0x05 0x01"}})["company_name"] == "Apple"
    assert BE.enrich_object({"manufacturer_data": {"76": "0x02 0x14 0x01"}})["company_name"] == "Apple"


def test_the_tables_answer_nothing_until_loaded_and_load_once(monkeypatch) -> None:
    reads = []
    read_tsv = DT._read_tsv
    monkeypatch.setattr(DT, "_read_tsv", lambda fname: reads.append(fname) or read_tsv(fname))
    was = DT._loaded, DT._companies, DT._members, DT._mac
    try:
        DT._loaded, DT._companies, DT._members, DT._mac = False, {}, {}, None
        assert DT.company(76) is None and DT.service_owner("fef3") is None and DT.address_maker("F0:18:98:00:00:00") is None
        assert BE.enrich_object({"manufacturer_data": {"76": "0x10"}})["company_name"] is None, "no answer until loaded"
        DT.load_tables()
        assert reads == ["bt_companies.tsv", "bt_members.tsv"] and DT.company(76) == "Apple"
        DT.load_tables()
        assert reads == ["bt_companies.tsv", "bt_members.tsv"], "only once"
    finally:
        DT._loaded, DT._companies, DT._members, DT._mac = was


def test_a_table_that_cant_be_read_answers_nothing_and_doesnt_stop_anything(monkeypatch, tmp_path) -> None:
    was = DT._loaded, DT._companies, DT._members, DT._mac
    try:
        monkeypatch.setattr(DT, "_DATA", tmp_path)
        DT._loaded, DT._companies, DT._members, DT._mac = False, {}, {}, None
        DT.load_tables()
        assert DT._loaded and DT.company(76) is None and DT.address_maker("F0:18:98:00:00:00") is None
        (tmp_path / "mac_makers.bin").write_bytes(b"not a table")
        DT._loaded = False
        DT.load_tables()
        assert DT._mac is None
    finally:
        DT._loaded, DT._companies, DT._members, DT._mac = was
