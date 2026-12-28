# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The Follow alerts that the engine's solver decides: arrive, depart and room change, with the room alerts that
the cooldown holds and the flush that sends or drops them.

The engine asks the bridge to send an alert with the request `follow_alert`. The engine builds the title and the
message. The bridge finds the address and the notify target by the rule's key, and calls Home Assistant.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from padspan_engine import alert_rules, inputs
from padspan_engine.const import DOMAIN, DATA_SETTINGS, DATA_OBJECTS
from padspan_engine.context import Engine
from padspan_engine.contract.messages import Result
from padspan_engine.presence_coordinator import PresenceCoordinator
from padspan_engine.storage import db


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    engine = Engine(database=connection, data_dir=tmp_path / "data")
    yield engine
    connection.close()


def _make_coordinator(
    engine: Engine,
    alert_configs: dict[str, Any] | None = None,
    obj_store_entries: dict[str, Any] | None = None,
) -> PresenceCoordinator:
    """A solver on a real engine. The rule set is the input that the bridge makes from `alert_configs` with
    alert_rules.rules_of, and the bridge sends each alert that the engine asks for."""
    mock_settings = SimpleNamespace(data={})

    obj_store = MagicMock()
    obj_store.all.return_value = obj_store_entries or {}

    engine.data = {DOMAIN: {DATA_SETTINGS: mock_settings, DATA_OBJECTS: obj_store}}
    inputs.apply(engine, "alert_rules", {"rules": alert_rules.rules_of(alert_configs or {})})
    engine.bridge.handler = lambda _type, _data: Result(ok=True, result=True)

    coord = PresenceCoordinator(engine)
    coord._alert_last_sent = {}
    return coord


def _alerts(coord: PresenceCoordinator) -> list[dict[str, Any]]:
    """The data of each request `follow_alert` that the engine asked of the bridge, in its order."""
    return [r.data for r in coord.engine.bridge.asked if r.type == "follow_alert"]


def _run(coro):
    return asyncio.run(coro)


@pytest.mark.asyncio
async def test_arrive_alert_fires_when_configured_and_labelled(engine):
    coord = _make_coordinator(engine, {
        "AA:BB:CC:DD:EE:FF": {"email": "an address", "on_arrive": True, "notify_service": "mobile_app_phone"},
    })
    result = {
        "ble:AA:BB:CC:DD:EE:FF": {"user_label": "Alex's Phone", "room": "Living Room", "address": "AA:BB:CC:DD:EE:FF"},
    }
    await coord._run_automations({"ble:AA:BB:CC:DD:EE:FF"}, set(), result, now=1000.0)
    assert [r.type for r in coord.engine.bridge.asked] == ["follow_alert"]
    call = _alerts(coord)[-1]
    # The bridge finds the address and the target by the rule's key, and links the device's page by its key.
    assert call["rule"] == "AA:BB:CC:DD:EE:FF" and call["key"] == "ble:AA:BB:CC:DD:EE:FF"
    assert "arrived" in call["message"]
    assert "Alex's Phone" in call["message"]
    assert call["title"] == "PadSpan: Alex's Phone arrived"


@pytest.mark.asyncio
async def test_depart_alert_fires_when_configured(engine):
    """A departed device is no longer in `result` (that's what departed
    means) — its label has to come from the object store, the same source
    the pre-existing HA-bus-event loop right above this code already reads
    from for exactly this reason."""
    coord = _make_coordinator(
        engine,
        {"AA:BB:CC:DD:EE:FF": {"email": "an address", "on_depart": True, "notify_service": "mobile_app_phone"}},
        obj_store_entries={"ble:AA:BB:CC:DD:EE:FF": {"label": "Alex's Phone"}},
    )
    result: dict[str, Any] = {}
    coord._known_objs = {"ble:AA:BB:CC:DD:EE:FF": {"user_label": "Alex's Phone", "address": "AA:BB:CC:DD:EE:FF"}}
    await coord._run_automations(set(), {"ble:AA:BB:CC:DD:EE:FF"}, result, now=1000.0)
    assert _alerts(coord)
    assert "left" in _alerts(coord)[-1]["message"]
    # Not "departd" (the title was f"{event}d", which only works for "arrive").
    assert _alerts(coord)[-1]["title"] == "PadSpan: Alex's Phone left"


@pytest.mark.asyncio
async def test_no_alert_when_on_arrive_is_not_set(engine):
    coord = _make_coordinator(engine, {
        "AA:BB:CC:DD:EE:FF": {"email": "an address", "on_room_change": True},  # on_arrive absent
    })
    result = {"ble:AA:BB:CC:DD:EE:FF": {"user_label": "Alex's Phone", "address": "AA:BB:CC:DD:EE:FF"}}
    await coord._run_automations({"ble:AA:BB:CC:DD:EE:FF"}, set(), result, now=1000.0)
    assert coord.engine.bridge.asked == []


@pytest.mark.asyncio
async def test_unlabelled_device_never_fires_an_alert(engine):
    """Matches the existing HA-bus-event precedent right above this code —
    an unlabelled rotating-MAC 'arrival' is noise, not something worth an
    email, even if somehow a config exists for its raw key."""
    coord = _make_coordinator(engine, {
        "ble:AA:BB:CC:DD:EE:FF": {"email": "an address", "on_arrive": True},
    })
    result: dict[str, Any] = {"ble:AA:BB:CC:DD:EE:FF": {"address": "AA:BB:CC:DD:EE:FF"}}  # no user_label
    await coord._run_automations({"ble:AA:BB:CC:DD:EE:FF"}, set(), result, now=1000.0)
    assert coord.engine.bridge.asked == []


@pytest.mark.asyncio
async def test_arrive_and_room_change_cooldowns_are_independent(engine):
    """A newly-arrived device commonly fires a room-change event in the
    SAME poll — sharing one cooldown key would let the first silently eat
    the second."""
    coord = _make_coordinator(engine, {
        "AA:BB:CC:DD:EE:FF": {"email": "an address", "on_arrive": True, "notify_service": "mobile_app_phone"},
    })
    coord._alert_last_sent["ble:AA:BB:CC:DD:EE:FF:room"] = 999.0  # room-change alert JUST sent
    result = {"ble:AA:BB:CC:DD:EE:FF": {"user_label": "Alex's Phone", "room": "Living Room", "address": "AA:BB:CC:DD:EE:FF"}}
    await coord._run_automations({"ble:AA:BB:CC:DD:EE:FF"}, set(), result, now=1000.0)
    assert _alerts(coord)  # arrive alert must still fire


@pytest.mark.asyncio
async def test_repeated_arrival_within_60s_is_throttled(engine):
    coord = _make_coordinator(engine, {
        "AA:BB:CC:DD:EE:FF": {"email": "an address", "on_arrive": True, "notify_service": "mobile_app_phone"},
    })
    coord._alert_last_sent["ble:AA:BB:CC:DD:EE:FF:arrive"] = 1000.0
    result = {"ble:AA:BB:CC:DD:EE:FF": {"user_label": "Alex's Phone", "address": "AA:BB:CC:DD:EE:FF"}}
    await coord._run_automations({"ble:AA:BB:CC:DD:EE:FF"}, set(), result, now=1030.0)  # 30s later
    assert coord.engine.bridge.asked == []


def test_a_follow_alert_is_not_sent_twice_running(engine) -> None:
    """The same shape through Follow's room alerts (60 s between alerts)."""
    key = "ble:AA:BB:CC:DD:EE:FF"
    coord = _make_coordinator(engine, {"AA:BB:CC:DD:EE:FF": {"on_room_change": True,
                                                             "notify_service": "notify.mobile_app_phone"}})

    def at(now: float, old: str, new: str) -> None:
        result = {key: {"user_label": "Phone", "address": "AA:BB:CC:DD:EE:FF", "room": new}}
        _run(coord._process_room_alerts(now, result, [(key, old, new)]))
        _run(coord._flush_held_room_alerts(now, result))

    at(1000.0, "Kitchen", "Hall")
    at(1020.0, "Hall", "Kitchen")              # inside the cooldown: held
    at(1070.0, "Kitchen", "Hall")              # back in the room last reported
    messages = [c["message"] for c in _alerts(coord)]
    assert messages == ["Phone moved from Kitchen to Hall"], messages      # was the same message twice
    at(1200.0, "Hall", "Bedroom")
    messages = [c["message"] for c in _alerts(coord)]
    assert messages == ["Phone moved from Kitchen to Hall", "Phone moved from Hall to Bedroom"]


# ── Room alerts that the cooldown holds, and the flush ───────────────────────
# Each expected value comes from presence_coordinator._process_room_alerts and _flush_held_room_alerts.

TAG = "02:00:00:5A:5A:51"
TAG_KEY = f"ble:{TAG}"
ROOM_RULE = {TAG: {"on_room_change": True, "notify_service": "notify.example_phone"}}


def _result(room: str) -> dict[str, Any]:
    return {TAG_KEY: {"user_label": "Example keys", "address": TAG, "room": room}}


async def _sent_then_held(engine: Engine) -> PresenceCoordinator:
    """A solver that sent Den to Hall at 1000 s and held Hall to Kitchen at 1020 s, inside the cooldown."""
    coord = _make_coordinator(engine, ROOM_RULE)
    await coord._process_room_alerts(1000.0, _result("Hall"), [(TAG_KEY, "Den", "Hall")])
    await coord._process_room_alerts(1020.0, _result("Kitchen"), [(TAG_KEY, "Hall", "Kitchen")])
    return coord


async def test_a_room_change_inside_the_cooldown_is_held_and_the_flush_waits_for_the_cooldown(engine):
    coord = await _sent_then_held(engine)
    assert [c["message"] for c in _alerts(coord)] == ["Example keys moved from Den to Hall"]
    assert coord._room_alert_held == {TAG_KEY: "Kitchen"}
    assert coord._room_alert_reported == {TAG_KEY: "Hall"}
    assert coord._alert_last_sent == {f"{TAG_KEY}:room": 1000.0}
    # 59 s after the last alert, the held alert stays and nothing goes. This holds also while the device is in the
    # room last reported, because the flush reads no room before the cooldown passed.
    await coord._flush_held_room_alerts(1059.0, _result("Hall"))
    assert len(_alerts(coord)) == 1
    assert coord._room_alert_held == {TAG_KEY: "Kitchen"}


async def test_the_flush_sends_a_held_alert_from_the_room_last_reported_to_the_room_of_now(engine):
    coord = await _sent_then_held(engine)
    # The device went on to Den with no change that reached the alerts: the flush tells the room of now.
    await coord._flush_held_room_alerts(1060.0, _result("Den"))
    assert _alerts(coord)[-1] == {"rule": TAG, "title": "PadSpan: Example keys moved",
                                  "message": "Example keys moved from Hall to Den", "key": TAG_KEY}
    assert coord._room_alert_held == {}
    assert coord._room_alert_reported == {TAG_KEY: "Den"}
    assert coord._alert_last_sent == {f"{TAG_KEY}:room": 1060.0}


async def test_the_flush_takes_the_held_room_when_the_result_has_no_room(engine):
    coord = await _sent_then_held(engine)
    await coord._flush_held_room_alerts(1060.0, _result(""))
    assert [c["message"] for c in _alerts(coord)] == ["Example keys moved from Den to Hall",
                                                      "Example keys moved from Hall to Kitchen"]
    assert coord._room_alert_reported == {TAG_KEY: "Kitchen"}


async def test_the_flush_drops_a_held_alert_when_the_device_is_back_in_the_room_last_reported(engine):
    coord = await _sent_then_held(engine)
    await coord._flush_held_room_alerts(1060.0, _result("Hall"))
    assert len(_alerts(coord)) == 1
    assert coord._room_alert_held == {}
    assert coord._room_alert_reported == {TAG_KEY: "Hall"}
    assert coord._alert_last_sent == {f"{TAG_KEY}:room": 1000.0}


async def test_a_held_alert_that_the_flush_sent_does_not_go_twice(engine):
    coord = await _sent_then_held(engine)
    await coord._flush_held_room_alerts(1060.0, _result("Kitchen"))
    # The same change again, inside the new cooldown, is held. The flush drops it, because Kitchen is the room last
    # reported.
    await coord._process_room_alerts(1061.0, _result("Kitchen"), [(TAG_KEY, "Hall", "Kitchen")])
    assert coord._room_alert_held == {TAG_KEY: "Kitchen"}
    await coord._flush_held_room_alerts(1061.0, _result("Kitchen"))
    await coord._flush_held_room_alerts(1200.0, _result("Kitchen"))
    assert [c["message"] for c in _alerts(coord)] == ["Example keys moved from Den to Hall",
                                                      "Example keys moved from Hall to Kitchen"]
    assert coord._room_alert_held == {}


async def test_a_held_alert_whose_send_fails_at_the_flush_is_dropped(engine):
    coord = await _sent_then_held(engine)
    coord.engine.bridge.handler = lambda _type, _data: Result(ok=False, result="send_failed", error="a made-up fault")
    await coord._flush_held_room_alerts(1060.0, _result("Kitchen"))
    assert len(_alerts(coord)) == 2
    # The flush took the alert out before the send, and a send that failed holds nothing again.
    assert coord._room_alert_held == {}
    assert coord._room_alert_reported == {TAG_KEY: "Hall"}
    assert coord._alert_last_sent == {f"{TAG_KEY}:room": 1000.0}
    coord.engine.bridge.handler = lambda _type, _data: Result(ok=True, result=True)
    await coord._flush_held_room_alerts(1200.0, _result("Kitchen"))
    assert len(_alerts(coord)) == 2


# ── More rules of the room alerts, of an arrival's alert and of the search for an alert's rule ──

OTHER = "02:00:00:5A:5A:52"
TARGET = "notify.example_phone"


async def test_a_change_after_a_held_one_is_told_from_the_room_last_reported(engine):
    coord = await _sent_then_held(engine)
    # The cooldown passed, and the poll's change comes before the flush. No alert told Kitchen, so this alert starts
    # at Hall, the room last reported.
    await coord._process_room_alerts(1070.0, _result("Bedroom"), [(TAG_KEY, "Kitchen", "Bedroom")])
    assert [c["message"] for c in _alerts(coord)] == ["Example keys moved from Den to Hall",
                                                      "Example keys moved from Hall to Bedroom"]
    # The send ends the hold, so a later flush sends nothing.
    assert coord._room_alert_held == {}
    assert coord._room_alert_reported == {TAG_KEY: "Bedroom"}
    await coord._flush_held_room_alerts(1200.0, _result("Bedroom"))
    assert len(_alerts(coord)) == 2


async def test_a_rule_with_no_room_change_alert_sends_none_and_holds_none(engine):
    coord = _make_coordinator(engine, {TAG: {"on_arrive": True, "notify_service": TARGET}})
    await coord._process_room_alerts(1000.0, _result("Hall"), [(TAG_KEY, "Den", "Hall")])
    assert coord.engine.bridge.asked == []
    assert coord._room_alert_held == {} and coord._room_alert_reported == {}


async def test_a_first_room_with_no_room_before_it_is_no_move(engine):
    coord = _make_coordinator(engine, ROOM_RULE)
    for before in (None, ""):
        await coord._process_room_alerts(1000.0, _result("Hall"), [(TAG_KEY, before, "Hall")])
    assert coord.engine.bridge.asked == []
    assert coord._room_alert_reported == {}


async def test_a_room_alert_names_the_device_by_its_label_then_its_name_then_its_key(engine):
    coord = _make_coordinator(engine, ROOM_RULE)
    await coord._process_room_alerts(1000.0, {TAG_KEY: {"name": "Example tag", "address": TAG, "room": "Hall"}},
                                     [(TAG_KEY, "Den", "Hall")])
    # The poll's result does not hold the device: its label comes from the objects that the solver knows.
    coord._known_objs = {TAG_KEY: {"user_label": "Example keys", "address": TAG}}
    await coord._process_room_alerts(1100.0, {}, [(TAG_KEY, "Hall", "Den")])
    coord._known_objs = {TAG_KEY: {"address": TAG}}
    await coord._process_room_alerts(1200.0, {}, [(TAG_KEY, "Den", "Hall")])
    assert [(c["title"], c["message"]) for c in _alerts(coord)] == [
        ("PadSpan: Example tag moved", "Example tag moved from Den to Hall"),
        ("PadSpan: Example keys moved", "Example keys moved from Hall to Den"),
        (f"PadSpan: {TAG_KEY} moved", f"{TAG_KEY} moved from Den to Hall")]


async def test_an_arrival_tells_the_room_and_the_next_one_goes_when_the_cooldown_ends(engine):
    coord = _make_coordinator(engine, {TAG: {"on_arrive": True, "notify_service": TARGET}})
    await coord._run_automations({TAG_KEY}, set(), _result("Den"), now=1000.0)
    await coord._run_automations({TAG_KEY}, set(), _result("Den"), now=1059.0)
    await coord._run_automations({TAG_KEY}, set(), _result(""), now=1060.0)
    assert [c["message"] for c in _alerts(coord)] == ["Example keys arrived (Den)", "Example keys arrived"]


@pytest.mark.parametrize("rule_key, identity, found", [
    (TAG, {"address": TAG.lower()}, True),
    (TAG, {"address": OTHER, "all_addresses": [OTHER, TAG]}, True),
    (OTHER, {"address": TAG, "padspan_id": "ps_example"}, True),
    ("example:canonical", {"address": TAG, "canonical_id": "example:canonical"}, True),
    (OTHER, {"address": TAG}, False),
], ids=["the address in small letters", "an address that it used before", "the rule's PadSpan id",
        "the canonical id as the rule's key", "no identity of the rule"])
async def test_a_room_alert_finds_its_rule_by_each_identity_of_the_object(engine, rule_key, identity, found):
    coord = _make_coordinator(engine, {rule_key: {"on_room_change": True, "notify_service": TARGET,
                                                  "padspan_id": "ps_example"}})
    result = {TAG_KEY: {"user_label": "Example keys", "room": "Hall", **identity}}
    await coord._process_room_alerts(1000.0, result, [(TAG_KEY, "Den", "Hall")])
    assert [(c["rule"], c["key"]) for c in _alerts(coord)] == ([(rule_key, TAG_KEY)] if found else [])


async def test_an_arrival_finds_the_rule_of_another_key_of_the_same_device(engine):
    coord = _make_coordinator(engine, {OTHER: {"on_arrive": True, "notify_service": TARGET}})
    result = {TAG_KEY: {"user_label": "Example keys", "address": TAG, "room": "Den"},
              f"ble:{OTHER}": {"user_label": "Example keys", "address": OTHER, "room": "Den"}}
    await coord._run_automations({TAG_KEY}, set(), result, now=1000.0)
    assert _alerts(coord) == []
    await coord._run_automations({TAG_KEY}, set(), result, now=1001.0, members={TAG_KEY: {TAG_KEY, f"ble:{OTHER}"}})
    assert [(c["rule"], c["key"]) for c in _alerts(coord)] == [(OTHER, TAG_KEY)]
