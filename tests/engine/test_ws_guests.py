# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The guest tags' commands of the engine's side (ws_guests.py).

The first case came from the legacy file tests/test_guest_tags.py, which called the handler of `guest_session_start`
with the guest tags off. Each other case is new: the legacy build held no other test that called one of the six
handlers. A case calls the command through `commands.run`, with the real store of the guests, the real registry of
device identities and the engine's database.
"""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from padspan_engine import commands
from padspan_engine import guest_tags as G
from padspan_engine import ws_guests as W
from padspan_engine.const import DATA_DEVICE_REGISTRY, DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.device_registry import DeviceRegistry
from padspan_engine.storage import db, stored
from padspan_engine.ws_common import _DATA_SNAPSHOT_CACHE

TAG = "02:00:00:5A:5A:51"
OTHER = "02:00:00:5A:5A:52"
MARK, UNMARK, START, UPDATE, END, FORGET = (f"padspan_ha/guest_{name}" for name in (
    "tag_mark", "tag_unmark", "session_start", "session_update", "session_end", "session_forget"))
EACH = {MARK: {"key": TAG}, UNMARK: {"pid": "ps_1"}, START: {"pid": "ps_1", "name": "A"},
        UPDATE: {"session": "gs_1"}, END: {"session": "gs_1"}, FORGET: {"session": "gs_1"}}


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _engine(database, tmp_path, *, on: bool = True, objects: list[dict] | None = None) -> Engine:
    """An engine with the guest tags on or off, and a live snapshot that holds `objects`. The snapshot stands in the
    cache where the engine's build puts it, so a command reads it as it reads a build."""
    engine = Engine(database=database, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {
        DATA_SETTINGS: SimpleNamespace(data={"guest_tags_enabled": on, "telemetry_enabled": True}),
        _DATA_SNAPSHOT_CACHE: (time.monotonic(), {"objects": {"list": list(objects or [])}}),
    }
    return engine


async def _lent(database, tmp_path) -> tuple[Engine, G.GuestStore, dict]:
    """An engine with one guest tag and one stay that runs on it."""
    engine = _engine(database, tmp_path)
    store = await G.async_get_store(engine)
    store.mark("ps_1", "Guest tag 1", [TAG], "ibeacon", time.time())
    stay = _result(await commands.run(engine, START, {"pid": "ps_1", "name": "Example Guest"}))["session"]
    engine.bus.take()
    return engine, store, stay


def _result(reply: messages.Reply) -> dict:
    assert reply.ok, f"the command sent no result; error={reply.code}: {reply.error}"
    return reply.result


def _refused(reply: messages.Reply) -> tuple[str, str]:
    assert not reply.ok, f"the command sent a result: {reply.result}"
    return reply.code, reply.error


@pytest.mark.parametrize("name", sorted(EACH))
async def test_the_commands_refuse_while_off(database, tmp_path, name):
    """From the legacy case `test_the_commands_refuse_while_off_and_changes_are_admin_only`, which called
    `guest_session_start` alone. The access rule of that case stays with the legacy handlers' decorators."""
    engine = _engine(database, tmp_path, on=False)
    assert _refused(await commands.run(engine, name, EACH[name])) == (W.OFF_CODE, W.OFF_MESSAGE)
    assert G.store_if_loaded(engine) is None, "a refused command made the store"


async def test_a_labelled_device_becomes_a_guest_tag_with_an_identity_of_the_registry(database, tmp_path):
    obj = {"key": TAG, "user_label": " Guest tag 1 ", "address": TAG, "canonical_id": "ibeacon:example",
           "all_addresses": [TAG, OTHER], "kind": "ibeacon"}
    engine = _engine(database, tmp_path, objects=[obj, {"key": OTHER}])
    registry = DeviceRegistry(engine)
    await registry.async_load()
    engine.data[DOMAIN][DATA_DEVICE_REGISTRY] = registry
    tag = _result(await commands.run(engine, MARK, {"key": f" {TAG} "}))["tag"]
    pid = registry.resolve(TAG)
    assert pid and pid.startswith("ps_") and registry.get(pid) is not None, "the registry did not save the identity"
    assert (tag["pid"], tag["label"], tag["key"], tag["kind"]) == (pid, "Guest tag 1", TAG, "ibeacon")
    assert tag["keys"] == sorted({TAG, OTHER, "ibeacon:example"})
    assert (await G.async_get_store(engine)).tags() == {pid: tag}
    assert engine.counts.get("guest_tag_marked") == 1


async def test_a_device_with_no_label_or_no_identity_is_no_guest_tag(database, tmp_path):
    objects = [{"key": TAG, "user_label": "  "}, {"key": OTHER, "user_label": "Guest tag 2"}]
    engine = _engine(database, tmp_path, objects=objects)
    not_labelled = ("not_labelled", "Give the tag a name first (Devices → Rename), then use it as a guest tag.")
    assert _refused(await commands.run(engine, MARK, {"key": TAG})) == not_labelled
    assert _refused(await commands.run(engine, MARK, {"key": "02:00:00:5A:5A:59"})) == not_labelled
    # The engine holds no registry here, and the device's record names no identity.
    assert _refused(await commands.run(engine, MARK, {"key": OTHER})) == (
        "no_identity", "PadSpan has no steady identity for this device yet.")
    assert (await G.async_get_store(engine)).tags() == {} and "guest_tag_marked" not in engine.counts


async def test_a_tag_that_is_lent_stays_a_tag_until_the_stay_ends(database, tmp_path):
    engine, store, stay = await _lent(database, tmp_path)
    assert _refused(await commands.run(engine, UNMARK, {"pid": "ps_1"})) == (
        "busy", "This tag is lent to a guest; end the stay first.")
    _result(await commands.run(engine, END, {"session": stay["id"]}))
    assert _result(await commands.run(engine, UNMARK, {"pid": "ps_1"})) == {"removed": True}
    assert _result(await commands.run(engine, UNMARK, {"pid": "ps_1"})) == {"removed": False}
    assert store.tags() == {}


async def test_a_stay_starts_with_its_event_and_reaches_the_engines_database(database, tmp_path):
    engine = _engine(database, tmp_path)
    store = await G.async_get_store(engine)
    store.mark("ps_1", "Guest tag 1", [TAG], "ibeacon", time.time())
    end_at = time.time() + 86400
    out = _result(await commands.run(engine, START, {
        "pid": "ps_1", "name": " Example Guest ", "end_at": end_at, "off_limits": ["Office"], "quiet": "22:00-07:00",
        "counts_home": True}))["session"]
    assert (out["pid"], out["name"], out["tag"], out["end_planned"], out["ended"]) == (
        "ps_1", "Example Guest", "Guest tag 1", end_at, None)
    assert out["opts"] == {"off_limits": ["Office"], "notify_arrive": True, "notify_leave": True, "notify_target": "",
                           "quiet": "22:00-07:00", "counts_home": True}
    events = engine.bus.take()
    assert [(e.type, e.data) for e in events] == [("padspan_ha_guest", {
        "type": "started", "session": out["id"], "guest": "Example Guest", "tag": "Guest tag 1"})]
    assert engine.counts.get("guest_session_started") == 1
    again = G.GuestStore(engine)
    await again.async_load()
    assert again.sessions()[out["id"]]["name"] == "Example Guest" and again.tags()["ps_1"]["label"] == "Guest tag 1"


async def test_a_stay_does_not_start_for_a_fault_in_its_fields_or_in_its_tag(database, tmp_path):
    engine = _engine(database, tmp_path)
    store = await G.async_get_store(engine)
    store.mark("ps_1", "Guest tag 1", [TAG], "ibeacon", time.time())
    base = {"pid": "ps_1", "name": "Example Guest"}
    assert _refused(await commands.run(engine, START, {**base, "quiet": "late"})) == (
        "invalid_format", "Quiet hours are HH:MM-HH:MM.")
    for end_at in (time.time() - 60, time.time() + 367 * 86400):
        assert _refused(await commands.run(engine, START, {**base, "end_at": end_at})) == (
            "invalid_format", "The end must be in the next year.")
    assert _refused(await commands.run(engine, START, {**base, "pid": "ps_none"})) == (
        "refused", "That device is not a guest tag.")
    assert _refused(await commands.run(engine, START, {**base, "name": "  "})) == ("refused", "A guest name is needed.")
    assert store.sessions() == {} and engine.bus.take() == [] and "guest_session_started" not in engine.counts
    _result(await commands.run(engine, START, base))
    assert _refused(await commands.run(engine, START, base)) == ("refused", "This tag is already lent to a guest.")


async def test_an_update_changes_the_name_the_end_and_the_options_of_a_running_stay(database, tmp_path):
    engine, store, stay = await _lent(database, tmp_path)
    end_at = time.time() + 3600
    out = _result(await commands.run(engine, UPDATE, {"session": stay["id"], "name": "Example Visitor", "end_at": end_at,
                                                      "notify_leave": False}))["session"]
    assert (out["name"], out["end_planned"], out["opts"]["notify_leave"], out["opts"]["notify_arrive"]) == (
        "Example Visitor", end_at, False, True)
    # A null end removes the planned end, and a message with no end leaves it.
    out = _result(await commands.run(engine, UPDATE, {"session": stay["id"], "counts_home": True}))["session"]
    assert out["end_planned"] == end_at and out["opts"]["counts_home"] is True
    out = _result(await commands.run(engine, UPDATE, {"session": stay["id"], "end_at": None}))["session"]
    assert out["end_planned"] is None
    assert _refused(await commands.run(engine, UPDATE, {"session": stay["id"], "end_at": time.time() + 367 * 86400})) == (
        "invalid_format", "The end must be in the next year.")
    assert _refused(await commands.run(engine, UPDATE, {"session": stay["id"], "quiet": "late"})) == (
        "invalid_format", "Quiet hours are HH:MM-HH:MM.")
    assert _refused(await commands.run(engine, UPDATE, {"session": "gs_none", "name": "A"})) == (
        "refused", "No such stay running.")
    assert engine.bus.take() == [], "an update fired an event, and the legacy handler fired none"


async def test_an_end_keeps_the_stay_with_its_event_and_a_forget_removes_it(database, tmp_path):
    engine, store, stay = await _lent(database, tmp_path)
    assert _refused(await commands.run(engine, FORGET, {"session": stay["id"]})) == (
        "refused", "End the stay before forgetting it.")
    out = _result(await commands.run(engine, END, {"session": stay["id"]}))["session"]
    assert out["ended"] is not None and out["end_how"] == "manual" and out["name"] == "Example Guest"
    events = engine.bus.take()
    assert [(e.type, e.data) for e in events] == [("padspan_ha_guest", {
        "type": "ended", "session": stay["id"], "guest": "Example Guest", "tag": "Guest tag 1", "how": "manual"})]
    assert engine.counts.get("guest_session_ended") == 1
    assert _refused(await commands.run(engine, END, {"session": stay["id"]})) == ("refused", "No such stay running.")
    # A forget works with the guest tags off while the store is loaded, as in the legacy handler.
    engine.data[DOMAIN][DATA_SETTINGS].data["guest_tags_enabled"] = False
    assert _result(await commands.run(engine, FORGET, {"session": stay["id"]})) == {"forgotten": True}
    assert _result(await commands.run(engine, FORGET, {"session": stay["id"]})) == {"forgotten": False}
    again = G.GuestStore(engine)
    await again.async_load()
    assert again.sessions() == {}


async def test_a_command_with_a_field_of_a_wrong_kind_fails_the_command_alone(database, tmp_path):
    """The bridge validates the fields. A field of a wrong kind gets a reply, and the store keeps its data."""
    engine, store, stay = await _lent(database, tmp_path)
    for name, data in ((START, {"pid": "ps_1"}), (START, {"pid": "ps_1", "name": "A", "end_at": "soon"}),
                       (UPDATE, {"session": stay["id"], "end_at": "soon"}), (END, {}), (FORGET, {"session": 7}),
                       (UNMARK, {}), (MARK, {})):
        reply = await commands.run(engine, name, data)
        assert (reply.ok, reply.code) == (False, commands.INVALID), (name, data)
    assert list(store.sessions()) == [stay["id"]] and store.sessions()[stay["id"]]["ended"] is None


# ── The two reads that the topic `guests` gives (guests_here, guests_get) ────
# The cases of guests_here came from the legacy file tests/test_atlas_visitors.py, and the case of guests_get from
# tests/test_guest_lend_target.py. The legacy cases called the websocket handlers with a connection, whose user said
# whether the reader is an administrator. A case here calls the engine's function, and gives it the role.

T0 = 2_000_000_000.0
PIXEL, OTHER = "notify.mobile_app_pixel", "notify.mobile_app_other"


async def _visited(database, tmp_path, **settings):
    """Three guest tags with a stay each: one guest in the Kitchen, one here with no room yet, and one who is out."""
    engine = _engine(database, tmp_path)
    engine.data[DOMAIN][DATA_SETTINGS].data.update({"guest_retention_days": 30, **settings})
    gs = await G.async_get_store(engine)
    gs.mark("ps_1", "Guest tag 1", ["ble:aa"], "ibeacon", T0)
    gs.mark("ps_2", "Example phone", ["irk:bb"], "private_ble", T0)
    gs.mark("ps_3", "Guest tag 3", ["ble:cc"], "ibeacon", T0)
    last = gs.start("ps_1", "visitor z", T0, None, {})
    first = gs.start("ps_2", "Visitor J", T0, None, {})
    gone = gs.start("ps_3", "Visitor B", T0, None, {})
    last["live"] = {"present": True, "room": "Kitchen"}
    first["live"] = {"present": True, "room": None}
    gone["live"] = {"present": False, "room": "Den"}
    return engine, gs


async def test_each_visitor_here_with_their_room_by_name_and_nobody_who_is_out(database, tmp_path):
    engine, _gs = await _visited(database, tmp_path)
    assert W.guests_here(engine, True) == {"enabled": True, "here": [{"name": "Visitor J", "room": None},
                                                                  {"name": "visitor z", "room": "Kitchen"}]}


async def test_an_ended_stay_is_not_listed(database, tmp_path):
    engine, gs = await _visited(database, tmp_path)
    first = next(s for s in gs.active() if s["name"] == "Visitor J")
    gs.end(first["id"], T0 + 100)
    assert [v["name"] for v in W.guests_here(engine, True)["here"]] == ["visitor z"]


def test_guests_off_lists_nobody_and_makes_no_store(database, tmp_path):
    engine = _engine(database, tmp_path, on=False)
    assert W.guests_here(engine, True) == {"enabled": False, "here": []}
    assert G.DATA_GUESTS not in engine.data[DOMAIN]


async def test_guests_here_names_only_an_admin_when_on(database, tmp_path):
    engine, _gs = await _visited(database, tmp_path, enhanced_security=True)
    assert W.guests_here(engine, False) == {"enabled": True, "here": []}
    assert len(W.guests_here(engine, True)["here"]) == 2
    engine.data[DOMAIN][DATA_SETTINGS].data["enhanced_security"] = False
    assert len(W.guests_here(engine, False)["here"]) == 2, "Enhanced security off: every screen, as the Atlas always was"


async def test_the_panel_gets_every_stays_target_running_and_ended(database, tmp_path, monkeypatch):
    """What the dialog reads: guests_get sends each kept stay with its own options."""
    engine = _engine(database, tmp_path)
    gs = await G.async_get_store(engine)
    for pid, target, at in (("ps_1", OTHER, T0), ("ps_2", PIXEL, T0 + 60)):
        gs.mark(pid, pid, [f"ble:{pid}"], "ibeacon", T0)
        gs.start(pid, "Example Guest", at, None, {"notify_target": target})
    gs.end(next(s["id"] for s in gs.active() if s["pid"] == "ps_2"), T0 + 120)

    async def _none(_engine):
        return []
    monkeypatch.setattr(W, "_objects", _none)
    sessions = (await W.guests_get(engine))["sessions"]
    assert [(s["pid"], bool(s["ended"]), s["opts"]["notify_target"]) for s in sessions] == [("ps_2", True, PIXEL), ("ps_1", False, OTHER)]
