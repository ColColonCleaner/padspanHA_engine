# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The solver's class reaches Home Assistant through the engine alone (presence_coordinator.py).

The legacy class called a notify helper for a Follow alert, a power team for a rule's switch, and the command
handlers for its input. In the engine each of those has another form: a request to the bridge, and a registered
source for the input. These cases cover each changed place with a real Engine.
"""
from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace

import pytest

from padspan_engine import live_snapshot
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.presence_coordinator import PresenceCoordinator
from padspan_engine.storage import db
from padspan_engine.update_coordinator import UpdateFailed

KEYS = "ibeacon:example-keys"
RESULT = {KEYS: {"user_label": "Example keys", "room": "Hall"}}
RULES = [
    {"enabled": True, "trigger": "arrive", "device_key": KEYS, "action": "turn_on", "entity_id": "light.hall"},
    # Each of the next three is refused before any request: a lock, an action that is no on or off, a rule that is off.
    {"enabled": True, "trigger": "arrive", "device_key": KEYS, "action": "turn_on", "entity_id": "lock.front_door"},
    {"enabled": True, "trigger": "arrive", "device_key": KEYS, "action": "unlock", "entity_id": "switch.gate"},
    {"enabled": False, "trigger": "arrive", "device_key": KEYS, "action": "turn_on", "entity_id": "switch.fan"},
    # Another trigger: it does not fire at an arrival.
    {"enabled": True, "trigger": "depart", "device_key": KEYS, "action": "turn_off", "entity_id": "light.hall"},
]


@pytest.fixture
def engine(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    engine = Engine(database=connection, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {DATA_SETTINGS: SimpleNamespace(data={"padspan_automations": RULES})}
    yield engine
    connection.close()


def _answers(engine: Engine, answers: dict[str, messages.Result]) -> None:
    engine.bridge.handler = lambda request_type, _data: answers[request_type]


def test_a_rules_switch_is_a_request_to_the_bridge_and_only_for_a_light_a_switch_a_scene_or_a_script(engine, caplog) -> None:
    _answers(engine, {"rule_switch": messages.Result(ok=True, result="light.hall_team")})
    coord = PresenceCoordinator(engine)
    with caplog.at_level(logging.INFO):
        asyncio.run(coord._run_automations({KEYS}, set(), RESULT, 1000.0))
    assert [(r.type, r.data) for r in engine.bridge.asked] == [
        ("rule_switch", {"entity_id": "light.hall", "on": True, "source": "presence"})]
    # The log names the entity that the bridge switched: a power team's member is switched as its team.
    assert "light.turn_on(light.hall_team)" in caplog.text
    # The arrival is an event for Home Assistant's bus, with the legacy data.
    events = engine.bus.take()
    assert [(e.type, e.data) for e in events] == [("padspan_device_arrived", {"device_key": KEYS, "label": "Example keys", "room": "Hall"})]


def test_a_switch_that_the_bridge_refuses_is_logged_and_the_next_rule_still_runs(engine, caplog) -> None:
    engine.data[DOMAIN][DATA_SETTINGS].data["padspan_automations"] = [
        {"trigger": "depart", "device_key": KEYS, "action": "turn_off", "entity_id": "light.hall"},
        {"trigger": "depart", "device_key": KEYS, "action": "turn_off", "entity_id": "switch.fan"},
    ]
    _answers(engine, {"rule_switch": messages.Result(ok=False, error="no such entity")})
    coord = PresenceCoordinator(engine)
    with caplog.at_level(logging.WARNING):
        asyncio.run(coord._run_automations(set(), {KEYS}, RESULT, 1000.0))
    assert [r.data["entity_id"] for r in engine.bridge.asked] == ["light.hall", "switch.fan"]
    assert caplog.text.count("PadSpan automation failed") == 2 and "no such entity" in caplog.text
    assert [e.type for e in engine.bus.take()] == ["padspan_device_departed"]


def test_a_follow_alert_is_a_request_to_the_bridge_and_its_answer_decides_the_cooldown(engine, caplog) -> None:
    coord = PresenceCoordinator(engine)
    # The rule of an alert that is saved under the device's address. The bridge holds the address and the target.
    config = {"key": "02:00:00:5A:5A:41", "on_arrive": True, "has_target": True}
    _answers(engine, {"follow_alert": messages.Result(ok=True, result=True)})
    sent = asyncio.run(coord._send_follow_notify(KEYS, config, "PadSpan: Example keys arrived", "Example keys arrived (Hall)", 1000.0, "arrive"))
    assert sent is True and coord._alert_last_sent == {f"{KEYS}:arrive": 1000.0}
    # The request names the rule's key, by which the bridge finds where to send, and no address.
    assert [(r.type, r.data) for r in engine.bridge.asked] == [("follow_alert", {
        "rule": "02:00:00:5A:5A:41", "title": "PadSpan: Example keys arrived",
        "message": "Example keys arrived (Hall)", "key": KEYS})]

    # The bridge could not send it: the legacy log line with the reason, no cooldown, and the answer is not sent.
    _answers(engine, {"follow_alert": messages.Result(ok=False, result="not_found", error="the target is not in Home Assistant")})
    with caplog.at_level(logging.WARNING):
        sent = asyncio.run(coord._send_follow_notify(KEYS, config, "PadSpan: Example keys left", "Example keys left", 2000.0, "depart"))
    assert sent is False and f"{KEYS}:depart" not in coord._alert_last_sent
    assert "Follow alert not sent: the target is not in Home Assistant" in caplog.text


def test_the_polls_input_comes_from_the_engines_registered_source(engine) -> None:
    coord = PresenceCoordinator(engine)
    with pytest.raises(UpdateFailed, match="PadSpan snapshot error: the engine has no source for the live snapshot"):
        asyncio.run(coord._async_update_data())
    assert coord._cycle_running is False, "a failed poll left the mark of a running poll"

    asked: list[Engine] = []

    async def source(given: Engine) -> dict:
        asked.append(given)
        raise RuntimeError("the source ran")

    engine.data[DOMAIN][live_snapshot.DATA_SOURCE] = source
    with pytest.raises(UpdateFailed, match="PadSpan snapshot error: the source ran"):
        asyncio.run(coord._async_update_data())
    assert asked == [engine]


def test_the_class_holds_no_method_that_acts_on_home_assistant_by_itself() -> None:
    """The MQTT publish and the start of the daily message left the class for the bridge."""
    for name in ("_async_mqtt_publish", "_maybe_yesterday_home"):
        assert not hasattr(PresenceCoordinator, name), f"the solver's class holds {name} again"
