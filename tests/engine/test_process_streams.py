# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's process serves commands and the streams of a topic as frames, with made-up commands and topics
(process.py, streams.py, command_registry.py)."""

from __future__ import annotations

import asyncio
import io
import queue

from padspan_engine import codec
from padspan_engine.command_registry import CommandError, CommandRegistry, field_of
from padspan_engine.contract import frames, messages
from padspan_engine.contract.frames import Frame, Kind
from padspan_engine.process import EXIT_OK, EngineProcess

WAIT_S = 20.0
SCALE = 0.1  # a desktop window of 25ms and a wall window of 100ms
STREAM_KINDS = (Kind.SNAPSHOT, Kind.DELTA, Kind.RESYNC)


class Loop:
    """A real frame loop with short windows, the frames that a test puts in, and the frames that came out."""

    def __init__(self, topics=None, commands: CommandRegistry | None = None) -> None:
        self.pieces: queue.Queue = queue.Queue()
        self.sink = io.BytesIO()
        self.process = EngineProcess(
            self.pieces.get, self.sink, heartbeat_s=60.0, topics=topics, commands=commands, window_scale=SCALE
        )

    def put(self, kind: int, message=None, stream: int = 0) -> None:
        payload = codec.dumps(messages.to_dict(message)) if message is not None else b""
        self.pieces.put(frames.encode(Frame(kind, stream, 0, payload)))

    def sent(self, stream: int | None = None) -> list[tuple[str, int, int, dict]]:
        """Each stream frame so far, as its kind's name, its stream, its seq and its decoded payload."""
        return [
            (Kind(frame.kind).name, frame.stream, frame.seq, codec.loads(frame.payload))
            for frame in frames.Decoder().feed(self.sink.getvalue())
            if frame.kind in STREAM_KINDS and (stream is None or frame.stream == stream)
        ]

    def replies(self) -> dict[int, messages.Reply]:
        """Each reply so far by its request number."""
        return {
            frame.stream: messages.from_dict(messages.Reply, codec.loads(frame.payload))
            for frame in frames.Decoder().feed(self.sink.getvalue())
            if frame.kind == Kind.REPLY
        }

    async def until(self, what):
        for _ in range(int(WAIT_S / 0.02)):
            found = what()
            if found:
                return found
            await asyncio.sleep(0.02)
        raise AssertionError("the process did not get there in time")


def _run(loop_of, steps, after=None) -> Loop:
    """Runs the steps against a real frame loop. `after` looks at the process once it stopped, before the test's own loop ends:
    that loop cancels each task that is left, so a later look cannot tell who ended a task."""

    async def run() -> Loop:
        loop = loop_of()
        running = asyncio.create_task(loop.process.run())
        try:
            await steps(loop)
        finally:
            loop.pieces.put(b"")  # the end of stdin
            assert await asyncio.wait_for(running, WAIT_S) == EXIT_OK
        if after is not None:
            after(loop)
        return loop

    return asyncio.run(run())


def test_a_subscribe_gets_the_snapshot_and_each_window_with_a_change_gets_one_delta() -> None:
    tags = {}
    subscribe = messages.Subscribe(topic="tags", client_class="desktop", role="member")

    async def steps(loop: Loop) -> None:
        epoch = loop.process.epoch
        loop.put(Kind.SUBSCRIBE, subscribe, stream=7)
        first = (await loop.until(lambda: loop.sent(7)))[0]
        # The frame's header carries the stream's number and the seq, and the payload carries the seq too.
        assert first == ("SNAPSHOT", 7, 0, {"seq": 0, "epoch": epoch, "entities": {}, "event": "snapshot"})
        tags["1"] = {"room": "Hall", "name": "Example keys"}
        delta = (await loop.until(lambda: len(loop.sent(7)) == 2 and loop.sent(7)))[1]
        assert delta == (
            "DELTA",
            7,
            1,
            {
                "seq": 1,
                "epoch": epoch,
                "removals": [],
                "event": "delta",
                "upserts": {"1": {"room": "Hall", "name": "Example keys"}},
            },
        )
        # A change that the topic makes in place: the delta holds the changed field alone.
        tags["1"]["room"] = "Kitchen"
        delta = (await loop.until(lambda: len(loop.sent(7)) == 3 and loop.sent(7)))[2]
        assert (delta[0], delta[2], delta[3]["upserts"]) == ("DELTA", 2, {"1": {"room": "Kitchen"}})
        # Ten windows with no change send nothing.
        await asyncio.sleep(0.25 * SCALE * 10)
        assert len(loop.sent(7)) == 3

        # A later client of the open stream gets the whole state at the stream's seq.
        loop.put(Kind.SUBSCRIBE, subscribe, stream=7)
        whole = (await loop.until(lambda: len(loop.sent(7)) == 4 and loop.sent(7)))[3]
        assert (whole[0], whole[2], whole[3]["entities"]) == (
            "SNAPSHOT",
            2,
            {"1": {"room": "Kitchen", "name": "Example keys"}},
        )
        # A client that comes back with its last seq gets the delta that it missed.
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="tags", since_seq=1, epoch=epoch), stream=7)
        assert (await loop.until(lambda: len(loop.sent(7)) == 5 and loop.sent(7)))[4] == delta
        # A client from another engine start takes a new snapshot.
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="tags", since_seq=1, epoch=epoch - 1), stream=7)
        other = (await loop.until(lambda: len(loop.sent(7)) == 6 and loop.sent(7)))[5]
        assert (other[0], other[3]["reason"]) == ("RESYNC", "epoch")
        assert loop.process.info()["streams"] == {
            "7": {"topic": "tags", "client_class": "desktop", "role": "member", "seq": 2}
        }

        # After the unsubscribe, a change sends no frame, and the number is free.
        loop.put(Kind.UNSUBSCRIBE, stream=7)
        await loop.until(lambda: 7 not in loop.process.streams)
        tags["1"]["room"] = "Den"
        await asyncio.sleep(0.25 * SCALE * 10)
        assert len(loop.sent(7)) == 6 and loop.process.info()["streams"] == {}

    def after(_loop: Loop) -> None:
        left = [task.get_name() for task in asyncio.all_tasks() if task.get_name().startswith("padspan-engine-")]
        assert left == [], "a window's task outlived the process"

    _run(lambda: Loop({"tags": lambda _role, _params: tags}), steps, after)


def test_a_topic_with_a_parameter_has_a_stream_for_each_value_and_each_class_has_its_window() -> None:
    walks = {"1": {"100.0": {"to": "Den"}}, "2": {}}

    async def steps(loop: Loop) -> None:
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="walk", params={"device": "1"}), stream=1)
        loop.put(
            Kind.SUBSCRIBE, messages.Subscribe(topic="walk", params={"device": "2"}, client_class="wall"), stream=2
        )
        await loop.until(lambda: len(loop.sent()) == 2)
        assert [(kind, stream, payload["entities"]) for kind, stream, _seq, payload in loop.sent()] == [
            ("SNAPSHOT", 1, walks["1"]),
            ("SNAPSHOT", 2, {}),
        ]
        walks["2"]["200.0"] = {"to": "Hall"}
        await loop.until(lambda: len(loop.sent()) == 3)
        assert loop.sent()[2][:3] == ("DELTA", 2, 1) and loop.sent()[2][3]["upserts"] == {"200.0": {"to": "Hall"}}
        # A subscribe on the first stream's number with another device does not fit that stream.
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="walk", params={"device": "2"}), stream=1)
        await loop.until(lambda: len(loop.sent(1)) == 2)
        assert (loop.sent(1)[1][0], loop.sent(1)[1][3]["reason"]) == ("RESYNC", "bad_request")

    _run(lambda: Loop({"walk": lambda _role, params: walks[params["device"]]}), steps)


def test_a_subscribe_that_the_engine_cannot_serve_gets_a_resync_with_its_reason() -> None:
    def secrets(role: str, _params: dict) -> dict:
        if role != "administrator":
            raise PermissionError(role)
        return {}

    def broken(_role: str, _params: dict) -> dict:
        raise RuntimeError("no state now")

    async def steps(loop: Loop) -> None:
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="no such topic"), stream=1)
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="secrets"), stream=2)
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="tags", client_class="phone"), stream=3)
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="tags", role="guest"), stream=4)
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="tags"), stream=0)  # the number that means no stream
        loop.pieces.put(frames.encode(Frame(Kind.SUBSCRIBE, 5, 0, b"{not json")))
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="broken"), stream=6)
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="tags"), stream=7)
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="secrets"), stream=7)  # another topic on the same number
        # A client that is ahead of the stream, with the right epoch.
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="tags", since_seq=9, epoch=loop.process.epoch), stream=7)
        sent = await loop.until(lambda: len(loop.sent()) == 10 and loop.sent())
        reasons = [(kind, stream, payload.get("reason")) for kind, stream, _seq, payload in sent]
        assert reasons == [
            ("RESYNC", 1, "unknown_topic"),
            ("RESYNC", 2, "not_allowed"),
            ("RESYNC", 3, "bad_request"),
            ("RESYNC", 4, "bad_request"),
            ("RESYNC", 0, "bad_request"),
            ("RESYNC", 5, "bad_request"),
            ("RESYNC", 6, "not_ready"),
            ("SNAPSHOT", 7, None),
            ("RESYNC", 7, "bad_request"),
            ("RESYNC", 7, "behind"),
        ]
        assert {reason for _kind, _stream, reason in reasons if reason} <= set(messages.RESYNC_REASONS)
        assert sorted(loop.process.streams) == [7] and loop.process.counts["stream_faults"] == 1

    _run(lambda: Loop({"tags": lambda _role, _params: {}, "secrets": secrets, "broken": broken}), steps)


def test_a_topic_that_fails_in_a_window_costs_no_other_stream_its_delta() -> None:
    tags, faulty = {}, [False]

    def sometimes(_role: str, _params: dict) -> dict:
        if faulty[0]:
            raise RuntimeError("no state now")
        return {"1": {"on": True}}

    async def steps(loop: Loop) -> None:
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="sometimes"), stream=1)
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="tags"), stream=2)
        await loop.until(lambda: len(loop.sent()) == 2)
        faulty[0] = True
        await loop.until(lambda: loop.process.counts["stream_faults"] >= 1)
        tags["1"] = {"room": "Hall"}
        assert (await loop.until(lambda: len(loop.sent(2)) == 2 and loop.sent(2)))[1][3]["upserts"] == tags
        # The stream of the topic that failed is still open, with the state that its clients hold.
        assert len(loop.sent(1)) == 1 and sorted(loop.process.streams) == [1, 2]

    _run(lambda: Loop({"tags": lambda _role, _params: tags, "sometimes": sometimes}), steps)


def test_a_command_runs_as_a_task_and_each_way_to_end_it_gives_its_reply() -> None:
    gate = asyncio.Event()

    async def slow(_data):
        await gate.wait()
        return {"slow": True}

    async def double(data):
        return {"twice": 2 * field_of(data, "number", int)}

    async def refuse(data):
        raise CommandError(
            "not_found",
            f"{data['room']} is not a room.",
            translation_key="room_not_found",
            translation_placeholders={"room": data["room"]},
        )

    async def fail(_data):
        raise RuntimeError("a fault")

    async def no_json(_data):
        return {"when": object()}

    commands = CommandRegistry()
    for name, handler in (("slow", slow), ("double", double), ("refuse", refuse), ("fail", fail), ("no_json", no_json)):
        commands.register(f"padspan_ha/{name}", handler)

    async def steps(loop: Loop) -> None:
        def ask(name: str, request: int, **data) -> None:
            loop.put(Kind.COMMAND, messages.Command(type=f"padspan_ha/{name}", data=data), stream=request)

        ask("slow", 1)
        ask("double", 2, number=21)
        ask("double", 3, number=True)
        ask("refuse", 4, room="Attic")
        ask("fail", 5)
        ask("no_json", 6)
        replies = await loop.until(lambda: len(loop.replies()) == 5 and loop.replies())
        assert 1 not in replies, "a command that waits held up no other command"
        assert replies[2] == messages.Reply(ok=True, result={"twice": 42})
        assert (replies[3].ok, replies[3].code) == (False, "invalid_format") and "number" in replies[3].error
        assert replies[4] == messages.Reply(
            ok=False,
            error="Attic is not a room.",
            code="not_found",
            translation_key="room_not_found",
            translation_placeholders={"room": "Attic"},
        )
        assert (replies[5].ok, replies[5].code, replies[5].error) == (False, "failed", "RuntimeError: a fault")
        assert (replies[6].ok, replies[6].code) == (False, "failed")
        gate.set()
        assert (await loop.until(lambda: loop.replies().get(1))).result == {"slow": True}

    _run(lambda: Loop(commands=commands), steps)


def test_a_command_that_still_runs_ends_with_the_engine() -> None:
    ended = []

    async def endless(_data):
        try:
            await asyncio.Event().wait()
        finally:
            ended.append(True)

    commands = CommandRegistry()
    commands.register("padspan_ha/endless", endless)

    async def steps(loop: Loop) -> None:
        loop.put(Kind.COMMAND, messages.Command(type="padspan_ha/endless"), stream=1)
        await loop.until(lambda: loop.process.counts["commands"] == 1)
        await asyncio.sleep(0)  # the task starts

    def after(loop: Loop) -> None:
        assert ended == [True], "the command outlived the engine"
        assert loop.replies() == {}

    _run(lambda: Loop(commands=commands), steps, after)
