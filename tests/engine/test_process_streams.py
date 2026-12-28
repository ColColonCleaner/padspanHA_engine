# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's process serves a stream of a topic as frames (process.py, streams.py, topics.py)."""
from __future__ import annotations

import asyncio
import io
import json
import queue
from pathlib import Path

import pytest

from padspan_engine import codec, topics
from padspan_engine.const import DATA_CAPTURE, DATA_LOST_AND_FOUND, DATA_MAPS, DATA_MOVEMENT, DOMAIN
from padspan_engine.contract import CONTRACT_VERSION, frames, messages
from padspan_engine.contract.frames import Frame, Kind
from padspan_engine.process import EXIT_OK, EngineProcess
from padspan_engine.storage import db, stored

WAIT_S = 20.0
SCALE = 0.1                         # a desktop window of 25ms and a wall window of 100ms
TABLE = Path(__file__).resolve().parents[2] / "tools" / "conversion" / "tables" / "topics.json"
KEYS = "ble:02:00:00:5A:5A:41"
STREAM_KINDS = (Kind.SNAPSHOT, Kind.DELTA, Kind.RESYNC)


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


class Loop:
    """A real frame loop with short windows, the frames that a test puts in, and the stream frames that came out."""

    def __init__(self, tmp_path: Path, database) -> None:
        self.pieces: queue.Queue = queue.Queue()
        self.sink = io.BytesIO()
        self.tmp_path = tmp_path
        self.process = EngineProcess(self.pieces.get, self.sink, heartbeat_s=60.0, database=database, data_dir=tmp_path / "data",
                                     window_scale=SCALE)

    def put(self, kind: int, message=None, stream: int = 0) -> None:
        payload = codec.dumps(messages.to_dict(message)) if message is not None else b""
        self.pieces.put(frames.encode(Frame(kind, stream, 0, payload)))

    def sent(self, stream: int | None = None) -> list[tuple[str, int, int, dict]]:
        """Each stream frame so far, as its kind's name, its stream, its seq and its decoded payload."""
        found = []
        for frame in frames.Decoder().feed(self.sink.getvalue()):
            if frame.kind in STREAM_KINDS and (stream is None or frame.stream == stream):
                found.append((Kind(frame.kind).name, frame.stream, frame.seq, codec.loads(frame.payload)))
        return found

    def replies(self, stream: int) -> list[dict]:
        """Each reply so far to the command frame of one stream number, as its decoded payload."""
        return [codec.loads(frame.payload) for frame in frames.Decoder().feed(self.sink.getvalue())
                if frame.kind == Kind.REPLY and frame.stream == stream]

    async def until(self, what):
        for _ in range(int(WAIT_S / 0.02)):
            found = what()
            if found:
                return found
            await asyncio.sleep(0.02)
        raise AssertionError("the process did not get there in time")

    async def init(self) -> None:
        (self.tmp_path / "config" / ".storage").mkdir(parents=True, exist_ok=True)
        self.put(Kind.INIT, messages.Init(config_dir=str(self.tmp_path / "config"), data_dir=str(self.tmp_path / "data"),
                                          contract_version=CONTRACT_VERSION))
        await self.until(lambda: self.process.started is not None)


def _run(tmp_path: Path, database, steps) -> Loop:
    async def run() -> Loop:
        loop = Loop(tmp_path, database)
        running = asyncio.create_task(loop.process.run())
        try:
            await steps(loop)
        finally:
            loop.pieces.put(b"")                                    # the end of stdin
            assert await asyncio.wait_for(running, WAIT_S) == EXIT_OK
        return loop

    return asyncio.run(run())


def test_each_topic_of_the_table_is_served_or_is_named_as_not_yet_served() -> None:
    table = json.loads(TABLE.read_text(encoding="utf-8"))["topics"]
    of_the_engine = sorted(name for name, row in table.items() if row["side"] == "engine")
    assert sorted((*topics.TOPICS, *topics.NOT_YET)) == of_the_engine
    assert not set(topics.TOPICS) & set(topics.NOT_YET)
    # The table's access rule of each served topic is the engine's: one content for each role, an administrator
    # alone, or a content for each role.
    assert not set(topics.ADMINISTRATOR_ONLY) & set(topics.BY_ROLE)
    for name in topics.TOPICS:
        expected = ("administrator only" if name in topics.ADMINISTRATOR_ONLY
                    else "a stream for each role" if name in topics.BY_ROLE else "each role")
        assert table[name]["access"] == expected, name


def test_the_topic_capture_is_for_an_administrator_and_holds_the_status_and_each_session(database, tmp_path) -> None:
    table = json.loads(TABLE.read_text(encoding="utf-8"))["topics"]["capture"]

    async def steps(loop: Loop) -> None:
        await loop.init()
        engine = loop.process.engine
        capture = engine.data[DOMAIN][DATA_CAPTURE]
        # A frame is no proof of the role: the engine refuses a member, as the bridge does before it.
        with pytest.raises(PermissionError):
            topics.state(engine, "capture", "member")
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="capture", role="member"), stream=1)
        refused = await loop.until(lambda: loop.sent(1))
        assert [(kind, payload["reason"]) for kind, _s, _q, payload in refused] == [("RESYNC", "not_allowed")] and loop.process.streams == {}

        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="capture", role="administrator"), stream=2)
        first = (await loop.until(lambda: loop.sent(2)))[0]
        status = first[3]["entities"]["status"]
        assert first[0] == "SNAPSHOT" and list(first[3]["entities"]) == ["status"]
        assert (status["recording"], status["enabled"], status["session_id"]) == (False, False, "")
        # The entity `status` and the sessions hold the fields that the topic table gives the stream.
        assert set(status) | {"sessions"} == set(table["streams"]["administrator"])

        session = capture.start_session({"t": "hdr", "sv": 1, "ver": "test", "dm": "sample", "poll_s": 5.0, "vw": 2, "vt": 2},
                                        minutes=5, sources=["example_receiver"], source_to_area={"example_receiver": "Office"},
                                        source_to_floor={"example_receiver": "main"})
        recording = (await loop.until(lambda: len(loop.sent(2)) == 2 and loop.sent(2)))[1]
        changed = recording[3]["upserts"]["status"]
        assert recording[0] == "DELTA" and (changed["recording"], changed["session_id"]) == (True, session)
        assert "enabled" not in changed, "a field that did not change is in the delta"
        await capture.async_stop("manual")
        await loop.until(lambda: any(f"session:{session}" in payload.get("upserts", {}) for _k, _s, _q, payload in loop.sent(2)))
        stopped = loop.sent(2)[-1][3]["upserts"]
        assert stopped["status"]["recording"] is False and stopped[f"session:{session}"]["stop_reason"] == "manual"

    _run(tmp_path, database, steps)


def test_a_subscribe_gets_the_snapshot_and_each_window_with_a_change_gets_one_delta(database, tmp_path) -> None:
    subscribe = messages.Subscribe(topic="lost_and_found", client_class="desktop", role="member")

    async def steps(loop: Loop) -> None:
        # Before the engine's start, the engine has no store to read.
        loop.put(Kind.SUBSCRIBE, subscribe, stream=7)
        early = await loop.until(lambda: loop.sent(7))
        assert early == [("RESYNC", 7, 0, {"reason": "not_ready", "epoch": loop.process.epoch, "event": "resync"})]
        await loop.init()
        loop.put(Kind.SUBSCRIBE, subscribe, stream=7)
        first = (await loop.until(lambda: len(loop.sent(7)) == 2 and loop.sent(7)))[1]
        # The frame's header carries the stream's number and the seq, and the payload carries the seq too.
        assert first == ("SNAPSHOT", 7, 0, {"seq": 0, "epoch": loop.process.epoch, "entities": {}, "event": "snapshot"})

        records = loop.process.engine.data[DOMAIN][DATA_LOST_AND_FOUND].records
        records[KEYS] = {"room": "Hall", "ts": 1_790_000_000.0, "label": "Example keys"}
        delta = (await loop.until(lambda: len(loop.sent(7)) == 3 and loop.sent(7)))[2]
        assert delta == ("DELTA", 7, 1, {"seq": 1, "epoch": loop.process.epoch, "removals": [], "event": "delta",
                                         "upserts": {KEYS: {"room": "Hall", "ts": 1_790_000_000.0, "label": "Example keys"}}})
        # A change that the store makes in place: the delta holds the changed field alone.
        records[KEYS]["room"] = "Kitchen"
        delta = (await loop.until(lambda: len(loop.sent(7)) == 4 and loop.sent(7)))[3]
        assert (delta[0], delta[2], delta[3]["upserts"]) == ("DELTA", 2, {KEYS: {"room": "Kitchen"}})
        # Ten windows with no change send nothing.
        await asyncio.sleep(0.25 * SCALE * 10)
        assert len(loop.sent(7)) == 4

        # A later client of the open stream gets the whole state at the stream's seq.
        loop.put(Kind.SUBSCRIBE, subscribe, stream=7)
        whole = (await loop.until(lambda: len(loop.sent(7)) == 5 and loop.sent(7)))[4]
        assert (whole[0], whole[2]) == ("SNAPSHOT", 2)
        assert whole[3]["entities"] == {KEYS: {"room": "Kitchen", "ts": 1_790_000_000.0, "label": "Example keys"}}
        # A client that comes back with its last seq gets the delta that it missed, with the same bytes' content.
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="lost_and_found", role="member", since_seq=1, epoch=loop.process.epoch),
                 stream=7)
        missed = (await loop.until(lambda: len(loop.sent(7)) == 6 and loop.sent(7)))[5]
        assert missed == delta
        # A client of another engine start takes a new snapshot.
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="lost_and_found", role="member", since_seq=1, epoch=loop.process.epoch - 1),
                 stream=7)
        other = (await loop.until(lambda: len(loop.sent(7)) == 7 and loop.sent(7)))[6]
        assert (other[0], other[3]["reason"]) == ("RESYNC", "epoch")
        assert loop.process.info()["streams"] == {"7": {"topic": "lost_and_found", "client_class": "desktop", "role": "member",
                                                        "seq": 2}}

        # After the unsubscribe, a change sends no frame, and the number is free.
        loop.put(Kind.UNSUBSCRIBE, stream=7)
        await loop.until(lambda: 7 not in loop.process.streams)
        records[KEYS]["room"] = "Den"
        await asyncio.sleep(0.25 * SCALE * 10)
        assert len(loop.sent(7)) == 7 and loop.process.info()["streams"] == {}

    loop = _run(tmp_path, database, steps)
    assert loop.process._window_tasks == {}, "a window's task outlived the process"


def test_a_subscribe_that_the_engine_cannot_serve_gets_a_resync_with_its_reason(database, tmp_path) -> None:
    async def steps(loop: Loop) -> None:
        await loop.init()
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="no such topic"), stream=1)
        assert json.loads(TABLE.read_text(encoding="utf-8"))["topics"]["alerts"]["side"] == "bridge"
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="alerts"), stream=2)              # a topic that the bridge serves
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="maps", client_class="phone"), stream=3)
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="maps", role="guest"), stream=4)
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="maps"), stream=0)                # the number of no stream
        loop.pieces.put(frames.encode(Frame(Kind.SUBSCRIBE, 5, 0, b"{not json")))
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="maps"), stream=6)
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="lost_and_found"), stream=6)      # another topic on the same number
        # A client that is ahead of the stream, with the right epoch.
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="maps", since_seq=9, epoch=loop.process.epoch), stream=6)
        sent = await loop.until(lambda: len(loop.sent()) == 9 and loop.sent())
        assert [(kind, stream, payload.get("reason")) for kind, stream, _seq, payload in sent] == [
            ("RESYNC", 1, "unknown_topic"), ("RESYNC", 2, "unknown_topic"), ("RESYNC", 3, "bad_request"), ("RESYNC", 4, "bad_request"),
            ("RESYNC", 0, "bad_request"), ("RESYNC", 5, "bad_request"), ("SNAPSHOT", 6, None), ("RESYNC", 6, "bad_request"),
            ("RESYNC", 6, "behind")]
        assert set(reason for _k, _s, reason in [(k, s, p.get("reason")) for k, s, _q, p in sent] if reason) <= set(messages.RESYNC_REASONS)
        assert sorted(loop.process.streams) == [6]

    _run(tmp_path, database, steps)


def test_the_topic_movement_is_one_stream_for_each_device_with_that_devices_last_60_room_changes(database, tmp_path) -> None:
    other = "ble:02:00:00:5A:5A:42"

    async def steps(loop: Loop) -> None:
        await loop.init()
        engine = loop.process.engine
        movement = engine.data[DOMAIN][DATA_MOVEMENT]
        # 70 changes of one device and 2 of another, with made-up times. Two changes of the first share one time.
        movement.entries = [{"device": KEYS, "label": "Example keys", "from": "Hall", "to": "Den", "ts": 1000.0 + min(n, 68)}
                            for n in range(70)]
        movement.entries += [{"device": other, "label": "Example tag", "from": "Den", "to": "Hall", "ts": 5000.0 + n} for n in range(2)]
        found = topics.state(engine, "movement", "member", {"device": KEYS})
        assert len(found) == topics.MOVEMENT_LIMIT == 60
        assert list(found)[0] == "1010.0" and list(found)[-2:] == ["1068.0", "1068.0#2"]
        assert all(entry["device"] == KEYS for entry in found.values())
        assert topics.state(engine, "movement", "member", {}) == {} and topics.state(engine, "movement", "member", {"device": "none"}) == {}
        # The parameter is part of the stream: each device has its own stream and its own seq.
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="movement", params={"device": KEYS}), stream=1)
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="movement", params={"device": other}), stream=2)
        first = await loop.until(lambda: len(loop.sent()) == 2 and loop.sent())
        assert [(kind, stream, len(payload["entities"])) for kind, stream, _seq, payload in first] == [("SNAPSHOT", 1, 60), ("SNAPSHOT", 2, 2)]
        movement.entries.append({"device": other, "label": "Example tag", "from": "Hall", "to": "Loft", "ts": 6000.0})
        await loop.until(lambda: len(loop.sent()) == 3)
        kind, stream, seq, payload = loop.sent()[2]
        assert (kind, stream, seq, list(payload["upserts"])) == ("DELTA", 2, 1, ["6000.0"]) and payload["upserts"]["6000.0"]["to"] == "Loft"
        # A subscribe on the first stream's number with another device does not fit that stream.
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="movement", params={"device": other}), stream=1)
        await loop.until(lambda: len(loop.sent()) == 4)
        assert (loop.sent()[3][0], loop.sent()[3][3]["reason"]) == ("RESYNC", "bad_request")

    _run(tmp_path, database, steps)


def test_the_topic_maps_gives_each_map_under_its_id_and_a_wall_stream_gets_its_delta_too(database, tmp_path) -> None:
    async def steps(loop: Loop) -> None:
        await loop.init()
        maps = loop.process.engine.data[DOMAIN][DATA_MAPS]
        maps.data = {"maps": [{"id": "m1", "name": "Example plan", "floor_id": "main", "receivers": []}, {"name": "no id"}]}
        assert topics.state(loop.process.engine, "maps", "member") == {"m1": maps.data["maps"][0]}
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="maps", client_class="desktop"), stream=1)
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="maps", client_class="wall"), stream=2)
        await loop.until(lambda: len(loop.sent()) == 2)
        assert [(kind, payload["entities"]["m1"]["name"]) for kind, _s, _q, payload in loop.sent()] == [
            ("SNAPSHOT", "Example plan"), ("SNAPSHOT", "Example plan")]
        maps.data["maps"][0]["receivers"].append({"id": "rx_hall"})
        await loop.until(lambda: len(loop.sent()) == 4)
        for number in (1, 2):
            kind, _stream, seq, payload = loop.sent(number)[1]
            assert (kind, seq, payload["upserts"]) == ("DELTA", 1, {"m1": {"receivers": [{"id": "rx_hall"}]}})

    _run(tmp_path, database, steps)
