# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's part of two feed modules that report over MQTT: the ESPresense ids of a random address, and the key
of the Tasmota feed in the object table. The snapshot build reads both."""
from __future__ import annotations

from padspan_engine import const
from padspan_engine.espresense_mqtt import RANDOM_KIND_IDS, random_kind_id


def test_an_id_that_only_a_random_address_gets_is_known() -> None:
    assert RANDOM_KIND_IDS == ("ad:", "sd:", "md:", "msft:")
    for esp_id in ("ad:feed", "sd:0xfef1", "md:004c", "msft:01"):
        assert random_kind_id(esp_id), esp_id
    # A name can come from a query on a public address too, and an address as an id is a public one.
    for esp_id in ("name:example-tag", "aabbccddeeff", "", None, 12):
        assert not random_kind_id(esp_id), esp_id


def test_the_tasmota_feed_keeps_its_legacy_key_in_the_object_table() -> None:
    assert const.DATA_TASMOTA_BLE == "tasmota_ble"
