# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The object labels' and object history's commands of the engine's side (ws_objects.py).

The cases of `object_names` and of its two helpers came from the legacy files tests/test_object_names.py and
tests/test_ignored_strip.py. The case of `device_how_known` came from tests/test_device_detail_fixes.py. The cases of
`findmy_unlink` came from tests/test_findmy.py and tests/test_findmy_snapshot.py, the cases of the three label link
commands from tests/test_label_follow.py, the case of `objects_clear_history` from tests/test_big_crowd.py, and the
cases of a pack of beacons that are named and cleared from tests/test_shared_beacons.py. Each docstring of a new case
says that it is new. A case of a command calls it through `commands.run`, on the real stores and the engine's
database. The ported cases use made-up addresses and names in place of the legacy ones. An address keeps the first
byte of the legacy one where the case's rule reads it, such as a Find My tag's static random address.
"""
from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest

from padspan_engine import beacon_identity as BI
from padspan_engine.alert_rules import AlertRules
from padspan_engine import commands
from padspan_engine import findmy as F
from padspan_engine import label_follow as LF
from padspan_engine import snapshot_builder as SB
from padspan_engine import ws_objects as W
from padspan_engine.const import (DATA_ALERTS, DATA_DEVICE_REGISTRY, DATA_FABRIC, DATA_MODEL, DATA_OBJECT_HISTORY,
                                  DATA_OBJECTS, DATA_SETTINGS, DOMAIN, FINDMY_STORE_KEY, LABEL_LINKS_STORE_KEY,
                                  NOT_LOADED_MESSAGE, OBJECT_HISTORY_STORE_KEY)
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.device_registry import DeviceRegistry
from padspan_engine.object_store import ObjectStore
from padspan_engine.private_ble_resolver import PrivateBLEResolver
from padspan_engine.settings_store import DEFAULT_SETTINGS, SettingsStore
from padspan_engine.storage import db, stored
from padspan_engine.util import ha_devices
from padspan_engine.ws_common import _DATA_SNAPSHOT_CACHE
from tests.engine import test_findmy as FM
from tests.engine import test_findmy_snapshot as FS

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


# ── the commands that change data ─────────────────────────────────────

SET, DELETE, UNLINK, ANSWER, UNDO, HINT_OFF, CLEAR = (f"padspan_ha/{name}" for name in (
    "object_label_set", "object_label_delete", "findmy_unlink", "label_link_answer", "label_link_undo",
    "label_link_hint_off", "objects_clear_history"))
# Find My keys: a static random address has the first byte 0xC0 or more (findmy.is_findmy_address).
TAG_1, TAG_2 = "C1:00:00:5A:5A:41", "C2:00:00:5A:5A:42"
LINK_A, LINK_B = "02:00:00:5A:5A:81", "02:00:00:5A:5A:82"
STRANGER = "C4:00:00:5A:5A:06"
NOON = 1_800_000_000.0


def _refused(reply: messages.Reply) -> tuple[str, str]:
    assert not reply.ok, f"the command sent a result: {reply.result}"
    return reply.code, reply.error


def _cached(engine: Engine) -> None:
    """A built snapshot in the cache, where the engine's build puts it, so a case can see a command drop it."""
    engine.data[DOMAIN][_DATA_SNAPSHOT_CACHE] = (time.monotonic(), {"objects": {"list": []}})


def _dropped(engine: Engine) -> bool:
    return _DATA_SNAPSHOT_CACHE not in engine.data[DOMAIN]


def _counting(engine: Engine) -> None:
    """The opt-in report's counts on, so each `report.bump` reaches `engine.counts`."""
    engine.data[DOMAIN][DATA_SETTINGS] = SimpleNamespace(data={"telemetry_enabled": True})


# ── object_label_set and object_label_delete ──────────────────────────

async def test_a_label_is_stored_under_the_address_and_on_the_registrys_device(database, tmp_path):
    """New: a plain address in any letter case. The label goes to the store of labels and to a saved device of the
    registry, and the cached snapshot goes."""
    engine, labels, registry = await _engine(database, tmp_path)
    _cached(engine)
    out = _result(await commands.run(engine, SET, {"address": f" {KEYS.lower()} ", "label": " Example keys "}))
    pid = registry.resolve(KEYS)
    assert pid and out == {"ok": True, "address": KEYS, "label": "Example keys", "cross_stored": [KEYS], "padspan_id": pid}
    assert labels.get(KEYS)["label"] == "Example keys" and registry.get(pid)["label"] == "Example keys"
    again = DeviceRegistry(engine)
    await again.async_load()
    assert again.get_label_by_key(KEYS) == "Example keys", "the registry did not save the label"
    assert _dropped(engine)
    from padspan_engine import quiet_errors  # noqa: PLC0415
    assert quiet_errors.listing() == [], "the engine's resolver of private addresses failed"


async def test_a_label_goes_to_each_steady_key_that_the_history_knows_for_the_device(database, tmp_path):
    """New: the history cache holds the device under its IRK identity with this address. The label goes to that
    identity too, and the registry's device takes it as an identity. A random address is no steady key."""
    engine, labels, registry = await _engine(database, tmp_path)
    engine.data[DOMAIN][DATA_OBJECT_HISTORY] = {"irk:example": {"key": "irk:example", "canonical_id": "irk:example",
                                                                "address": KEYS, "all_addresses": [KEYS]}}
    out = _result(await commands.run(engine, SET, {"address": KEYS, "label": "Example keys"}))
    assert out["cross_stored"] == [KEYS, "irk:example"] and "warning" not in out
    assert labels.get("irk:example")["label"] == "Example keys"
    assert registry.resolve("irk:example") == registry.resolve(KEYS) == out["padspan_id"]


async def test_a_label_that_another_device_has_comes_back_with_a_warning(database, tmp_path):
    """New: two devices with one label merge into one Home Assistant device, so the reply warns."""
    engine, labels, _registry = await _engine(database, tmp_path)
    await labels.async_set(BAG, "Example keys")
    out = _result(await commands.run(engine, SET, {"address": KEYS, "label": "Example keys"}))
    assert out["duplicate_label_keys"] == [BAG]
    assert out["warning"] == ("Label 'Example keys' is already used by 1 other device(s). "
                              "Devices sharing a label merge into one HA device — use unique names.")


async def test_a_label_is_refused_with_no_store_no_address_or_no_label(database, tmp_path):
    """New: each refusal of the legacy handler, with its code and its sentence. A refusal leaves the cache."""
    engine, *_ = await _engine(database, tmp_path, stores=False)
    assert _refused(await commands.run(engine, SET, {"address": KEYS, "label": "A"})) == ("no_object_store", NOT_LOADED_MESSAGE)
    assert _refused(await commands.run(engine, DELETE, {"address": KEYS})) == ("no_object_store", NOT_LOADED_MESSAGE)
    engine, labels, _registry = await _engine(database, tmp_path)
    _cached(engine)
    assert _refused(await commands.run(engine, SET, {"address": "  ", "label": "A"})) == ("invalid_address", "Address is required")
    assert _refused(await commands.run(engine, SET, {"address": KEYS, "label": "  "})) == ("invalid_label", "Label is required")
    assert labels.all() == {} and not _dropped(engine)


async def test_a_label_delete_clears_the_store_the_history_and_the_registry(database, tmp_path):
    """New: the label leaves the store of labels and the registry's device, and the history row loses its name."""
    engine, labels, registry = await _engine(database, tmp_path)
    pid = _result(await commands.run(engine, SET, {"address": KEYS, "label": "Example keys"}))["padspan_id"]
    row = {"key": f"ble:{KEYS}", "address": KEYS, "user_label": "Example keys", "identified": True}
    engine.data[DOMAIN][DATA_OBJECT_HISTORY] = {f"ble:{KEYS}": row}
    _cached(engine)
    assert _result(await commands.run(engine, DELETE, {"address": KEYS.lower()})) == {"ok": True, "address": KEYS}
    assert labels.get(KEYS) is None and registry.get(pid)["label"] is None
    assert "user_label" not in row and "identified" not in row
    assert _dropped(engine)


async def test_a_label_delete_of_a_key_with_no_label_changes_nothing(database, tmp_path):
    """New: the reply names the key, and the other device keeps its label."""
    engine, labels, _registry = await _engine(database, tmp_path)
    await labels.async_set(BAG, "Example bag")
    assert _result(await commands.run(engine, DELETE, {"address": KEYS})) == {"ok": True, "address": KEYS}
    assert labels.get(BAG)["label"] == "Example bag"


# ── findmy_unlink, from tests/test_findmy.py ──────────────────────────

async def _linked_tag(database, tmp_path) -> tuple[Engine, F.FindMyBridge, stored.Store]:
    """A Find My tag whose address TAG_1 changed to TAG_2, with the bridge's real store."""
    engine, *_ = await _engine(database, tmp_path, stores=False)
    bridge = F.FindMyBridge()
    FM._change(bridge, TAG_1, TAG_2, FM._separated(1), FM._separated(1, 0x22), FM.KITCHEN, known={TAG_1: TAG_1})
    store = stored.Store(database, FINDMY_STORE_KEY)
    engine.data[DOMAIN].update({SB._FINDMY: bridge, SB._FINDMY_STORE: store})
    return engine, bridge, store


async def test_the_unlink_command_answers_for_the_objects_key(database, tmp_path):
    """From tests/test_findmy.py. The legacy case checked that the store was asked for one delayed save. Here the
    real store waits with one save, and it writes the bridge's state."""
    engine, bridge, store = await _linked_tag(database, tmp_path)
    _cached(engine)
    assert _result(await commands.run(engine, UNLINK, {"key": "ble:" + TAG_1.lower()})) == {"unlinked": TAG_2, "back_to": TAG_1}
    assert store in stored.Store.waiting and stored.flush_all() == 1
    assert await store.async_load() == bridge.to_state()
    assert _dropped(engine)
    assert _refused(await commands.run(engine, UNLINK, {"key": "ble:" + TAG_1}))[0] == "not_linked"


async def test_not_this_tag_is_counted_only_when_it_undid_a_link(database, tmp_path):
    """From tests/test_findmy.py, with the report's counts in `engine.counts`."""
    engine, _bridge, _store = await _linked_tag(database, tmp_path)
    _counting(engine)
    assert _refused(await commands.run(engine, UNLINK, {"key": "ble:" + TAG_1, "address": TAG_1})) == (
        "not_current", "That isn't the address PadSpan links to this tag now — nothing was changed")
    assert "findmy_not_this_tag" not in engine.counts
    assert _result(await commands.run(engine, UNLINK, {"key": "ble:" + TAG_1, "address": TAG_2})) == {
        "unlinked": TAG_2, "back_to": TAG_1}
    assert _refused(await commands.run(engine, UNLINK, {"key": "ble:" + TAG_1})) == (
        "not_linked", "That tag hasn't been carried to another address")
    assert engine.counts == {"findmy_not_this_tag": 1}


# ── findmy_unlink through the real snapshot build, from tests/test_findmy_snapshot.py ──

@pytest.fixture
def tag_house(monkeypatch, database):
    """The engine's Find My house of tests/engine/test_findmy_snapshot.py, with the tag named on TAG_1."""
    FS._DATABASE[:] = [database]
    return FS._make_house(monkeypatch, labels={TAG_1: "Example keys"}, followed=[TAG_1])


async def _hand_over(house):
    """The tag on TAG_1; TAG_1 goes quiet and TAG_2 starts; the link lands about 100s later."""
    await house.poll(0, FS._ads(TAG_1, FS.KITCHEN))
    await house.poll(20, FS._ads(TAG_1, FS.KITCHEN, age=21) + FS._ads(TAG_2, FS.KITCHEN, key_byte=0x22))
    return await house.poll(100, FS._ads(TAG_1, FS.KITCHEN, age=101) + FS._ads(TAG_2, FS.KITCHEN, key_byte=0x22))


async def test_an_unlink_sticks_through_the_history_cache(tag_house):
    await _hand_over(tag_house)
    # The row on screen is the tag's live address TAG_2.
    out = _result(await commands.run(tag_house.engine, UNLINK, {"key": "ble:" + TAG_1, "address": TAG_2}))
    assert out == {"unlinked": TAG_2, "back_to": TAG_1}
    cached = tag_house.engine.data[DOMAIN][DATA_OBJECT_HISTORY].get("ble:" + TAG_1) or {}
    assert TAG_2 not in (cached.get("all_addresses") or []) and "current_address" not in cached
    for t in (160, 400):
        objs, xref = await tag_house.poll(t, FS._ads(TAG_1, FS.KITCHEN, age=t + 1) + FS._ads(TAG_2, FS.KITCHEN, key_byte=0x22))
        assert "ble:" + TAG_2 in objs and FS._claimants(objs, TAG_2) == ["ble:" + TAG_2], t
        assert (xref[TAG_2] or {}).get("key") == "ble:" + TAG_2


async def test_unlink_refuses_only_the_address_on_screen(tag_house):
    await _hand_over(tag_house)
    reply = await commands.run(tag_house.engine, UNLINK, {"key": "ble:" + TAG_1, "address": TAG_1})
    assert _refused(reply)[0] == "not_current" and tag_house.bridge.tags[TAG_1]["addr"] == TAG_2


# ── the label link commands, from tests/test_label_follow.py ──────────

async def _asked(database, tmp_path) -> tuple[Engine, LF.LabelLinks, stored.Store]:
    """An engine whose name links hold one open question: is LINK_B the device first heard on LINK_A? The links'
    store is the real one on the engine's database."""
    engine, *_ = await _engine(database, tmp_path, stores=False)
    _counting(engine)
    links = LF.LabelLinks({"asks": {LINK_A: {"a": LINK_B, "why": "gap", "ts": NOON}}})
    store = stored.Store(database, LABEL_LINKS_STORE_KEY)
    engine.data[DOMAIN].update({SB._LABEL_LINKS: links, SB._LABEL_LINKS_STORE: store})
    return engine, links, store


async def _saved(store: stored.Store) -> dict:
    """What the links' store holds once its delayed save is written."""
    assert store in stored.Store.waiting, "the command asked for no save"
    store.flush()
    return await store.async_load()


async def test_a_no_through_the_websocket_is_saved_with_the_links(database, tmp_path):
    """From tests/test_label_follow.py. The legacy case replaced the counter and the drop of the cache. Here both run."""
    engine, links, store = await _asked(database, tmp_path)
    _cached(engine)
    out = _result(await commands.run(engine, ANSWER, {"key": f"ble:{LINK_A}", "address": LINK_B, "same": False}))
    assert out["same"] is False
    saved = await _saved(store)
    assert LF.LabelLinks(saved).quiet[LINK_A] == links.quiet[LINK_A] and saved["refused"][LINK_A] == [LINK_B]
    assert engine.counts == {"label_link_no": 1} and _dropped(engine)


async def test_the_websocket_answers_and_the_report_counts(database, tmp_path):
    """From tests/test_label_follow.py, with the report's counts in `engine.counts` in place of a replaced counter.
    Each command that changes the links drops the cached snapshot."""
    engine, links, store = await _asked(database, tmp_path)
    _cached(engine)
    out = _result(await commands.run(engine, ANSWER, {"key": f"ble:{LINK_A}", "address": LINK_B.lower(), "same": True}))
    assert out["current"] == LINK_B and links.current(LINK_A) == LINK_B and engine.counts == {"label_link_yes": 1}
    assert _dropped(engine)
    _cached(engine)
    out = _result(await commands.run(engine, UNDO, {"key": f"ble:{LINK_A}"}))
    assert out["current"] == LINK_A and links.current(LINK_A) == LINK_A and engine.counts["label_link_undone"] == 1
    assert _dropped(engine)
    assert _refused(await commands.run(engine, UNDO, {"key": f"ble:{LINK_A}"})) == (
        "not_linked", "That device isn't linked to another address")
    assert _refused(await commands.run(engine, ANSWER, {"key": f"ble:{LINK_A}", "address": LINK_B, "same": False})) == (
        "not_open", "That question isn't open any more")
    _cached(engine)
    assert _result(await commands.run(engine, HINT_OFF, {"key": f"ble:{LINK_A}"})) == {"ok": True}
    assert LINK_A in links.hint_off and _dropped(engine)
    assert (await _saved(store))["hint_off"] == [LINK_A]


async def test_the_name_links_load_from_their_store_when_the_engine_holds_none(database, tmp_path):
    """New: with no links in memory, the command loads them from the engine's database, as the build does."""
    engine, *_ = await _engine(database, tmp_path, stores=False)
    await stored.Store(database, LABEL_LINKS_STORE_KEY).async_save(
        LF.LabelLinks({"asks": {LINK_A: {"a": LINK_B, "why": "gap", "ts": NOON}}}).to_state())
    out = _result(await commands.run(engine, ANSWER, {"key": LINK_A.lower(), "address": LINK_B, "same": True}))
    assert out == {"same": True, "current": LINK_B}
    assert engine.data[DOMAIN][SB._LABEL_LINKS].current(LINK_A) == LINK_B


# ── objects_clear_history ─────────────────────────────────────────────

def _row(addr: str, **extra) -> dict:
    return {"key": "ble:" + addr, "kind": "ble", "address": addr, "name": addr, "rssi": -82, **extra}


async def test_clearing_the_history_lets_go_of_what_was_kept_about_its_rows(database, tmp_path):
    """From tests/test_big_crowd.py, which ran the factory reset in the same case. The factory reset's half stays
    there."""
    engine, *_ = await _engine(database, tmp_path, stores=False)
    dom = engine.data[DOMAIN]
    dom[DATA_OBJECT_HISTORY] = {"ble:" + STRANGER: _row(STRANGER)}
    for k in SB._HISTORY_MEMOS:
        dom[k] = {"kept": True}
    dom[SB._HELD_LOG] = log = {"seq": 3, "events": [], "cur": {"ble:" + STRANGER: 1.0}}
    _result(await commands.run(engine, CLEAR, {}))
    assert not set(SB._HISTORY_MEMOS) & set(dom)
    # The log stays; the next build starts it again (a new epoch): a screen asks again.
    assert dom[SB._HELD_LOG] is log


async def test_clearing_the_history_keeps_each_labelled_and_followed_device_and_saves_at_once(database, tmp_path):
    """New: a row with a label in the store or on itself, or followed, stays. The rest goes, the cache is written to
    the engine's database at once, without the smoothing's fields, and the cached snapshot goes."""
    engine, labels, _registry = await _engine(database, tmp_path)
    await labels.async_set(KEYS, "Example keys")
    engine.data[DOMAIN][DATA_SETTINGS] = SimpleNamespace(data={"followed_addrs": [BAG.lower()]})
    history = {"ble:" + KEYS: _row(KEYS, _smoothed=1.0), "ble:" + BAG: _row(BAG, _stale=True),
               "ble:" + LINK_A: _row(LINK_A, user_label="Example bag"), "ble:" + STRANGER: _row(STRANGER)}
    engine.data[DOMAIN][DATA_OBJECT_HISTORY] = history
    _cached(engine)
    assert _result(await commands.run(engine, CLEAR, {})) == {"ok": True, "removed": 1, "kept": 3}
    assert set(history) == {"ble:" + KEYS, "ble:" + BAG, "ble:" + LINK_A}
    saved = await stored.Store(database, OBJECT_HISTORY_STORE_KEY).async_load()
    assert saved == {"ble:" + KEYS: _row(KEYS), "ble:" + BAG: _row(BAG), "ble:" + LINK_A: _row(LINK_A, user_label="Example bag")}
    assert _dropped(engine)


async def test_clearing_an_empty_history_removes_nothing(database, tmp_path):
    """New: with no history the reply counts nothing, and the legacy handler returned before it dropped the cache."""
    engine, *_ = await _engine(database, tmp_path)
    _cached(engine)
    assert _result(await commands.run(engine, CLEAR, {})) == {"ok": True, "removed": 0, "kept": 0}
    assert not _dropped(engine)


# ── a pack of beacons through the real snapshot build, from tests/test_shared_beacons.py ──
#
# The legacy file's House, on the engine: the real store of labels and the real registry on the engine's database,
# and the engine's snapshot build, poll by poll. Each address keeps the legacy first byte 0x48: a maker's prefix that
# also looks like a private address (top bits 01).

PACK_T0 = 1_800_000_000.0
POLL = 5.0
FACTORY = "e2c56db5-dffb-48d2-b060-d0f5a71096e0"        # a maker's default, shared by many beacons
OWN = "0a1b2c3d-0000-4000-8000-00000000beef"            # a beacon's own
PACK_ID = f"ibeacon:{FACTORY}:5:6"
PA, PB, PC = (f"48:00:00:5A:5A:0{i}" for i in range(1, 4))
ROOMS = {"kit": "Kitchen", "off": "Office", "hall": "Hall", "bed": "Bedroom"}
AT = {PA: {"kit": -50, "hall": -80}, PB: {"off": -52, "hall": -78}, PC: {"hall": -55, "kit": -82}}
PROVEN_BY = 700.0       # seconds: ten minutes of both being heard, and a little
# An Eddystone-UID frame, the same from every beacon of the pack.
_UID_FRAME = " ".join(["0x00", "0xE8"] + ["0x41"] * 10 + ["0x42"] * 6)


def _ib(uuid: str, major: int, minor: int, tx: int = -59) -> str:
    raw = bytes([2, 0x15]) + bytes.fromhex(uuid.replace("-", "")) + major.to_bytes(2, "big") + minor.to_bytes(2, "big")
    return " ".join(f"0x{b:02X}" for b in raw + tx.to_bytes(1, "big", signed=True))


class _Air:
    """Who sends what, and when: `period` seconds apart from `on` until `off`."""

    def __init__(self) -> None:
        self.senders: list[dict] = []

    def add(self, mac, at, ident=(FACTORY, 5, 6), *, on=0.0, off=1e12, period=1.0, said=None, name="", eddystone_first=0.0):
        self.senders.append({"mac": mac, "at": at, "ident": ident, "on": on, "off": off, "period": period,
                             "said": said, "name": name, "eddy": eddystone_first})
        return self.senders[-1]

    def adverts(self, t: float) -> list[dict]:
        out = []
        for s in self.senders:
            last_t = min(t, s["off"])
            if last_t < s["on"]:
                continue
            age = t - (s["on"] + ((last_t - s["on"]) // s["period"]) * s["period"])
            if age > 14400:
                continue
            sent_id = t - s["on"] >= s["eddy"]
            for source, rssi in s["at"].items():
                out.append({"address": s["mac"], "source": source, "rssi": rssi, "age_s": age, "name": s["name"],
                            "manufacturer_data": {"76": _ib(*s["ident"])} if sent_id and s["ident"] else {},
                            "service_data": {} if sent_id else {"0000feaa-0000-1000-8000-00805f9b34fb": _UID_FRAME},
                            "service_uuids": [], "connectable": False, "address_type": s["said"]})
        newest: dict = {}       # one row for each address and receiver, as Home Assistant keeps them
        for a in sorted(out, key=lambda a: a["age_s"]):
            newest.setdefault((a["address"], a["source"]), a)
        return list(newest.values())


class _PackHouse:
    """The engine with its stores loaded from its database, and a snapshot build at each poll."""

    def __init__(self, monkeypatch, database, data_dir, *, labels=None, registry=None) -> None:
        self.air, self.t = _Air(), 0.0
        monkeypatch.setattr(time, "time", lambda: PACK_T0 + self.t)
        monkeypatch.setattr(time, "monotonic", lambda: 1000.0 + self.t)
        self.monkeypatch, self.loop = monkeypatch, asyncio.new_event_loop()
        engine = self.engine = Engine(database=database, data_dir=data_dir)
        labels_store, registry_store = ObjectStore(engine), DeviceRegistry(engine)
        for store in (labels_store, registry_store):
            self.loop.run_until_complete(store.async_load())
        for key, label in (labels or {}).items():
            self.loop.run_until_complete(labels_store.async_set(key, label))
        if registry:
            registry_store._devices.update(registry)
            registry_store._rebuild_index()
        settings = SimpleNamespace(data={**DEFAULT_SETTINGS, "mac_rotation_bridging": True, "followed_addrs": []})
        settings.get = lambda k, d=None: settings.data.get(k, d)

        async def _set(**kw):
            settings.data = {**settings.data, **kw}
        settings.async_set = _set
        pins: dict = {}
        model = SimpleNamespace(beacon_positions_m=lambda: dict(pins))

        async def _pin(key, x_m, y_m, floor_id, room="", kind="", label="", map_id=None, **_kw):
            pins[key] = {"x_m": x_m, "y_m": y_m, "floor_id": floor_id, "room": room, "kind": kind, "label": label}

        async def _unpin(key):
            pins.pop(key, None)
        model.async_set_beacon_position_m, model.async_remove_beacon_position_m = _pin, _unpin
        engine.data[DOMAIN] = {DATA_SETTINGS: settings, DATA_OBJECTS: labels_store, DATA_DEVICE_REGISTRY: registry_store,
                               DATA_FABRIC: SimpleNamespace(data={"beacon_positions_m": pins}), DATA_MODEL: model,
                               DATA_ALERTS: AlertRules()}
        resolver = PrivateBLEResolver(engine)

        async def _res(_e):
            return resolver
        bl = SimpleNamespace(
            known_type=lambda _a: None,
            get_snapshot=lambda max_ads=5000, max_age_s=14400: {
                "radios": [{"source": s, "name": s, "area_name": r} for s, r in ROOMS.items()],
                "advertisements": sorted((r for r in self.air.adverts(self.t) if r["age_s"] <= max_age_s),
                                         key=lambda r: r["age_s"]),
                "diag": {"ok": True, "errors": []}})
        monkeypatch.setattr(SB, "get_bluetooth_live", lambda _e: bl)
        monkeypatch.setattr(SB, "_get_ble_resolver", _res)

    labels = property(lambda self: self.engine.data[DOMAIN][DATA_OBJECTS].all())
    settings = property(lambda self: self.engine.data[DOMAIN][DATA_SETTINGS].data)

    def at(self, t: float) -> dict:
        """One poll at `t` seconds: {object key: object}."""
        self.t = t
        snap = self.loop.run_until_complete(SB._build_live_snapshot(self.engine))
        diag = snap["objects"]["summary"]["resolver"]
        assert not diag["errors"], diag["errors"]
        return {o["key"]: o for o in snap["objects"]["list"]}

    def run(self, start: float, end: float, step: float = POLL) -> dict:
        t, objs = start, {}
        while t <= end:
            objs = self.at(t)
            t += step
        return objs

    def label(self, address: str, label: str | None) -> None:
        """The panel's own command: name a device, or (None) take its name away. No address resolves to an IRK."""
        async def _res(_e):
            return SimpleNamespace(resolve_address=lambda _a: None)
        self.monkeypatch.setattr("padspan_engine.private_ble_resolver.get_resolver", _res)
        name, data = (SET, {"address": address, "label": label}) if label else (DELETE, {"address": address})
        _result(self.loop.run_until_complete(commands.run(self.engine, name, data)))


@pytest.fixture
def pack_house(monkeypatch, database, tmp_path):
    made = []

    def _make(**kw):
        made.append(_PackHouse(monkeypatch, database, tmp_path / "data", **kw))
        return made[-1]
    yield _make
    for h in made:
        h.loop.close()


def _of(objs: dict, ident: str = PACK_ID) -> dict:
    """The objects of one beacon id, whatever their keys."""
    return {k: o for k, o in objs.items() if k == ident or k.startswith(ident + ":")}


def _pack(air: _Air, macs, ident=(FACTORY, 5, 6), **kw) -> None:
    for i, m in enumerate(macs):
        air.add(m, AT[m], ident, on=i * 0.13, **kw)


@pytest.mark.parametrize("by_address", [True, False], ids=["in Bluetooth, by address", "elsewhere, by its key"])
def test_a_name_on_the_address_and_on_the_key_is_one_name(pack_house, by_address) -> None:
    """Renamed or cleared under one of them, the other one's old name came back. The legacy case wrote the
    registry's device and restarted the house; here the house starts with it."""
    h = pack_house(labels={PA: "Toolbox", f"{PACK_ID}:{PA}": "Toolbox", PB: "Wash bag"},
                   registry={"ps_00000000000a": {"padspan_id": "ps_00000000000a", "label": "Toolbox",
                                                 "identities": [{"kind": "mac", "value": PA}]}})
    _pack(h.air, (PA, PB), said="public")
    key = f"{PACK_ID}:{PA}"
    assert h.run(0, 10)[key]["user_label"] == "Toolbox"
    h.label(PA if by_address else key, "Big box")
    assert h.run(15, 20)[key]["user_label"] == "Big box"
    h.label(PA if by_address else key, None)
    objs = h.run(25, 30)
    assert not objs[key].get("user_label") and objs[f"{PACK_ID}:{PB}"]["user_label"] == "Wash bag"


def test_naming_one_beacon_never_names_the_pack(pack_house) -> None:
    """The panel names by address; the history still holds the merged object,
    which claims every address of the pack."""
    h = pack_house()
    _pack(h.air, (PA, PB), (OWN, 5, 6), said="public")
    key = f"ibeacon:{OWN}:5:6"
    h.run(0, PROVEN_BY)
    dom = h.engine.data[DOMAIN]
    dom[DATA_OBJECT_HISTORY][key] = {"key": key, "kind": "ibeacon", "address": key, "ibeacon_uuid": OWN,
                                     "ibeacon_major": 5, "ibeacon_minor": 6, "all_addresses": [PA, PB]}
    cache = dom[DATA_OBJECT_HISTORY]
    dom[DATA_OBJECT_HISTORY] = {key: cache[key], **cache}       # found first
    h.label(PA, "Toolbox")
    assert key.upper() not in h.labels
    objs = h.run(PROVEN_BY + POLL, PROVEN_BY + 2 * POLL)
    assert objs[f"{key}:{PA}"]["user_label"] == "Toolbox" and not objs[f"{key}:{PB}"].get("user_label")


def test_a_beacon_on_a_private_looking_address_joins_the_pack_once_it_has_kept_it(pack_house) -> None:
    """One that a radio calls random, with a private address's top bits, that
    comes after the proof: it stayed "whoever else sends this id" for ever. It
    takes three hours, longer than anything keeps an address it changes."""
    late = "4C:00:00:5A:5A:50"
    h = pack_house()
    h.air.add(PA, AT[PA], said="public", period=4.0)
    h.air.add(PB, AT[PB], said="public", period=4.0, on=1.0)
    h.run(0, PROVEN_BY)
    h.air.add(late, AT[PC], said="random", period=4.0, on=1000.0)
    rest = f"{PACK_ID}:{BI.CHANGING}"
    objs = h.run(1010, 1000 + 2.9 * 3600, step=30)
    assert _of(objs).keys() == {f"{PACK_ID}:{PA}", f"{PACK_ID}:{PB}", rest}
    h.label(rest, "Cup")
    h.settings["followed_addrs"].append(rest.upper())
    objs = h.run(1000 + 2.95 * 3600, 1000 + 3.2 * 3600, step=30)
    assert _of(objs).keys() == {f"{PACK_ID}:{PA}", f"{PACK_ID}:{PB}", f"{PACK_ID}:{late}"}
    assert objs[f"{PACK_ID}:{late}"]["user_label"] == "Cup"
    assert h.settings["followed_addrs"] == [f"{PACK_ID}:{late}".upper()]


# ── fields of a wrong kind ────────────────────────────────────────────

@pytest.mark.parametrize("name,data", [(NAMES, {}), (NAMES, {"keys": KEYS}), (HOW_KNOWN, {}),
                                       (HOW_KNOWN, {"object": [KEYS]}),
                                       (ANSWER, {"key": LINK_A, "address": LINK_B}),
                                       (ANSWER, {"key": LINK_A, "same": True}),
                                       (ANSWER, {"key": LINK_A, "address": LINK_B, "same": "yes"})])
async def test_a_field_of_a_wrong_kind_fails_the_command_alone(database, tmp_path, name, data):
    """New: the bridge validates the fields. A field that the legacy schema requires, and that is missing or of a
    wrong kind, gets the reply `invalid_format`."""
    engine, *_ = await _engine(database, tmp_path)
    reply = await commands.run(engine, name, data)
    assert (reply.ok, reply.code) == (False, commands.INVALID)


@pytest.mark.parametrize("name,data,refusal", [
    (SET, {"label": "Example keys"}, ("invalid_address", "Address is required")),
    (SET, {"address": KEYS}, ("invalid_label", "Label is required")),
    (UNLINK, {}, ("not_linked", "That tag hasn't been carried to another address")),
    (UNDO, {}, ("not_linked", "That device isn't linked to another address")),
    (ANSWER, {"address": LINK_B, "same": True}, ("not_open", "That question isn't open any more")),
])
async def test_an_absent_field_that_the_schema_does_not_require_gets_the_legacy_handlers_own_answer(database, tmp_path, name, data,
                                                                                                    refusal):
    """New. The legacy schema names the address, the label and the key of these commands with a plain key, which the
    validation library takes as not required. So the legacy handler answered an absent one itself, and the engine's
    handler gives that answer, never `invalid_format`. No such command drops the cached snapshot."""
    engine, *_ = await _engine(database, tmp_path)
    engine.data[DOMAIN][_DATA_SNAPSHOT_CACHE] = (0.0, {})
    reply = await commands.run(engine, name, data)
    assert (reply.ok, reply.code, reply.error) == (False, *refusal)
    assert _DATA_SNAPSHOT_CACHE in engine.data[DOMAIN]


async def test_a_label_delete_with_no_address_answers_as_the_legacy_handler_did(database, tmp_path):
    """New. The legacy handler of `object_label_delete` held no refusal for an absent address: it answered with the
    empty address, and it removed no label."""
    engine, *_ = await _engine(database, tmp_path)
    labels = engine.data[DOMAIN][DATA_OBJECTS]
    await labels.async_set(KEYS, "Example keys")
    assert (await commands.run(engine, DELETE, {})).result == {"ok": True, "address": ""}
    assert labels.get_label(KEYS) == "Example keys"
