# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The rules of the Follow alerts reach the engine with no address, and the bridge sends and moves an alert
(alert_rules.py).

The bridge keeps the alert settings, with each alert's e-mail address and notify target. The engine's solver decides
when an alert goes. These cases hold the two sides of that: what the engine keeps of a rule, what it asks of the
bridge, and the two functions that the bridge calls with its own settings.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from padspan_engine import alert_rules, inputs, shared_beacons
from padspan_engine.beacon_identity import own_address
from padspan_engine.const import DATA_ALERTS, DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.presence_coordinator import PresenceCoordinator
from padspan_engine.storage import db

TAG = "02:00:00:5A:5A:41"
KEY = f"ble:{TAG}"
# The bridge's settings of two alerts, with made-up places to send to.
SETTINGS = {
    TAG: {"email": "an address", "notify_service": "notify.example_phone", "on_room_change": True, "watch_rooms": ["Kitchen"],
          "padspan_id": "ps_0000000000aa"},
    "02:00:00:5A:5A:42": {"email": "", "notify_service": "", "on_arrive": True},
    "no object": "a faulty entry",
}
RESULT = {KEY: {"user_label": "Example keys", "room": "Kitchen", "address": TAG}}


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    engine = Engine(database=connection, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {DATA_SETTINGS: SimpleNamespace(data={})}
    yield engine
    connection.close()


def test_the_bridges_rules_hold_no_address_and_no_target() -> None:
    rules = alert_rules.rules_of(SETTINGS)
    assert rules == [
        {"key": TAG, "on_room_change": True, "on_arrive": False, "on_depart": False, "watch_rooms": ["Kitchen"],
         "padspan_id": "ps_0000000000aa", "has_target": True},
        {"key": "02:00:00:5A:5A:42", "on_room_change": False, "on_arrive": True, "on_depart": False, "watch_rooms": [],
         "padspan_id": None, "has_target": False},
    ]
    assert all(set(rule) == set(messages.ALERT_RULE_KEYS) for rule in rules)
    assert "an address" not in repr(rules) and "notify.example_phone" not in repr(rules)


def test_the_engine_keeps_the_contracts_keys_of_a_rule_and_drops_each_other_key(engine) -> None:
    """A fault on the other side sends the address in a rule. The engine's view does not keep it."""
    sent = [{**alert_rules.rules_of(SETTINGS)[0], "email": "an address", "notify_service": "notify.example_phone"},
            {"on_arrive": True}, "no object"]
    assert inputs.apply(engine, "alert_rules", {"rules": sent})
    rules = engine.data[DOMAIN][DATA_ALERTS]
    assert isinstance(rules, alert_rules.AlertRules) and set(rules.all()) == {TAG}
    assert set(rules.get_config(TAG)) == set(messages.ALERT_RULE_KEYS)
    assert "an address" not in repr(rules.data) and "notify.example_phone" not in repr(rules.data)
    # A message is whole: the next one with no rule leaves none.
    assert inputs.apply(engine, "alert_rules", {}) and engine.data[DOMAIN][DATA_ALERTS].all() == {}


def test_a_room_alert_asks_the_bridge_with_the_rules_key_and_only_for_a_rule_with_a_target(engine) -> None:
    inputs.apply(engine, "alert_rules", {"rules": alert_rules.rules_of(SETTINGS)})
    engine.bridge.handler = lambda _type, _data: messages.Result(ok=True, result=True)
    coord = PresenceCoordinator(engine)
    asyncio.run(coord._process_room_alerts(1000.0, RESULT, [(KEY, "Hall", "Kitchen")]))
    # The solver found the rule by the device's address, and the request names that rule and no address.
    assert [(r.type, r.data) for r in engine.bridge.asked] == [("follow_alert", {
        "rule": TAG, "title": "PadSpan: Example keys moved", "message": "Example keys moved from Hall to Kitchen", "key": KEY})]
    # A room that the rule does not watch sends nothing.
    asyncio.run(coord._process_room_alerts(2000.0, RESULT, [(KEY, "Kitchen", "Hall")]))
    assert len(engine.bridge.asked) == 1
    # A rule with no address and no target sends no room alert, as the legacy rule.
    rules = alert_rules.rules_of(SETTINGS)
    rules[0]["has_target"] = False
    inputs.apply(engine, "alert_rules", {"rules": rules})
    asyncio.run(PresenceCoordinator(engine)._process_room_alerts(3000.0, RESULT, [(KEY, "Hall", "Kitchen")]))
    assert len(engine.bridge.asked) == 1


def test_until_the_bridges_first_rules_the_engine_holds_no_rule_set_and_a_carry_waits(engine) -> None:
    """A carry with an empty rule set would find no alert to move, and the alert would stay under its old key."""
    from padspan_engine import start as engine_start
    from padspan_engine.const import DATA_DEVICE_REGISTRY, DATA_MODEL, DATA_OBJECT_HISTORY, DATA_OBJECTS

    asyncio.run(engine_start.start(engine))
    held = engine.data[DOMAIN]
    assert DATA_ALERTS not in held, "the engine's start made a rule set before the bridge sent one"
    held[DATA_OBJECT_HISTORY] = {}
    assert all(held.get(key) is not None for key in (DATA_OBJECTS, DATA_DEVICE_REGISTRY, DATA_SETTINGS, DATA_MODEL))
    # None is the carry's answer for a store that did not load yet: it asks again at the next build.
    assert asyncio.run(shared_beacons._carry(engine, None, "an id")) is None
    assert asyncio.run(PresenceCoordinator(engine)._process_room_alerts(1000.0, RESULT, [(KEY, "Hall", "Kitchen")])) is None
    assert engine.bridge.asked == []
    # The first message, also one with no alert, ends the wait: the carry goes on to its first read of the id.
    inputs.apply(engine, "alert_rules", {"rules": []})
    with pytest.raises(AttributeError):
        asyncio.run(shared_beacons._carry(engine, None, "an id"))


@pytest.mark.parametrize("settings,old,new,after", [
    # The new key has no alert: it takes the old key's, and the old key's goes.
    ({"a": {"on_arrive": True}}, "a", "a:1", {"a:1": {"on_arrive": True}}),
    # The old key's alert is saved in upper case.
    ({"A": {"on_arrive": True}}, "a", "a:1", {"a:1": {"on_arrive": True}}),
    # The new key has the same alert already: the old key's goes.
    ({"a": {"on_arrive": True}, "a:1": {"on_arrive": True}}, "a", "a:1", {"a:1": {"on_arrive": True}}),
    # The new key's own address has the same alert: the old key's goes, and nothing is copied.
    ({"a": {"on_arrive": True}, "OWN": {"on_arrive": True}}, "a", "a:1", {"OWN": {"on_arrive": True}}),
    # The new key has another alert of its own: nothing moves.
    ({"a": {"on_arrive": True}, "a:1": {"on_depart": True}}, "a", "a:1", None),
    # No alert under the old key: nothing moves.
    ({"b": {"on_arrive": True}}, "a", "a:1", None),
])
def test_the_bridges_move_of_an_alert_is_the_legacy_rule(settings, old, new, after) -> None:
    before = {key: dict(value) for key, value in settings.items()}
    assert alert_rules.moved(settings, old, new, "OWN") == after
    assert settings == before, "the function changed the settings that it was given"


def test_the_engine_asks_the_bridge_to_move_an_alert_and_only_when_a_rule_is_under_the_old_key(engine) -> None:
    new = f"{TAG}:02:00:00:5A:5A:43"
    answers = [messages.Result(ok=True, result=True), messages.Result(ok=True, result=False), messages.Result(ok=False, error="a made-up fault")]
    engine.bridge.handler = lambda _type, _data: answers.pop(0)
    inputs.apply(engine, "alert_rules", {"rules": []})
    assert asyncio.run(shared_beacons._move_alert(engine, TAG, new)) is False and engine.bridge.asked == []
    inputs.apply(engine, "alert_rules", {"rules": alert_rules.rules_of(SETTINGS)})
    assert asyncio.run(shared_beacons._move_alert(engine, TAG, new)) is True
    assert [(r.type, r.data) for r in engine.bridge.asked] == [("alert_move", {"old": TAG, "new": new, "own": own_address(new)})]
    # Until the bridge sends the rules again, the engine's rules say what the bridge did.
    rules = engine.data[DOMAIN][DATA_ALERTS]
    assert rules.get_config(TAG) is None and rules.get_config(new)["key"] == new and rules.get_config(new)["on_room_change"] is True
    # The bridge says that the new key has an alert of its own: nothing moved.
    inputs.apply(engine, "alert_rules", {"rules": alert_rules.rules_of(SETTINGS)})
    assert asyncio.run(shared_beacons._move_alert(engine, TAG, new)) is False
    assert engine.data[DOMAIN][DATA_ALERTS].get_config(TAG) is not None
    # The bridge could not do it: the move raises, so the caller tries it again later.
    with pytest.raises(RuntimeError, match="a made-up fault"):
        asyncio.run(shared_beacons._move_alert(engine, TAG, new))
