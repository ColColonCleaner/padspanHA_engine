# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The device registry's commands of the engine's side (ws_devices.py).

The legacy build held no test that called one of these six handlers. Each case here is new. It calls the command
through `commands.run`, on the real registry of device identities, the real store of device labels and the engine's
database.
"""
from __future__ import annotations

import pytest

from padspan_engine import commands
from padspan_engine.const import DATA_DEVICE_REGISTRY, DATA_OBJECTS, DOMAIN, NOT_LOADED_MESSAGE
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.device_registry import DeviceRegistry
from padspan_engine.object_store import ObjectStore
from padspan_engine.storage import db, stored

TAG = "02:00:00:5A:5A:31"
PHONE = "02:00:00:5A:5A:32"
WATCH = "02:00:00:5A:5A:33"
LIST, MIGRATE, MERGE, LABEL_SET, ADD_IDENTITY, DELETE = (
    f"padspan_ha/device_registry_{verb}" for verb in ("list", "migrate", "merge", "label_set", "add_identity", "delete"))
EACH = {LIST: {}, MIGRATE: {}, MERGE: {"keep_id": "ps_a", "absorb_id": "ps_b"},
        LABEL_SET: {"padspan_id": "ps_a", "label": "Example keys"},
        ADD_IDENTITY: {"padspan_id": "ps_a", "kind": "mac", "value": TAG}, DELETE: {"padspan_id": "ps_a"}}


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


async def _engine(database, tmp_path, *, labels: bool = True):
    """An engine with its registry of device identities and, with `labels`, its store of device labels."""
    engine = Engine(database=database, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {}
    registry = DeviceRegistry(engine)
    await registry.async_load()
    engine.data[DOMAIN][DATA_DEVICE_REGISTRY] = registry
    if labels:
        store = ObjectStore(engine)
        await store.async_load()
        engine.data[DOMAIN][DATA_OBJECTS] = store
    return engine, registry


def _result(reply: messages.Reply) -> dict:
    assert reply.ok, f"the command sent no result; error={reply.code}: {reply.error}"
    return reply.result


def _refused(reply: messages.Reply) -> tuple[str, str]:
    assert not reply.ok, f"the command sent a result: {reply.result}"
    return reply.code, reply.error


@pytest.mark.parametrize("name", sorted(EACH))
async def test_each_command_with_no_registry_is_refused_with_the_legacy_code_and_sentence(database, tmp_path, name):
    engine = Engine(database=database, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {}
    assert _refused(await commands.run(engine, name, EACH[name])) == ("no_device_registry", NOT_LOADED_MESSAGE)


async def test_the_list_gives_each_saved_device_with_the_counts(database, tmp_path):
    engine, registry = await _engine(database, tmp_path)
    assert _result(await commands.run(engine, LIST, {})) == {"devices": {}, "count": 0, "labeled": 0}
    tag = registry.resolve_or_create(TAG, persist=True)
    phone = registry.resolve_or_create(PHONE, persist=True)
    registry.resolve_or_create(WATCH)                      # a device that nobody named is not in the list
    await registry.async_set_label(tag, "Example keys")
    out = _result(await commands.run(engine, LIST, {}))
    assert (out["count"], out["labeled"]) == (2, 1) and set(out["devices"]) == {tag, phone}
    assert out["devices"][tag]["label"] == "Example keys" and out["devices"][phone]["label"] is None


async def test_the_migration_takes_each_label_of_the_label_store(database, tmp_path):
    engine, registry = await _engine(database, tmp_path)
    await engine.data[DOMAIN][DATA_OBJECTS].async_set(TAG, "Example keys")
    assert _result(await commands.run(engine, MIGRATE, {})) == {"ok": True, "migrated": 1, "merged": 0, "skipped": 0,
                                                                "total_devices": 1}
    assert registry.get_label_by_key(TAG) == "Example keys"
    assert _result(await commands.run(engine, MIGRATE, {})) == {"ok": True, "migrated": 0, "merged": 0, "skipped": 1,
                                                                "total_devices": 1}


async def test_the_migration_with_no_label_store_is_refused(database, tmp_path):
    engine, _registry = await _engine(database, tmp_path, labels=False)
    assert _refused(await commands.run(engine, MIGRATE, {})) == ("no_object_store", NOT_LOADED_MESSAGE)


async def test_a_merge_moves_each_identity_and_removes_the_absorbed_device(database, tmp_path):
    engine, registry = await _engine(database, tmp_path)
    tag = registry.resolve_or_create(TAG, persist=True)
    phone = registry.resolve_or_create(PHONE, persist=True)
    await registry.async_set_label(phone, "Example phone")
    out = _result(await commands.run(engine, MERGE, {"keep_id": f" {tag} ", "absorb_id": phone}))
    assert (out["ok"], out["kept"], out["absorbed"]) == (True, tag, phone)
    assert [i["value"] for i in out["device"]["identities"]] == [TAG, PHONE]
    assert out["device"]["label"] == "Example phone" and out["device"]["merged_from"] == [phone]
    assert registry.get(phone) is None and registry.resolve(PHONE) == tag
    # A second registry reads the merge from the engine's database.
    again = DeviceRegistry(engine)
    await again.async_load()
    assert again.resolve(PHONE) == tag and again.device_count() == 1


async def test_a_merge_is_refused_for_an_empty_id_and_for_a_device_that_is_not_there(database, tmp_path):
    engine, registry = await _engine(database, tmp_path)
    tag = registry.resolve_or_create(TAG, persist=True)
    assert _refused(await commands.run(engine, MERGE, {"keep_id": tag, "absorb_id": "  "})) == (
        "invalid_ids", "Pick both devices to merge.")
    assert _refused(await commands.run(engine, MERGE, {"keep_id": tag, "absorb_id": "ps_none"})) == (
        "merge_failed", "One or both devices not found")
    assert registry.device_count() == 1


async def test_a_label_reaches_the_registry_and_each_identity_in_the_label_store(database, tmp_path):
    engine, registry = await _engine(database, tmp_path)
    labels = engine.data[DOMAIN][DATA_OBJECTS]
    tag = registry.resolve_or_create(TAG, persist=True)
    await registry.async_add_identity(tag, "mac", PHONE)
    long_label = "  " + "Example keys " * 6
    out = _result(await commands.run(engine, LABEL_SET, {"padspan_id": tag, "label": long_label}))
    label = long_label.strip()[:48]
    assert len(label) == 48 and (out["ok"], out["padspan_id"], out["label"]) == (True, tag, label)
    assert out["device"]["label"] == label.strip() and registry.get_label(tag) == label.strip()
    assert labels.get_label(TAG) == label and labels.get_label(PHONE) == label


async def test_a_label_with_no_label_store_reaches_the_registry_alone(database, tmp_path):
    engine, registry = await _engine(database, tmp_path, labels=False)
    tag = registry.resolve_or_create(TAG, persist=True)
    out = _result(await commands.run(engine, LABEL_SET, {"padspan_id": tag, "label": "Example keys"}))
    assert out["device"]["label"] == "Example keys"
    # A device that the registry does not hold gets no label and no error, as in the legacy handler.
    out = _result(await commands.run(engine, LABEL_SET, {"padspan_id": "ps_none", "label": "Example keys"}))
    assert out == {"ok": True, "padspan_id": "ps_none", "label": "Example keys", "device": None}


async def test_an_identity_joins_its_device_and_another_devices_identity_does_not(database, tmp_path):
    engine, registry = await _engine(database, tmp_path)
    tag = registry.resolve_or_create(TAG, persist=True)
    phone = registry.resolve_or_create(PHONE, persist=True)
    out = _result(await commands.run(engine, ADD_IDENTITY, {"padspan_id": tag, "kind": " mac ", "value": f" {WATCH} "}))
    assert (out["ok"], out["padspan_id"]) == (True, tag)
    assert out["device"]["identities"] == [{"kind": "mac", "value": TAG}, {"kind": "mac", "value": WATCH}]
    assert registry.resolve(WATCH) == tag
    # The phone's address belongs to the phone, so the tag does not get it.
    out = _result(await commands.run(engine, ADD_IDENTITY, {"padspan_id": tag, "kind": "mac", "value": PHONE}))
    assert len(out["device"]["identities"]) == 2 and registry.resolve(PHONE) == phone


async def test_a_delete_removes_the_device_and_refuses_one_that_is_not_there(database, tmp_path):
    engine, registry = await _engine(database, tmp_path)
    tag = registry.resolve_or_create(TAG, persist=True)
    await registry.async_set_label(tag, "Example keys")
    assert _result(await commands.run(engine, DELETE, {"padspan_id": f"{tag} "})) == {"ok": True, "padspan_id": tag}
    assert registry.get(tag) is None and registry.resolve(TAG) is None
    assert _refused(await commands.run(engine, DELETE, {"padspan_id": tag})) == (
        "not_found", "That device isn't known to PadSpan any more.")
    again = DeviceRegistry(engine)
    await again.async_load()
    assert again.device_count() == 0


async def test_a_command_with_no_id_fails_the_command_alone(database, tmp_path):
    """The bridge validates the fields. A command with a field of a wrong kind gets a reply, and the registry keeps
    its devices."""
    engine, registry = await _engine(database, tmp_path)
    tag = registry.resolve_or_create(TAG, persist=True)
    for name, data in ((DELETE, {}), (MERGE, {"keep_id": tag}), (LABEL_SET, {"padspan_id": tag, "label": 7}),
                       (ADD_IDENTITY, {"padspan_id": tag, "kind": "mac"})):
        reply = await commands.run(engine, name, data)
        assert (reply.ok, reply.code) == (False, commands.INVALID), name
    assert registry.device_count() == 1 and registry.get_label(tag) is None
