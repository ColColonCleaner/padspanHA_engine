# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The resolver of private addresses takes the phone keys from the bridge's input (private_ble_resolver.py, inputs.py).

The legacy resolver read each key from Home Assistant's config entries, the host's Bluetooth bonds and the Companion
app's sensors. The bridge reads them now, and it sends each key with its name and its source. These cases prove the
engine's side: the legacy rules for a key that two sources give, the status, the reload after a new input, and the
keys that the contract names for the message.
"""
from __future__ import annotations

import asyncio
import base64
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from padspan_engine import ha_views, inputs
from padspan_engine import private_ble_resolver as resolver_module
from padspan_engine.const import DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.storage import db

KEY_A, KEY_B, KEY_C = bytes(range(16)), bytes(range(16, 32)), bytes(range(32, 48))


def _rpa(irk: bytes, prand: bytes = b"\x4a\x12\x34") -> str:
    """A resolvable private address that the key gives, by the rule of the Bluetooth specification."""
    encryptor = Cipher(algorithms.AES(irk), modes.ECB()).encryptor()
    out = encryptor.update(b"\x00" * 13 + prand) + encryptor.finalize()
    return ":".join(f"{byte:02X}" for byte in prand + out[13:])


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    engine = Engine(database=connection, data_dir=tmp_path / "data")
    yield engine
    resolver_module._resolvers.pop(id(engine), None)
    connection.close()


def _keys(*keys: dict, **facts) -> dict:
    return {"keys": list(keys), "has_private_ble_integration": True, "mobile_apps": ["Example Phone"], **facts}


def test_the_keys_of_the_input_follow_the_legacy_rules_for_a_key_that_two_sources_give(engine) -> None:
    inputs.apply(engine, "phone_keys", _keys(
        # The Private BLE Device integration saw the key first, with a name that is only an address.
        {"irk": KEY_A.hex(), "name": "0A:00:00:5A:5A:21", "source": "private_ble_device", "entry_id": "entry-1", "entity_id": ""},
        # The Companion app holds the same key as base64, with a person's name: the name is taken, the identity stays.
        {"irk": base64.b64encode(KEY_A).decode(), "name": "Example Phone", "source": "mobile_app", "entry_id": "entry-2", "entity_id": ""},
        {"irk": KEY_B.hex(), "name": "Example Tablet", "source": "bluetooth_bond", "entry_id": "", "entity_id": ""},
        # Left out: a text that is no key, a source that the contract does not name, and an entry that is no object.
        {"irk": "not a key", "name": "Broken", "source": "mobile_app", "entry_id": "entry-3", "entity_id": ""},
        {"irk": KEY_C.hex(), "name": "Other", "source": "somewhere_else", "entry_id": "", "entity_id": ""},
        "no object",
    ))
    # A key that a person added in PadSpan: one that the bridge also found, and a new one.
    engine.data[DOMAIN]["settings"] = SimpleNamespace(data={"irk_devices": [
        {"irk_hex": KEY_B.hex(), "name": "Tablet again"}, {"irk_hex": KEY_C.hex(), "name": "Example Watch", "via": "irk_capture"}]})
    resolver = asyncio.run(resolver_module.get_resolver(engine))
    status = resolver.get_status()
    assert [(d["name"], d["canonical_id"], d["source"], d["entry_id"]) for d in status["devices"]] == [
        ("Example Phone", f"irk:{KEY_A.hex()}", "private_ble_device", "entry-1"),
        ("Example Tablet", f"irk:{KEY_B.hex()}", "bluetooth_bond", ""),
        ("Example Watch", f"irk:{KEY_C.hex()}", "padspan", ""),
    ]
    assert [info["via"] for info in status["source_info"]] == ["", "", "irk_capture"]
    assert (status["irk_count"], status["has_private_ble_integration"], status["mobile_apps"]) == (3, True, ["Example Phone"])
    found = resolver.resolve_address(_rpa(KEY_A))
    assert found is not None and (found["canonical_id"], found["name"]) == (f"irk:{KEY_A.hex()}", "Example Phone")
    assert resolver.resolve_address(_rpa(bytes(range(48, 64)))) is None, "an address of a key that nobody gave resolved"


def test_before_the_bridge_sends_the_keys_the_resolver_holds_padspans_own_alone(engine) -> None:
    engine.data[DOMAIN] = {"settings": SimpleNamespace(data={"irk_devices": [{"irk_hex": KEY_C.hex(), "name": "Example Watch"}]})}
    resolver = asyncio.run(resolver_module.get_resolver(engine))
    status = resolver.get_status()
    assert [d["source"] for d in status["devices"]] == ["padspan"]
    assert (status["has_private_ble_integration"], status["mobile_apps"]) == (False, [])


def test_a_new_input_makes_the_resolver_read_the_keys_at_its_next_use(engine) -> None:
    async def run() -> tuple[int, int, bool]:
        first = await resolver_module.get_resolver(engine)
        before = first.device_count
        inputs.apply(engine, "phone_keys", _keys({"irk": KEY_A.hex(), "name": "Example Phone", "source": "mobile_app",
                                                  "entry_id": "entry-2", "entity_id": ""}))
        second = await resolver_module.get_resolver(engine)          # well inside the 5 minutes of the legacy reload
        return before, second.device_count, second is first

    assert asyncio.run(run()) == (0, 1, True)


def test_the_status_takes_a_devices_new_name_from_the_engines_device_registry(engine) -> None:
    inputs.apply(engine, "phone_keys", _keys({"irk": KEY_A.hex(), "name": "Example Phone", "source": "private_ble_device",
                                              "entry_id": "entry-1", "entity_id": ""}))
    engine.devices.replace([
        {"id": "dev-phone", "name": "Example Phone", "name_by_user": "Renamed Phone", "config_entries": ["entry-1"]},
        {"id": "dev-other", "name": "Other", "config_entry_id": "entry-9", "config_entries": ["entry-9"]},
    ])
    by_entry = ha_views.device_registry.async_entries_for_config_entry
    assert [d.id for d in by_entry(engine.devices, "entry-1")] == ["dev-phone"]
    assert [d.id for d in by_entry(engine.devices, "entry-9")] == ["dev-other"] and by_entry(engine.devices, "entry-0") == []
    resolver = asyncio.run(resolver_module.get_resolver(engine))
    assert resolver.get_status()["devices"][0]["name"] == "Renamed Phone"
    assert resolver.resolve_address(_rpa(KEY_A))["name"] == "Renamed Phone", "a resolve after the status kept the old name"


def test_the_contract_names_the_keys_of_the_message_and_the_engine_has_no_read_of_the_hosts_bonds() -> None:
    """The data of a Companion app's config entry holds its webhook id and its secret, and the contract names no key for
    either. The read of the host's Bluetooth bonds stays with the bridge."""
    assert messages.PHONE_KEYS_KEYS == ("keys", "has_private_ble_integration", "mobile_apps")
    assert messages.PHONE_KEY_KEYS == ("irk", "name", "source", "entry_id", "entity_id")
    assert messages.PHONE_KEY_SOURCES == ("private_ble_device", "bluetooth_bond", "mobile_app", "companion_sensor")
    assert not hasattr(resolver_module, "_read_system_bluetooth_irks")
