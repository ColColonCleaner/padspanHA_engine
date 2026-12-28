# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's process sends a POLL frame after each poll of the solver (process.py, poll_message.py).

Each case is new. In the legacy build the solver's entities and the features at a poll's end read its result in Home
Assistant's process. In the engine the bridge reads it from the POLL frame. The cases run a real frame loop with the
stores and the solver that the engine's start makes, and a poll each second.
"""
from __future__ import annotations

import dataclasses

import pytest

from padspan_engine import codec, live_snapshot, poll_message, process
from padspan_engine import quiet_errors as Q
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.contract import frames, messages
from padspan_engine.contract.frames import Frame, Kind
from padspan_engine.storage import db, stored
from tests.engine.test_process_streams import Loop, _run

PHONE = "02:00:00:5A:5A:31"
RECEIVER = "02:00:00:5A:5A:F3"
GONE = "02:00:00:5A:5A:32"


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _raw(loop: Loop, kind: int, payload: dict) -> None:
    loop.pieces.put(frames.encode(Frame(kind, 0, 0, codec.dumps(payload))))


async def _start_polls(loop: Loop, init: bool = True) -> None:
    """INIT, a poll each second, the receivers, and the first batch, for which the first poll waits."""
    if init:
        await loop.init()
    await loop.process.engine.data[DOMAIN][DATA_SETTINGS].async_set(presence_poll_interval_s=1)
    _raw(loop, Kind.INPUT, {"kind": "receivers", "data": {"receivers": [], "callbacks": True, "per_address": False}})
    _raw(loop, Kind.BATCH, {"now": 100.0, "wall": 1_790_000_000.0 + 100.0, "records": [
        [messages.PATH_CALLBACK, PHONE, RECEIVER, -60, 99.5,
         {"name": "", "manufacturer_data": {"65535": "0102"}, "service_data": {}, "service_uuids": [], "connectable": False}]]})


def _out(loop: Loop, *kinds: int) -> list[tuple[int, dict]]:
    """Each frame of the kinds so far, as its kind and its decoded payload, in the order in which it went."""
    return [(frame.kind, codec.loads(frame.payload)) for frame in frames.Decoder().feed(loop.sink.getvalue()) if frame.kind in kinds]


def _polls(loop: Loop) -> list[dict]:
    return [payload for _kind, payload in _out(loop, Kind.POLL)]


def test_a_poll_frame_follows_each_poll_with_its_number(database, tmp_path) -> None:
    async def steps(loop: Loop) -> None:
        await _start_polls(loop)
        await loop.until(lambda: len(_polls(loop)) >= 2)
        first, second = (messages.from_dict(messages.Poll, payload) for payload in _polls(loop)[:2])
        assert (first.number, second.number) == (1, 2) and first.ok and second.ok
        assert first.interval_s == 1.0
        devices = [key for key in second.result if not key.startswith("__")]
        assert len(devices) == 1 and PHONE.lower() in devices[0].lower() and "__scanner_health__" in second.result
        assert loop.process.polls["told"] == len(_polls(loop)) <= loop.process.polls["done"]

    loop = _run(tmp_path, database, steps)
    told = loop.process._polls_told()
    assert told["told"] == len(_polls(loop)) == told["done"] and told["failed"] == 0
    assert Q.COUNTS.get("process:poll_message", 0) == 0


def test_each_poll_at_one_second_solves_on_a_build_of_its_own(database, tmp_path) -> None:
    """The shared build's time is 2.0s, so a poll each second met the build of the poll before it, with no new
    reading in it (snapshot_builder._solver_snapshot). No screen is open here, so each build is a poll's. A reading
    that arrives after the first poll is in the second poll's result."""
    taken: list[dict] = []

    async def steps(loop: Loop) -> None:
        await loop.init()
        held = loop.process.engine.data[DOMAIN]
        real = held[live_snapshot.DATA_SOURCE]

        async def source(engine) -> dict:
            taken.append(await real(engine))
            return taken[-1]
        held[live_snapshot.DATA_SOURCE] = source
        await _start_polls(loop, init=False)
        await loop.until(lambda: len(_polls(loop)) >= 1)
        _raw(loop, Kind.BATCH, {"now": 101.0, "wall": 1_790_000_000.0 + 101.0, "records": [
            [messages.PATH_CALLBACK, PHONE, RECEIVER, -48, 100.9,
             {"name": "", "manufacturer_data": {"65535": "0102"}, "service_data": {}, "service_uuids": [], "connectable": False}]]})
        await loop.until(lambda: len(_polls(loop)) >= 3)

    loop = _run(tmp_path, database, steps)
    assert len(taken) >= 3 and len({id(snap) for snap in taken}) == len(taken), "two polls took the same build"
    heard = [[(source["rssi"], source["age_s"]) for device, row in payload["result"].items() if not device.startswith("__")
              for source in row["sources"]] for payload in _polls(loop)[:2]]
    assert heard == [[(-60, 0.5)], [(-48, 0.1)]]
    assert loop.process._polls_told()["failed"] == 0


def test_an_event_of_a_poll_goes_before_its_poll_frame_and_goes_once(database, tmp_path) -> None:
    """In the legacy build a bus event of a poll fired inside the poll, before the solver's listeners ran."""
    fired: list[int] = []

    async def steps(loop: Loop) -> None:
        await loop.init()
        solver = loop.process.started.solver
        real = solver.async_refresh

        async def refresh_that_fires() -> None:
            await real()
            fired.append(len(fired) + 1)
            loop.process.engine.bus.async_fire("padspan_device_arrived", {"device_key": f"ble:{PHONE}", "poll": fired[-1]})
        solver.async_refresh = refresh_that_fires
        await _start_polls(loop, init=False)
        await loop.until(lambda: len(_polls(loop)) >= 3)

    loop = _run(tmp_path, database, steps)
    out = _out(loop, Kind.EVENT, Kind.POLL)
    events = [payload["data"]["poll"] for kind, payload in out if kind == Kind.EVENT]
    assert events == fired, "an event went twice, or an event went missing"
    # Each poll's event stands right before that poll's frame.
    order = [("event", payload["data"]["poll"]) if kind == Kind.EVENT else ("poll", payload["number"]) for kind, payload in out]
    assert order == [item for number in fired for item in (("event", number), ("poll", number))][:len(order)]
    assert loop.process.counts["events"] == len(fired)


def test_a_fault_in_the_message_stops_no_tick_and_is_counted(database, tmp_path, monkeypatch) -> None:
    def fails(*_args, **_named):
        raise RuntimeError("made-up fault")
    monkeypatch.setattr(poll_message, "build", fails)

    async def steps(loop: Loop) -> None:
        await _start_polls(loop)
        await loop.until(lambda: loop.process.polls["done"] >= 2)

    loop = _run(tmp_path, database, steps)
    assert _polls(loop) == [] and loop.process.polls["told"] == 0 and loop.process._polls_told()["told"] == 0
    assert Q.COUNTS["process:poll_message"] >= 2


def test_a_frame_that_the_pipe_does_not_take_is_counted_and_keeps_its_addresses(database, tmp_path, monkeypatch, capsys) -> None:
    """The process's send gives False with no error for a pipe that takes no frame and for a frame over the bound.
    Each such frame is counted, the first ones are logged, and the next frame that goes carries the addresses once."""
    monkeypatch.setattr(process, "POLL_FAULT_LOG_LINES", 1)
    refused: list[int] = []

    async def steps(loop: Loop) -> None:
        await loop.init()
        real = loop.process._send

        def send(kind: int, message=None, stream: int = 0, seq: int = 0) -> bool:
            if kind == Kind.POLL and len(refused) < 2:
                refused.append(message.number)
                return False
            return real(kind, message, stream, seq)
        loop.process._send = send
        loop.process.started.ingest.live.unfollowed.append(GONE)
        await _start_polls(loop, init=False)
        await loop.until(lambda: len(_polls(loop)) >= 2)

    loop = _run(tmp_path, database, steps)
    assert refused == [1, 2]
    first, second = _polls(loop)[:2]
    assert (first["number"], first["unfollowed"]) == (3, [GONE]) and second["unfollowed"] == []
    assert Q.COUNTS["process:poll_frame"] == 2 and Q.COUNTS.get("process:poll_message", 0) == 0
    told = loop.process._polls_told()
    assert told["done"] - told["told"] == 2
    lines = [line for line in capsys.readouterr().err.splitlines() if "POLL frame" in line]
    assert len(lines) == 1 and "poll 1 did not go" in lines[0]


def test_an_address_stays_in_the_feeds_list_until_a_message_carries_it(database, tmp_path, monkeypatch) -> None:
    """The first message cannot be encoded, so its addresses go back into the list, and the next message takes them."""
    real = poll_message.build
    calls: list[int] = []

    def first_fails(*args, **named):
        message = real(*args, **named)
        calls.append(1)
        if len(calls) == 1:
            return dataclasses.replace(message, result={"no JSON": {1, 2}})
        return message
    monkeypatch.setattr(poll_message, "build", first_fails)

    async def steps(loop: Loop) -> None:
        await loop.init()
        feed = loop.process.started.ingest.live
        feed.unfollowed.append(GONE)
        await _start_polls(loop, init=False)
        await loop.until(lambda: len(_polls(loop)) >= 1)
        assert feed.unfollowed == []

    loop = _run(tmp_path, database, steps)
    first = _polls(loop)[0]
    assert first["number"] == 2 and first["unfollowed"] == [GONE]
    assert all(payload["unfollowed"] == [] for payload in _polls(loop)[1:])
    assert Q.COUNTS["process:poll_message"] == 1 and loop.process.polls["told"] == len(_polls(loop))
