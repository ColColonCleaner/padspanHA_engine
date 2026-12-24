# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The topic `guests`: the guest tags, the stays and the visitors, with a content for each role (topics.py).

Each case is new. The legacy read `guests_get` needed an administrator while the setting Enhanced security was on, and
the legacy read `guests_here` gave a member nobody's name then. The topic's member stream holds what those reads gave
a member. The cases run a real frame loop with the stores that the engine's start makes.

The legacy Guests view read again when its copy was older than 10s, and at once after each of its commands. The
legacy Atlas read the visitors every 15s. So the engine makes the topic's state at most once in 10s while a stream
is open (topics.PREPARE_EVERY_S), and a command that the engine ran makes the state due at the next poll
(topics.PREPARE_AFTER_A_COMMAND). The cases move the time of the last make back, so no case waits for the interval.
"""
from __future__ import annotations

import json
import time

import pytest

from padspan_engine import codec, commands, topics, ws_guests
from padspan_engine import guest_tags as G
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.contract import frames, messages
from padspan_engine.contract.frames import Kind
from padspan_engine.storage import db, stored
from padspan_engine.ws_guests import guests_get, guests_here
from tests.engine.test_process_streams import TABLE, Loop, _run

TAG = "02:00:00:5A:5A:81"
ADMINISTRATOR = messages.Subscribe(topic="guests", client_class="desktop", role="administrator")
MEMBER = messages.Subscribe(topic="guests", client_class="desktop", role="member")


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


async def _house(loop: Loop, *, security: bool):
    """A started engine with the guest tags on, one guest tag, and one stay whose guest is in the Kitchen."""
    await loop.init()
    engine = loop.process.engine
    await engine.data[DOMAIN][DATA_SETTINGS].async_set(guest_tags_enabled=True, enhanced_security=security)
    store = await G.async_get_store(engine)
    store.mark("ps_1", "Guest tag 1", [f"ble:{TAG}"], "ibeacon", time.time())
    reply = await commands.run(engine, "padspan_ha/guest_session_start", {"pid": "ps_1", "name": "Example Guest"})
    assert reply.ok, reply.error
    stay = store.sessions()[reply.result["session"]["id"]]
    stay["live"] = {"present": True, "room": "Kitchen"}
    return engine, store, stay


def _fields(payload: dict) -> dict:
    assert list(payload["entities"]) == ["guests"]
    return payload["entities"]["guests"]


def _counting(monkeypatch) -> list:
    """Counts each run of the legacy read `guests_get` that a prepare of the topic makes."""
    made: list = []
    real = ws_guests.guests_get

    async def counted(engine):
        made.append(1)
        return await real(engine)
    monkeypatch.setattr(ws_guests, "guests_get", counted)
    return made


def _replies(loop: Loop, stream: int) -> list[dict]:
    """Each reply so far to the command frame of one stream number."""
    return [codec.loads(frame.payload) for frame in frames.Decoder().feed(loop.sink.getvalue())
            if frame.kind == Kind.REPLY and frame.stream == stream]


def test_an_administrator_gets_each_field_and_a_member_gets_enabled_alone_with_the_security_on(database, tmp_path) -> None:
    table = json.loads(TABLE.read_text(encoding="utf-8"))["topics"]["guests"]["streams"]

    async def steps(loop: Loop) -> None:
        engine, _store, stay = await _house(loop, security=True)
        loop.put(Kind.SUBSCRIBE, ADMINISTRATOR, stream=1)
        whole = _fields((await loop.until(lambda: loop.sent(1)))[0][3])
        assert sorted(whole) == sorted(table["administrator"])
        assert (whole["enabled"], whole["retention_days"]) == (True, 30)
        assert whole["here"] == [{"name": "Example Guest", "room": "Kitchen"}]
        assert [(t["pid"], t["label"], t["guest"], t["session"]) for t in whole["tags"]] == [
            ("ps_1", "Guest tag 1", "Example Guest", stay["id"])]
        assert [(s["id"], s["name"], s["tag"], s["present"], s["room"]) for s in whole["sessions"]] == [
            (stay["id"], "Example Guest", "Guest tag 1", True, "Kitchen")]
        # The whole state is what the two legacy reads gave an administrator.
        both = {**(await guests_get(engine)), "here": guests_here(engine, True)["here"]}
        assert {k: v for k, v in both.items() if k != "sessions"} == {k: v for k, v in whole.items() if k != "sessions"}

        loop.put(Kind.SUBSCRIBE, MEMBER, stream=2)
        member = _fields((await loop.until(lambda: loop.sent(2)))[0][3])
        assert member == {"enabled": True} and sorted(member) == sorted(table["member"])
        # The legacy read gave a member nobody's name with the setting on, and no refusal.
        assert guests_here(engine, False) == {"enabled": True, "here": []}

    _run(tmp_path, database, steps)


def test_a_member_gets_each_field_with_the_security_off_and_loses_them_when_it_goes_on(database, tmp_path) -> None:
    table = json.loads(TABLE.read_text(encoding="utf-8"))["topics"]["guests"]["streams"]

    async def steps(loop: Loop) -> None:
        engine, _store, _stay = await _house(loop, security=False)
        loop.put(Kind.SUBSCRIBE, MEMBER, stream=2)
        member = _fields((await loop.until(lambda: loop.sent(2)))[0][3])
        assert sorted(member) == sorted(table["member while Enhanced security is off"])
        assert member["here"] == [{"name": "Example Guest", "room": "Kitchen"}]

        # The setting goes on: the member's next window takes each other field away, with the value null.
        await engine.data[DOMAIN][DATA_SETTINGS].async_set(enhanced_security=True)
        delta = (await loop.until(lambda: len(loop.sent(2)) == 2 and loop.sent(2)))[1]
        assert delta[0] == "DELTA" and delta[3]["upserts"] == {"guests": {
            "candidates": None, "here": None, "retention_days": None, "sessions": None, "tags": None}}
        assert _fields({"entities": loop.process.streams[2].state}) == {"enabled": True}

    _run(tmp_path, database, steps)


def test_the_engine_makes_the_state_after_a_change_only_at_its_next_copy_and_never_with_no_stream(database, tmp_path) -> None:
    async def steps(loop: Loop) -> None:
        engine, store, stay = await _house(loop, security=True)
        held = engine.data[DOMAIN]
        assert topics.state(engine, "guests", "administrator") == {} and topics._GUESTS_WHOLE not in held
        loop.put(Kind.SUBSCRIBE, ADMINISTRATOR, stream=1)
        await loop.until(lambda: loop.sent(1))
        first = topics.state(engine, "guests", "administrator")
        assert first is topics.state(engine, "guests", "administrator")

        # The guest leaves the Kitchen. The stream keeps its state until the engine makes the next one, which the
        # process does after a poll of the solver when the topic's interval passed.
        stay["live"] = {"present": False, "room": None}
        assert topics.state(engine, "guests", "administrator") is first
        loop.process._made_at["guests"] -= topics.PREPARE_EVERY_S["guests"] + 1.0
        await loop.process._prepare_open_topics()
        delta = (await loop.until(lambda: len(loop.sent(1)) == 2 and loop.sent(1)))[1]
        changed = delta[3]["upserts"]["guests"]
        assert changed["here"] == [] and set(changed) == {"here", "sessions"}, changed

        loop.put(Kind.UNSUBSCRIBE, stream=1)
        await loop.until(lambda: 1 not in loop.process.streams)
        assert topics._GUESTS_WHOLE not in held and topics._GUESTS_ENTITIES not in held
        await loop.process._prepare_open_topics()
        assert topics._GUESTS_WHOLE not in held

    _run(tmp_path, database, steps)


def test_the_engine_makes_the_state_at_most_once_in_10s(database, tmp_path, monkeypatch) -> None:
    """Two polls within the interval make the state once, so a change of a guest's room waits. A poll after the
    interval makes the state again, and the stream gets the change."""
    made = _counting(monkeypatch)

    async def steps(loop: Loop) -> None:
        _engine, _store, stay = await _house(loop, security=True)
        process = loop.process
        loop.put(Kind.SUBSCRIBE, ADMINISTRATOR, stream=1)
        await loop.until(lambda: loop.sent(1))
        assert topics.PREPARE_EVERY_S["guests"] == 10.0 and len(made) == 1 and "guests" in process._made_at
        stay["live"] = {"present": False, "room": None}
        await process._prepare_open_topics()
        await process._prepare_open_topics()
        assert len(made) == 1
        process._made_at["guests"] -= topics.PREPARE_EVERY_S["guests"] + 1.0
        await process._prepare_open_topics()
        assert len(made) == 2
        delta = (await loop.until(lambda: len(loop.sent(1)) == 2 and loop.sent(1)))[1]
        assert delta[0] == "DELTA" and delta[3]["upserts"]["guests"]["here"] == []
        await process._prepare_open_topics()
        assert len(made) == 2

    _run(tmp_path, database, steps)


def test_a_command_that_ran_makes_the_state_due_at_the_next_poll_and_a_refused_command_does_not(database, tmp_path, monkeypatch) -> None:
    """A command that the engine ran with no refusal takes the time of the last make away, so the next poll makes the
    state within the interval too. A refused command changed nothing, so the interval holds."""
    made = _counting(monkeypatch)

    async def steps(loop: Loop) -> None:
        _engine, _store, stay = await _house(loop, security=True)
        process = loop.process
        loop.put(Kind.SUBSCRIBE, ADMINISTRATOR, stream=1)
        await loop.until(lambda: loop.sent(1))
        assert len(made) == 1 and topics.PREPARE_AFTER_A_COMMAND == ("guests",)

        loop.put(Kind.COMMAND, messages.Command(type="padspan_ha/guest_session_end", data={"session": "no-such-stay"}), stream=7)
        refused = (await loop.until(lambda: _replies(loop, 7)))[0]
        assert refused["ok"] is False and "guests" in process._made_at
        await process._prepare_open_topics()
        assert len(made) == 1 and len(loop.sent(1)) == 1

        loop.put(Kind.COMMAND, messages.Command(type="padspan_ha/guest_session_end", data={"session": stay["id"]}), stream=8)
        ended = (await loop.until(lambda: _replies(loop, 8)))[0]
        assert ended["ok"] is True and "guests" not in process._made_at
        await process._prepare_open_topics()
        assert len(made) == 2 and "guests" in process._made_at
        delta = (await loop.until(lambda: len(loop.sent(1)) == 2 and loop.sent(1)))[1]
        assert delta[0] == "DELTA" and delta[3]["upserts"]["guests"]["here"] == []
        # The next poll is within the interval again, and no command ran.
        await process._prepare_open_topics()
        assert len(made) == 2

    _run(tmp_path, database, steps)


def test_with_the_guest_tags_off_each_role_gets_the_empty_state(database, tmp_path) -> None:
    async def steps(loop: Loop) -> None:
        await loop.init()
        engine = loop.process.engine
        await engine.data[DOMAIN][DATA_SETTINGS].async_set(guest_tags_enabled=False, enhanced_security=False)
        loop.put(Kind.SUBSCRIBE, ADMINISTRATOR, stream=1)
        whole = _fields((await loop.until(lambda: loop.sent(1)))[0][3])
        assert whole == {"enabled": False, "retention_days": 30, "tags": [], "sessions": [], "candidates": [], "here": []}
        # The read made no store, as the legacy read made none with the feature off.
        assert G.store_if_loaded(engine) is None

    _run(tmp_path, database, steps)
