# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The object labels' commands of the engine's side (ws_objects.py): object_names, device_how_known and
object_label_list.

The cases of `object_names` and of its two helpers came from the legacy files tests/test_object_names.py and
tests/test_ignored_strip.py. The case of `device_how_known` came from tests/test_device_detail_fixes.py. The legacy
build held no test of `object_label_list`, so its cases are new. A case of a command calls it through `commands.run`,
on the real store of device labels, the real registry of device identities and the engine's database. The ported
cases use made-up addresses and names in place of the legacy ones.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from padspan_engine import commands
from padspan_engine import ws_objects as W
from padspan_engine.const import DATA_DEVICE_REGISTRY, DATA_OBJECTS, DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.device_registry import DeviceRegistry
from padspan_engine.object_store import ObjectStore
from padspan_engine.settings_store import SettingsStore
from padspan_engine.storage import db, stored
from padspan_engine.util import ha_devices

KEYS = "02:00:00:5A:5A:71"
BAG = "02:00:00:5A:5A:72"
NOBODY = "02:00:00:5A:5A:79"
NAMES, HOW_KNOWN, LABEL_LIST = (f"padspan_ha/{name}" for name in ("object_names", "device_how_known", "object_label_list"))


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


async def _engine(database, tmp_path, *, stores: bool = True):
    """An engine with, with `stores`, its store of device labels and its registry of device identities."""
    engine = Engine(database=database, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {}
    labels = registry = None
    if stores:
        labels = ObjectStore(engine)
        await labels.async_load()
        registry = DeviceRegistry(engine)
        await registry.async_load()
        engine.data[DOMAIN][DATA_OBJECTS] = labels
        engine.data[DOMAIN][DATA_DEVICE_REGISTRY] = registry
    return engine, labels, registry


async def _named(database, tmp_path):
    """The legacy cases' two stores: an object label on KEYS, and a label of the registry on BAG alone."""
    engine, labels, registry = await _engine(database, tmp_path)
    await labels.async_set(KEYS, "Example keys")
    pid = registry.resolve_or_create(BAG, kind="mac", persist=True)
    await registry.async_set_label(pid, "Example bag")
    return engine, labels, registry, pid


def _result(reply: messages.Reply) -> dict:
    assert reply.ok, f"the command sent no result; error={reply.code}: {reply.error}"
    return reply.result


# ── stored_name, from tests/test_object_names.py ──────────────────────

async def test_the_object_label_wins(database, tmp_path):
    _engine_, labels, registry, _pid = await _named(database, tmp_path)
    assert W.stored_name(labels, registry, KEYS.lower()) == "Example keys"


async def test_a_ble_prefix_and_any_case_find_it(database, tmp_path):
    _engine_, labels, registry, _pid = await _named(database, tmp_path)
    assert W.stored_name(labels, registry, f"ble:{KEYS}") == "Example keys"


async def test_the_device_registry_label_comes_next(database, tmp_path):
    _engine_, labels, registry, _pid = await _named(database, tmp_path)
    assert W.stored_name(labels, registry, f"BLE:{BAG}") == "Example bag"


async def test_an_unknown_key_has_no_name(database, tmp_path):
    _engine_, labels, registry, _pid = await _named(database, tmp_path)
    assert W.stored_name(labels, registry, NOBODY) is None
    assert W.stored_name(None, None, KEYS) is None
    assert W.stored_name(labels, registry, "") is None


# ── object_names ──────────────────────────────────────────────────────

async def test_the_command_returns_only_named_keys(database, tmp_path):
    """From tests/test_object_names.py: the legacy case asserted the result that the connection got."""
    engine, *_ = await _named(database, tmp_path)
    out = _result(await commands.run(engine, NAMES, {"keys": [KEYS, f"BLE:{BAG}", NOBODY]}))
    assert out == {"names": {KEYS: "Example keys", f"BLE:{BAG}": "Example bag"}}


def _device(did: str, name: str, mac: str, by_user: str | None = None) -> dict:
    """A device of Home Assistant's registry, as the bridge's input message `devices` gives it (ha_views.py)."""
    return {"id": did, "name": name, "name_by_user": by_user, "manufacturer": "", "model": "",
            "connections": [["bluetooth", mac]], "identifiers": [], "config_entries": []}


async def test_an_ignored_device_takes_its_home_assistant_name(database, tmp_path):
    """From tests/test_ignored_strip.py. The legacy case gave the helper Home Assistant's devices. Here they come
    from the engine's view of the device registry, which the command reads."""
    engine, *_ = await _engine(database, tmp_path, stores=False)
    engine.devices.replace([
        _device("d1", "Example fridge sensor", "02:00:00:5a:5a:61"),
        _device("d2", "02:00:00:5A:5A:62", "02:00:00:5A:5A:62"),
        _device("d3", "Sensor", "02:00:00:5A:5A:63", by_user="Example freezer"),
    ])
    names = W.ha_names_by_address(ha_devices(engine.devices))
    assert names == {"02:00:00:5A:5A:61": "Example fridge sensor", "02:00:00:5A:5A:63": "Example freezer"}
    assert W.stored_name(None, None, "ble:02:00:00:5A:5A:61", names) == "Example fridge sensor"


async def test_the_command_gives_an_ignored_devices_home_assistant_name_after_the_stores_names(database, tmp_path):
    """New: the command reads the engine's view of Home Assistant's devices, and a stored label wins over it."""
    engine, *_ = await _named(database, tmp_path)
    engine.devices.replace([_device("d1", "Example fridge sensor", "02:00:00:5A:5A:61"),
                            _device("d2", "Example key ring", KEYS)])
    out = _result(await commands.run(engine, NAMES, {"keys": ["ble:02:00:00:5a:5a:61", KEYS, NOBODY]}))
    assert out == {"names": {"ble:02:00:00:5a:5a:61": "Example fridge sensor", KEYS: "Example keys"}}


async def test_an_engine_with_no_stores_names_no_key(database, tmp_path):
    """New: with no store of labels, no registry and no devices of Home Assistant, the result is empty."""
    engine, *_ = await _engine(database, tmp_path, stores=False)
    assert _result(await commands.run(engine, NAMES, {"keys": [KEYS]})) == {"names": {}}


# ── device_how_known ──────────────────────────────────────────────────

def _hex(*body: int) -> str:
    return " ".join(f"0x{b:02X}" for b in body)


# The status byte's bits 4-5 are Find My's device type: 1 is an AirTag.
AIRTAG = _hex(0x12, 0x19, 1 << 4, *[0x11] * 24)


async def test_the_window_asks_for_how_known(database, tmp_path):
    """From tests/test_device_detail_fixes.py, on the engine's real settings store."""
    engine, *_ = await _engine(database, tmp_path, stores=False)
    settings = SettingsStore(engine)
    await settings.async_load()
    await settings.async_set(apple_auto_classify=True)
    engine.data[DOMAIN][DATA_SETTINGS] = settings
    out = _result(await commands.run(engine, HOW_KNOWN, {"object": {
        "kind": "ble", "company_name": "Apple", "maker_source": "company_id", "manufacturer_data": {"76": AIRTAG}}}))
    assert out == {"how_known": "Apple, from its company number. AirTag, from its Find My broadcast."}


async def test_a_field_of_another_kind_is_left_out_of_how_known(database, tmp_path):
    """New: a field that the snapshot would not have made (here a number for the company's name) is dropped, so the
    reply is the one for an object without it."""
    engine, *_ = await _engine(database, tmp_path, stores=False)
    plain = _result(await commands.run(engine, HOW_KNOWN, {"object": {"kind": "ble"}}))
    odd = _result(await commands.run(engine, HOW_KNOWN, {"object": {"kind": "ble", "company_name": 76, "extra": "x"}}))
    named = _result(await commands.run(engine, HOW_KNOWN, {"object": {"kind": "ble", "company_name": "Apple",
                                                                      "maker_source": "company_id"}}))
    assert odd == plain and set(plain) == {"how_known"}
    assert named != plain, "the company's name of the right kind changes the reply, so the case can see the filter"


# ── object_label_list ─────────────────────────────────────────────────

async def test_the_label_list_gives_each_stored_label_and_each_label_of_the_registry(database, tmp_path):
    """New: the stored labels as the store holds them, and each labelled device of the registry with its count of
    identities."""
    engine, labels, registry, pid = await _named(database, tmp_path)
    await registry.async_add_identity(pid, "mac", "02:00:00:5A:5A:73")
    out = _result(await commands.run(engine, LABEL_LIST, {}))
    assert out["labels"] == labels.all() and set(out["labels"]) == {KEYS}
    assert out["labels"][KEYS]["label"] == "Example keys"
    assert out["registry_labels"] == {pid: {"label": "Example bag", "padspan_id": pid, "identities": 2,
                                            "source": "device_registry"}}


async def test_the_label_list_is_empty_with_no_stores(database, tmp_path):
    """New: an engine that holds neither store gives two empty maps, as the legacy handler did."""
    engine, *_ = await _engine(database, tmp_path, stores=False)
    assert _result(await commands.run(engine, LABEL_LIST, {})) == {"labels": {}, "registry_labels": {}}


async def test_a_registry_that_fails_leaves_the_stored_labels_and_is_counted(database, tmp_path):
    """New: a registry that raises gives no registry labels, and the quiet error's count holds it."""
    from padspan_engine import quiet_errors  # noqa: PLC0415

    engine, labels, _registry, _pid = await _named(database, tmp_path)

    def _fails():
        raise RuntimeError("example fault")
    engine.data[DOMAIN][DATA_DEVICE_REGISTRY] = SimpleNamespace(all_labeled=_fails)
    out = _result(await commands.run(engine, LABEL_LIST, {}))
    assert out == {"labels": labels.all(), "registry_labels": {}}
    assert quiet_errors.COUNTS["ws_objects:object_label_list"] == 1


# ── fields of a wrong kind ────────────────────────────────────────────

@pytest.mark.parametrize("name,data", [(NAMES, {}), (NAMES, {"keys": KEYS}), (HOW_KNOWN, {}),
                                       (HOW_KNOWN, {"object": [KEYS]})])
async def test_a_field_of_a_wrong_kind_fails_the_command_alone(database, tmp_path, name, data):
    """New: the bridge validates the fields. A required field that is missing or of a wrong kind gets the reply
    `invalid_format`."""
    engine, *_ = await _engine(database, tmp_path)
    reply = await commands.run(engine, name, data)
    assert (reply.ok, reply.code) == (False, commands.INVALID)
