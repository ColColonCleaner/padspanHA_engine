# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""After an act, the engine makes the state of each open prepared topic again at once (process.py, topics.py).

Each case is new. The legacy panel read again at once after a command of its own: the Guests view after each of its
commands, the Calibration view after each of its acts, and the device list after a handler that emptied the live
snapshot's cache. A stream has no read that a client can repeat, so the engine makes the state. A command with the
class `read` in the commands tables changes nothing (commands.READS), and a refused command changed nothing, so
neither makes a state. The cases run a real frame loop with the stores that the engine's start makes, and no case
runs a poll of the solver.
"""
from __future__ import annotations

import asyncio

import pytest

from padspan_engine import commands, topics
from padspan_engine.contract import messages
from padspan_engine.contract.frames import Kind
from padspan_engine.storage import db, stored
from tests.engine.test_process_streams import Loop, _run

PREPARED = ("calibration", "devices", "guests", "house3d", "occupancy", "setup")
FORGET = messages.Command(type="padspan_ha/lost_and_found_forget", data={"key": "ble:02:00:00:5A:5A:41"})
OVERLAP = messages.Command(type="padspan_ha/rooms_overlap", data={"rooms": {}})
NO_KEY = messages.Command(type="padspan_ha/lost_and_found_forget", data={})


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _counting(monkeypatch) -> dict[str, int]:
    """Counts each make of each prepared topic's state."""
    made = {topic: 0 for topic in PREPARED}
    for topic in PREPARED:
        async def counted(engine, topic=topic, real=topics.PREPARE[topic]):
            made[topic] += 1
            await real(engine)
        monkeypatch.setitem(topics.PREPARE, topic, counted)
    return made


def _subscribe(loop: Loop, topic: str, stream: int) -> None:
    loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic=topic, client_class="desktop", role="administrator"), stream=stream)


def test_an_act_makes_the_state_of_each_open_prepared_topic_again_at_once(database, tmp_path, monkeypatch) -> None:
    """The topic occupancy keeps its interval: the legacy Overview read the estimate every 30s and at no other time."""
    assert sorted(topics.PREPARE) == sorted(PREPARED), "a new prepared topic needs its place in this case"
    made = _counting(monkeypatch)

    async def steps(loop: Loop) -> None:
        await loop.init()
        for number, topic in enumerate(PREPARED, start=1):
            _subscribe(loop, topic, number)
        await loop.until(lambda: all(loop.sent(number) for number in range(1, len(PREPARED) + 1)))
        assert made == {topic: 1 for topic in PREPARED}
        loop.put(Kind.COMMAND, FORGET, stream=20)
        assert (await loop.until(lambda: loop.replies(20)))[0]["ok"] is True
        await loop.until(lambda: made["setup"] == 2)
        assert made == {"calibration": 2, "devices": 2, "guests": 2, "house3d": 2, "occupancy": 1, "setup": 2}
        assert loop.process.polls["done"] == 0

    _run(tmp_path, database, steps)


def test_an_act_makes_no_state_of_a_topic_with_no_stream(database, tmp_path, monkeypatch) -> None:
    made = _counting(monkeypatch)

    async def steps(loop: Loop) -> None:
        await loop.init()
        _subscribe(loop, "setup", 1)
        await loop.until(lambda: loop.sent(1))
        loop.put(Kind.COMMAND, FORGET, stream=20)
        await loop.until(lambda: made["setup"] == 2)
        assert made == {"calibration": 0, "devices": 0, "guests": 0, "house3d": 0, "occupancy": 0, "setup": 2}

    _run(tmp_path, database, steps)


def test_a_read_and_a_refused_act_make_no_state(database, tmp_path, monkeypatch) -> None:
    made = _counting(monkeypatch)

    async def steps(loop: Loop) -> None:
        await loop.init()
        _subscribe(loop, "setup", 1)
        await loop.until(lambda: loop.sent(1))
        assert OVERLAP.type in commands.READS and NO_KEY.type not in commands.READS
        loop.put(Kind.COMMAND, OVERLAP, stream=20)
        assert (await loop.until(lambda: loop.replies(20)))[0]["ok"] is True
        loop.put(Kind.COMMAND, NO_KEY, stream=21)
        assert (await loop.until(lambda: loop.replies(21)))[0]["ok"] is False
        await asyncio.sleep(0.2)
        assert made["setup"] == 1

    _run(tmp_path, database, steps)


def test_acts_that_end_while_a_pass_runs_share_one_more_pass(database, tmp_path, monkeypatch) -> None:
    """Five acts end while the first pass waits. The engine makes the state once more for the five, never five times."""
    made = _counting(monkeypatch)

    async def steps(loop: Loop) -> None:
        await loop.init()
        _subscribe(loop, "setup", 1)
        await loop.until(lambda: loop.sent(1))
        gate = asyncio.Event()

        async def held(engine, real=topics.PREPARE["setup"]):
            await gate.wait()
            await real(engine)
        monkeypatch.setitem(topics.PREPARE, "setup", held)
        for number in range(20, 25):
            loop.put(Kind.COMMAND, FORGET, stream=number)
        await loop.until(lambda: all(loop.replies(number) for number in range(20, 25)))
        assert made["setup"] == 1
        gate.set()
        await loop.until(lambda: made["setup"] == 3)
        await asyncio.sleep(0.2)
        assert made["setup"] == 3

    _run(tmp_path, database, steps)


def test_a_poll_and_an_act_never_make_one_topics_state_at_the_same_time(database, tmp_path, monkeypatch) -> None:
    """The pass after a poll and the pass after an act take turns, so one prepare of a topic ends before the next."""
    running, most = [0], [0]

    async def steps(loop: Loop) -> None:
        await loop.init()
        _subscribe(loop, "setup", 1)
        await loop.until(lambda: loop.sent(1))

        async def watched(engine, real=topics.PREPARE["setup"]):
            running[0] += 1
            most[0] = max(most[0], running[0])
            await asyncio.sleep(0.05)
            await real(engine)
            running[0] -= 1
        monkeypatch.setitem(topics.PREPARE, "setup", watched)
        loop.put(Kind.COMMAND, FORGET, stream=20)
        await loop.until(lambda: running[0] == 1)
        await loop.process._prepare_open_topics()
        await loop.until(lambda: running[0] == 0)
        assert most[0] == 1

    _run(tmp_path, database, steps)
