# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the identifiers, the guesses and the filter rules are upgraded (upgrade_identifiers.py), with made-up store files."""

from __future__ import annotations

import pytest

from test_upgrade_devices import FOUR, IBEACON, NOW, ONE, PHONE_KEY, THREE, TWO, UUID, Home, registry

EARLY, LATE = 1_700_000_000, 1_700_000_500
HEARD = {"_first_seen": EARLY, "_last_seen_ts": LATE}


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def proofs(home: Home) -> list[tuple]:
    return home.rows(
        "SELECT coalesce(address, espresense_id), device_id, device_proof FROM identifier_address ORDER BY id"
    )


# -- the addresses --------------------------------------------------------------------------------------------------------


def test_an_address_keeps_what_it_sent_last(home) -> None:
    row = HEARD | {
        "broadcast_name": "Made up",
        "tx_power": -59,
        "espresense_id": "name:made-up",
        "manufacturer_data": {"76": "0x10 0x05", "7": "broken"},
        "service_data": {"0000FEAA-0000-1000-8000-00805F9B34FB": "0x01"},
        "service_uuids": ["0000FEED-0000-1000-8000-00805F9B34FB", None],
    }
    assert home.upgrade(object_history={f"ble:{ONE}": row}) == []
    assert home.rows(
        "SELECT address, espresense_id, device_id, device_proven_ms, advertised_name, transmit_power_dbm, first_heard_ms, last_heard_ms"
        " FROM identifier_address"
    ) == [(ONE, "name:made-up", None, None, "Made up", -59, EARLY * 1000, LATE * 1000)]
    assert home.rows(
        "SELECT payload_type, company_number_or_uuid, payload_data FROM identifier_address_payload ORDER BY 1"
    ) == [
        ("manufacturer", "76", b"\x10\x05"),
        ("service_data", "0000feaa-0000-1000-8000-00805f9b34fb", b"\x01"),
        ("service_uuid", "0000feed-0000-1000-8000-00805f9b34fb", None),
    ]


def test_an_address_of_a_device_says_what_proved_it(home) -> None:
    home.upgrade(
        devices=registry(Keys=[ONE, TWO, THREE]),
        public_addresses={"rule": 2, "addresses": {THREE: EARLY, FOUR: EARLY}},
        object_history={f"ble:{ONE}": HEARD},
    )
    assert proofs(home) == [(ONE, 1, "first_address"), (TWO, 1, "user"), (THREE, 1, "public")]
    assert home.rows(
        "SELECT device_proven_ms, public_address_proven_ms, first_heard_ms, last_heard_ms FROM identifier_address ORDER BY id"
    ) == [
        (EARLY * 1000, None, EARLY * 1000, LATE * 1000),
        (1_767_323_045_000, None, 1_767_323_045_000, 1_767_323_045_000),
        (1_767_323_045_000, EARLY * 1000, 1_767_323_045_000, 1_767_323_045_000),
    ]


def test_an_address_in_two_rows_gets_the_content_of_both(home) -> None:
    content = {"broadcast_name": "m" * 300, "tx_power": -59, "espresense_id": "x", "manufacturer_data": {"76": "0x10"}}
    inner = {"_first_seen": EARLY + 1, "_last_seen_ts": LATE - 1}
    home.upgrade(
        object_history={
            f"irk:{PHONE_KEY}": HEARD | content | {"address": ONE},
            f"ble:{ONE}": inner,
            f"ble:{TWO}": {"_last_seen_ts": LATE},
        }
    )
    assert home.rows(
        "SELECT first_heard_ms, last_heard_ms, length(advertised_name), transmit_power_dbm, espresense_id FROM identifier_address"
    ) == [(EARLY * 1000, LATE * 1000, 248, -59, "x"), (LATE * 1000, LATE * 1000, None, None, None)]
    assert home.rows("SELECT payload_data FROM identifier_address_payload") == [(b"\x10",)]


def test_an_old_file_of_public_addresses_proves_nothing(home) -> None:
    home.upgrade(devices=registry(Keys=[ONE]), public_addresses={"rule": 1, "addresses": {ONE: EARLY}})
    assert proofs(home) == [(ONE, 1, "first_address")]


def test_the_addresses_of_a_phone_and_of_a_beacon_have_their_own_proof(home) -> None:
    home.upgrade(
        devices=registry(Tag=[THREE]),
        object_history={
            f"irk:{PHONE_KEY}": HEARD | {"address": ONE, "all_addresses": [TWO], "broadcast_name": "Phone"},
            IBEACON: HEARD | {"address": IBEACON, "all_addresses": [THREE, FOUR]},
        },
    )
    # The tag's address belongs to another device already.
    assert proofs(home) == [
        (THREE, 1, "first_address"),
        (ONE, 2, "identity_resolving_key"),
        (TWO, 2, "identity_resolving_key"),
        (FOUR, 3, "ibeacon"),
    ]
    assert home.rows("SELECT advertised_name FROM identifier_address WHERE device_id = 2") == [(None,), (None,)]


def test_the_key_of_a_phone_proves_more_than_a_list_does(home) -> None:
    home.upgrade(
        devices=registry(Phone=[f"irk:{PHONE_KEY}", ONE, TWO, THREE]),
        object_history={f"irk:{PHONE_KEY}": HEARD | {"all_addresses": [ONE, TWO]}},
    )
    assert proofs(home) == [(ONE, 1, "identity_resolving_key"), (TWO, 1, "identity_resolving_key"), (THREE, 1, "user")]


def test_a_device_with_only_an_espresense_id_keeps_it(home) -> None:
    heard = {"ble:name:made-up": HEARD, "made up": HEARD}
    notes = home.upgrade({"followed_addrs": ["ble:name:made-up"]}, object_history=heard)
    assert notes == [("device_key_not_readable", "made up", None, None)]
    assert home.rows("SELECT address, espresense_id, device_proof FROM identifier_address") == [
        (None, "name:made-up", "first_address")
    ]


# -- the phones' keys and the iBeacon identities --------------------------------------------------------------------------


def test_a_phone_keeps_its_key_in_one_byte_order(home) -> None:
    other = bytes.fromhex(PHONE_KEY)[::-1].hex()
    phones = [
        {"name": "Phone one", "irk_hex": other.upper(), "via": "irk_capture", "device_id": "made-up"},
        {"name": "Again", "irk_hex": PHONE_KEY},
        {"name": "Broken", "irk_hex": "12"},
        {"name": "", "irk_hex": ":".join(["ab"] * 16)},
        {"name": "", "irk_hex": "cd" * 16},
    ]
    devices = registry(Mine=[f"irk:{PHONE_KEY}"], Other=[f"irk:{'cd' * 16}"])
    notes = home.upgrade({"irk_devices": phones}, devices=devices)
    assert home.rows(
        "SELECT device_id, identity_resolving_key, phone_name, creation_method, home_assistant_device_id FROM identifier_identity_resolving_key"
    ) == [
        (1, PHONE_KEY, "Phone one", "esp32", "made-up"),
        (2, "cd" * 16, "Other", "typed", None),
        (3, "ab" * 16, "Phone", "typed", None),
    ]
    assert notes == [("phone_key_not_readable", None, "Broken", None)]


def test_a_note_about_a_phone_key_never_holds_the_key(home) -> None:
    home.upgrade({"irk_devices": [{"name": "Broken", "irk_hex": PHONE_KEY[:-2]}]})
    assert PHONE_KEY[:-2] not in str(home.rows("SELECT * FROM upgrade_note"))


def identities(home: Home) -> list[tuple]:
    return home.rows(
        "SELECT uuid, major, minor, shared, device_id, takes_changing_addresses FROM identifier_advertised_identity i"
        " LEFT JOIN identifier_advertised_identity_device d ON d.identifier_advertised_identity_id = i.id ORDER BY i.id, device_id"
    )


def test_an_identity_with_one_sender_is_not_shared(home) -> None:
    home.upgrade(devices=registry(Keys=[IBEACON]))
    assert identities(home) == [(UUID, 1, 2, 0, 1, 0)]


def test_an_identity_with_several_senders_is_shared(home) -> None:
    record = {"since": EARLY, "macs": {ONE: 1, TWO: 2}, "heir": ONE, "lasted": ""}
    empty = f"ibeacon:{UUID}:1:3"
    home.upgrade(
        devices=registry(Changing=[f"{IBEACON}:changing"]),
        shared_beacons={"ids": {IBEACON: record, empty: {"macs": {}, "since": 0}, "broken": None}},
    )
    assert identities(home) == [
        (UUID, 1, 2, 1, 1, 1),
        (UUID, 1, 2, 1, 2, 0),
        (UUID, 1, 2, 1, 3, 0),
        (UUID, 1, 3, 1, None, None),
    ]
    assert home.rows("SELECT created_ms FROM identifier_advertised_identity") == [(EARLY * 1000,), (NOW,)]


def test_two_devices_with_one_identity_prove_that_it_is_shared(home) -> None:
    home.upgrade(devices=registry(One=[f"{IBEACON}:{ONE}"], Two=[IBEACON]))
    assert identities(home) == [(UUID, 1, 2, 1, 1, 0), (UUID, 1, 2, 1, 2, 1)]


def test_one_device_takes_the_senders_that_change_their_address(home) -> None:
    home.upgrade(devices=registry(One=[IBEACON], Two=[f"{IBEACON}:changing"]))
    assert identities(home) == [(UUID, 1, 2, 1, 1, 1), (UUID, 1, 2, 1, 2, 0)]


# -- the guesses ----------------------------------------------------------------------------------------------------------


def guesses(home: Home) -> list[tuple]:
    return home.rows(
        "SELECT address, g.device_id, guess_rule, confirmed_by_user, tag_near_owner, g.created_ms FROM identifier_address_guess g"
        " JOIN identifier_address a ON a.id = identifier_address_id ORDER BY g.created_ms"
    )


def test_a_tag_keeps_its_later_addresses_as_guesses(home) -> None:
    tag = {
        "addr": THREE,
        "type": 1,
        "last_ts": LATE,
        "past": [ONE, TWO],
        "near_owner": [TWO.lower()],
        "refused": [FOUR, "02:00:00:5A:5A:05"],
    }
    home.upgrade(findmy_bridge={"tags": {ONE: tag}}, label_links={"refused": {ONE: [FOUR], THREE: [FOUR]}})
    assert guesses(home) == [
        (TWO, 1, "findmy", 0, 1, LATE * 1000 - 1),
        (THREE, 1, "findmy", 0, None, LATE * 1000),
    ]
    assert proofs(home) == [(ONE, 1, "first_address"), (TWO, None, None), (THREE, None, None)]
    assert home.rows("SELECT first_heard_ms FROM identifier_address WHERE device_id IS NULL") == [
        (LATE * 1000 - 1,),
        (LATE * 1000,),
    ]
    assert home.rows("SELECT device_id, address FROM identifier_address_refusal ORDER BY address") == [
        (1, FOUR),
        (1, "02:00:00:5A:5A:05"),
    ]


def test_a_tag_with_no_time_gets_its_guess_now(home) -> None:
    home.upgrade(findmy_bridge={"tags": {ONE: {"addr": TWO}}})
    assert guesses(home) == [(TWO, 1, "findmy", 0, None, NOW)]


def test_a_followed_address_keeps_its_guesses_its_question_and_its_answers(home) -> None:
    links = {
        "links": {
            ONE: {
                "path": [
                    {"a": ONE, "by": "you", "ts": 1},
                    {"a": TWO, "by": "evidence", "ts": EARLY},
                    {"a": THREE, "by": "you", "ts": LATE},
                    {"a": IBEACON, "ts": LATE},
                ]
            },
            "made up": {"path": [{"a": "02:00:00:5A:5A:06", "ts": LATE}]},
        },
        "asks": {ONE: {"a": FOUR, "why": "gap", "ts": LATE}, TWO: {"a": FOUR, "why": "gap"}},
        "refused": {ONE: ["02:00:00:5A:5A:05", "made up", IBEACON]},
        "quiet": {ONE: NOW / 1000 + 60},
        "hint_off": [ONE, "made up"],
    }
    notes = home.upgrade(devices=registry(Keys=[ONE]), label_links=links)
    assert notes == [("device_key_not_readable", "made up", None, None)]
    assert guesses(home) == [
        (TWO, 1, "address_rotation", 0, None, EARLY * 1000),
        (THREE, 1, "address_rotation", 1, None, LATE * 1000),
    ]
    assert home.rows(
        "SELECT q.device_id, address, question_reason, q.created_ms FROM identifier_address_question q JOIN identifier_address a ON a.id = identifier_address_id"
    ) == [(1, FOUR, "long_gap", LATE * 1000)]
    assert home.rows("SELECT address FROM identifier_address_refusal") == [("02:00:00:5A:5A:05",)]
    assert home.rows(
        "SELECT address_rotation_questions_paused_until_ms, identity_resolving_key_notice_dismissed FROM device"
    ) == [(NOW + 60_000, 1)]


@pytest.mark.parametrize(
    ("why", "reason"), [("gap", "long_gap"), ("place", "place_not_proven"), ("weak", "weak_match")]
)
def test_each_reason_of_a_question_has_a_word(home, why, reason) -> None:
    home.upgrade(label_links={"links": {ONE: {"path": []}}, "asks": {ONE: {"a": TWO, "why": why, "ts": LATE}}})
    assert home.rows("SELECT question_reason FROM identifier_address_question") == [(reason,)]


def test_a_question_with_no_address_or_no_reason_is_none(home) -> None:
    asks = {ONE: {"a": "made up", "why": "gap"}, TWO: {"a": FOUR, "why": "made up"}}
    home.upgrade(devices=registry(Keys=[ONE], Bag=[TWO]), label_links={"asks": asks})
    assert home.rows("SELECT * FROM identifier_address_question") == []


def test_a_pause_that_ended_is_no_pause(home) -> None:
    home.upgrade(devices=registry(Keys=[ONE]), label_links={"quiet": {ONE: NOW / 1000 - 1}})
    assert home.rows("SELECT address_rotation_questions_paused_until_ms FROM device") == [(None,)]


def test_an_address_has_one_guess_at_most(home) -> None:
    path = {"path": [{"a": THREE, "by": "you", "ts": LATE}]}
    home.upgrade(devices=registry(Keys=[ONE], Bag=[TWO]), label_links={"links": {ONE: path, TWO: path}})
    assert [(address, device) for address, device, *_ in guesses(home)] == [(THREE, 1)]


def test_only_the_newest_refusals_stay(home) -> None:
    refused = [f"02:00:00:5A:{number // 100:02d}:{number % 100:02d}" for number in range(70)]
    home.upgrade(devices=registry(Keys=[ONE]), label_links={"refused": {ONE: refused + refused[-3:]}})
    assert home.rows("SELECT count(*), min(address) FROM identifier_address_refusal") == [(64, refused[6])]


# -- the filter rules -----------------------------------------------------------------------------------------------------


def rules(home: Home) -> list[tuple]:
    return home.rows(
        "SELECT matched_property, matched_value, rule_action FROM identifier_filter_rule ORDER BY list_position"
    )


def test_each_value_of_a_rule_becomes_one_rule(home) -> None:
    match = {
        "keys": [f"ble:{TWO.lower()}", "irk:made up"],
        "uuids": [UUID.upper(), "made up"],
        "ouis": ["02:00:5a", "02"],
        "addrs": [THREE, "x"],
        "names": ["Made up", " MADE UP ", ""],
    }
    notes = home.upgrade(
        {
            "excluded_objects": [ONE, IBEACON.upper(), "ps_0000000000bb"],
            "ingest_rules": [{"action": "allow", "match": match}, {"match": {"addrs": [ONE, FOUR]}}, None],
        }
    )
    assert rules(home) == [
        ("address", ONE, "discard"),
        ("advertised_identity", f"{UUID}_1_2", "discard"),
        ("address", TWO, "accept"),
        ("uuid", UUID, "accept"),
        ("oui", "02:00:5A", "accept"),
        ("address", THREE, "accept"),
        ("name", "Made up", "accept"),
        ("address", FOUR, "discard"),
    ]
    unreadable = ("ps_0000000000bb", "irk", "made up", "02", "x", None)
    assert notes == [("filter_rule_not_readable", key, None, None) for key in unreadable]


def test_an_ignored_device_gets_a_mark_and_no_rule(home) -> None:
    notes = home.upgrade(
        {
            "excluded_objects": [f"ble:{ONE}"],
            "followed_addrs": [ONE],
            "ingest_rules": [{"action": "allow", "match": {"addrs": [TWO]}}, {"match": {"addrs": [THREE]}}],
        },
        devices=registry(Keys=[ONE], Bag=[TWO], Coat=[THREE]),
    )
    assert notes == [] and rules(home) == []
    assert home.rows("SELECT name, tracking_choice FROM device ORDER BY id") == [
        ("Keys", "ignored"),
        ("Bag", None),
        ("Coat", "ignored"),
    ]


@pytest.mark.parametrize(
    ("settings", "stores"),
    [
        ({"followed_addrs": [ONE]}, {}),
        ({"distance_stationary_devices": [ONE]}, {}),
        ({"beacon_tune_disabled": [ONE]}, {}),
        ({"atlas_3d_carries": {"person.a": [ONE]}}, {}),
        ({"room_tag_map": {"Hall": [ONE]}}, {}),
        ({}, {"guests": {"tags": {"ps_0000000000ff": {"key": ONE}}}}),
        ({}, {"devices": registry(**{" ": [ONE, f"irk:{PHONE_KEY}"]})}),
    ],
)
def test_each_choice_of_a_person_makes_a_device_known(home, settings, stores) -> None:
    home.upgrade(settings | {"excluded_objects": [ONE]}, **stores)
    assert rules(home) == []
    assert home.rows("SELECT tracking_choice FROM device") == [("ignored",)]


def test_a_rule_for_a_name_is_about_the_name_alone(home) -> None:
    home.upgrade({"ingest_rules": [{"match": {"names": [ONE]}}]}, devices=registry(Keys=[ONE]))
    assert rules(home) == [("name", ONE, "discard")]


def test_an_excluded_device_that_nobody_identified_gets_a_rule(home) -> None:
    home.upgrade({"excluded_objects": [IBEACON]}, object_history={IBEACON: HEARD})
    assert rules(home) == [("advertised_identity", f"{UUID}_1_2", "discard")]
    assert home.rows("SELECT tracking_choice FROM device") == [(None,)]


@pytest.mark.parametrize(
    "key", [f"irk:{PHONE_KEY}", "entity:device_tracker.keys", "ble:name:made-up", f"{IBEACON}:changing"]
)
def test_a_key_that_no_rule_can_have_gives_the_device_its_mark(home, key) -> None:
    allow = {"action": "allow", "match": {"keys": ["entity:device_tracker.bag"]}}
    assert home.upgrade({"excluded_objects": [key], "ingest_rules": [allow]}) == []
    assert rules(home) == []
    assert home.rows("SELECT tracking_choice FROM device") == [("ignored",), (None,)]


def test_a_guessed_address_of_another_device_is_in_the_list(home) -> None:
    """The address belongs to the bag, and one that two phones took stays with the first."""
    first = {"path": [{"a": ONE, "ts": LATE}, {"a": TWO, "ts": LATE}, {"a": THREE, "ts": LATE}]}
    links = {ONE: first, FOUR: {"path": [{"a": THREE, "ts": LATE}]}}
    notes = home.upgrade(devices=registry(Phone=[ONE], Bag=[TWO], Watch=[FOUR]), label_links={"links": links})
    assert notes == [
        ("guessed_address_of_another_device", TWO, "Phone", None),
        ("guessed_address_of_another_device", THREE, "Watch", None),
    ]
    assert home.rows("SELECT device_id FROM identifier_address_guess") == [(1,)]


def test_a_guessed_address_of_another_tag_names_its_own_store(home) -> None:
    tags = {ONE: {"addr": TWO, "type": 1, "last_ts": LATE, "past": [ONE]}}
    home.upgrade(devices=registry(Tag=[ONE], Bag=[TWO]), findmy_bridge={"tags": tags})
    found = "SELECT store_file_name, pre_engine_key, new_value FROM upgrade_note WHERE record_type = 'address'"
    assert home.rows(found) == [("padspan_ha.findmy_bridge", TWO, "Bag")]
