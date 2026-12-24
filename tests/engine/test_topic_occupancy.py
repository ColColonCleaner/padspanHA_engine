# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The topic `occupancy`: how many people are in the building and in each room, one content for each role
(topics.py).

Each case is new. The legacy read `occupancy_estimate` answered each user, and the Overview read it every 30s. The
topic's state is one entity `occupancy` with the fields of that read, and the engine makes it at most once in 30s
while a stream is open (topics.PREPARE_EVERY_S, process.py). The cases run a real frame loop with the stores that the
engine's start makes, and they move the time of the last make back, so no case waits for the interval. The rules of
the estimate are in tests/engine/test_ws_occupancy_engine.py and tests/engine/test_occupancy_people.py.
"""
from __future__ import annotations

import json

import pytest

from padspan_engine import start, topics, ws_occupancy
from padspan_engine.const import DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.contract.frames import Kind
from padspan_engine.storage import db, stored
from tests.engine.test_process_streams import TABLE, Loop, _run

MEMBER = messages.Subscribe(topic="occupancy", client_class="desktop", role="member")
ADMINISTRATOR = messages.Subscribe(topic="occupancy", client_class="desktop", role="administrator")
SETUP = messages.Subscribe(topic="setup", client_class="desktop", role="member")


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _counting(monkeypatch) -> list:
    """Counts each run of the estimate that a prepare of the topic makes."""
    made: list = []
    real = ws_occupancy.compute_occupancy_estimate

    async def counted(engine):
        made.append(1)
        return await real(engine)
    monkeypatch.setattr(ws_occupancy, "compute_occupancy_estimate", counted)
    return made


def test_each_role_gets_one_entity_with_the_fields_of_the_legacy_read(database, tmp_path) -> None:
    row = json.loads(TABLE.read_text(encoding="utf-8"))["topics"]["occupancy"]

    async def steps(loop: Loop) -> None:
        await loop.init()
        engine = loop.process.engine
        loop.put(Kind.SUBSCRIBE, MEMBER, stream=1)
        loop.put(Kind.SUBSCRIBE, ADMINISTRATOR, stream=2)
        member = (await loop.until(lambda: loop.sent(1)))[0]
        administrator = (await loop.until(lambda: loop.sent(2)))[0]
        assert member[0] == administrator[0] == "SNAPSHOT"
        assert list(member[3]["entities"]) == ["occupancy"] == list(administrator[3]["entities"])
        fields = member[3]["entities"]["occupancy"]
        assert fields == administrator[3]["entities"]["occupancy"]
        assert sorted(fields) == sorted(row["streams"]["each role"]) == sorted(row["reads"]["padspan_ha/occupancy_estimate"]["fields"])
        # The entity is what the legacy read gave: an empty house is nobody, with low confidence.
        assert fields == json.loads(json.dumps(await ws_occupancy.compute_occupancy_estimate(engine)))
        assert fields["total_estimate"] == 0 and fields["confidence"] == "low"

    _run(tmp_path, database, steps)


@pytest.fixture
def opened():
    held: list = []
    yield held
    stored.Store.waiting.clear()
    for connection in held:
        connection.close()


async def test_the_state_is_empty_before_a_prepare_and_after_a_release(opened, tmp_path) -> None:
    """The topic's function gives the state that the last prepare made, the same object for each role until the next
    one, and nothing before the first prepare or after the release."""
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    opened.append(connection)
    (tmp_path / "config" / ".storage").mkdir(parents=True, exist_ok=True)
    engine = Engine(database=connection, data_dir=tmp_path / "data", config_dir=tmp_path / "config")
    assert (await start.start(engine)).failed == {}
    assert topics.state(engine, "occupancy", "member") == {}
    await topics.PREPARE["occupancy"](engine)
    first = topics.state(engine, "occupancy", "member")
    assert list(first) == ["occupancy"] and first["occupancy"]["total_estimate"] == 0
    assert topics.state(engine, "occupancy", "administrator") is first is topics.state(engine, "occupancy", "member")
    await topics.PREPARE["occupancy"](engine)
    assert topics.state(engine, "occupancy", "member") is not first
    topics.RELEASE["occupancy"](engine)
    assert topics.state(engine, "occupancy", "member") == {} and topics._OCCUPANCY_STATE not in engine.data[DOMAIN]
    # Each role reads the same content, and a member may read it.
    assert "occupancy" not in topics.BY_ROLE and "occupancy" not in topics.ADMINISTRATOR_ONLY
    assert "occupancy" not in topics.NOT_YET and topics.PREPARE_EVERY_S["occupancy"] == 30.0


def test_the_engine_makes_the_state_at_most_once_in_the_interval(database, tmp_path, monkeypatch) -> None:
    """Two polls within the interval make the state once, a poll after the interval makes it again, and a topic that
    is not in the table gets a new state after each poll."""
    made = _counting(monkeypatch)
    setup_made: list = []
    real_setup = topics.PREPARE["setup"]

    async def setup_counted(engine):
        setup_made.append(1)
        await real_setup(engine)
    monkeypatch.setitem(topics.PREPARE, "setup", setup_counted)

    async def steps(loop: Loop) -> None:
        await loop.init()
        process = loop.process
        loop.put(Kind.SUBSCRIBE, MEMBER, stream=1)
        loop.put(Kind.SUBSCRIBE, SETUP, stream=2)
        await loop.until(lambda: loop.sent(1) and loop.sent(2))
        assert (len(made), len(setup_made)) == (1, 1) and "occupancy" in process._made_at
        await process._prepare_open_topics()
        await process._prepare_open_topics()
        assert (len(made), len(setup_made)) == (1, 3)
        process._made_at["occupancy"] -= topics.PREPARE_EVERY_S["occupancy"] + 1.0
        await process._prepare_open_topics()
        assert (len(made), len(setup_made)) == (2, 4)
        await process._prepare_open_topics()
        assert len(made) == 2

    _run(tmp_path, database, steps)


def test_a_new_first_stream_after_the_last_one_closed_gets_a_new_state(database, tmp_path, monkeypatch) -> None:
    """The release drops the time of the last make with the state, so the topic's next first stream gets a new state
    at once, within the interval too."""
    made = _counting(monkeypatch)

    async def steps(loop: Loop) -> None:
        await loop.init()
        process = loop.process
        loop.put(Kind.SUBSCRIBE, MEMBER, stream=1)
        await loop.until(lambda: loop.sent(1))
        assert len(made) == 1
        loop.put(Kind.UNSUBSCRIBE, stream=1)
        await loop.until(lambda: 1 not in process.streams)
        assert "occupancy" not in process._made_at and topics._OCCUPANCY_STATE not in process.engine.data[DOMAIN]
        loop.put(Kind.SUBSCRIBE, MEMBER, stream=3)
        await loop.until(lambda: loop.sent(3))
        assert len(made) == 2 and loop.sent(3)[0][0] == "SNAPSHOT"
        await process._prepare_open_topics()
        assert len(made) == 2

    _run(tmp_path, database, steps)
