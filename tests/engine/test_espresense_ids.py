# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's part of two feed modules that report over MQTT: the ESPresense ids of a random address, and the key
of the Tasmota feed in the object table. The snapshot build reads both."""
from __future__ import annotations

import ast
from pathlib import Path

from padspan_engine import const
from padspan_engine.espresense_mqtt import RANDOM_KIND_IDS, random_kind_id

LEGACY = Path(__file__).resolve().parents[2] / "custom_components" / "padspan_ha"


def test_an_id_that_only_a_random_address_gets_is_known() -> None:
    assert RANDOM_KIND_IDS == ("ad:", "sd:", "md:", "msft:")
    for esp_id in ("ad:feed", "sd:0xfef1", "md:004c", "msft:01"):
        assert random_kind_id(esp_id), esp_id
    # A name can come from a query on a public address too, and an address as an id is a public one.
    for esp_id in ("name:example-tag", "aabbccddeeff", "", None, 12):
        assert not random_kind_id(esp_id), esp_id


def test_each_legacy_feed_file_takes_its_moved_names_from_the_engines_file() -> None:
    assert const.DATA_TASMOTA_BLE == "tasmota_ble"
    for file_name, names in (("tasmota_ble.py", {"DATA_TASMOTA_BLE"}), ("espresense_mqtt.py", {"RANDOM_KIND_IDS", "random_kind_id"})):
        tree = ast.parse((LEGACY / file_name).read_text(encoding="utf-8"))
        defined = {target.id for node in tree.body if isinstance(node, ast.Assign) for target in node.targets if isinstance(target, ast.Name)}
        defined |= {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
        imported = {alias.name for node in tree.body if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("engine.padspan_engine")
                    for alias in node.names}
        assert names <= imported and not names & defined, file_name
