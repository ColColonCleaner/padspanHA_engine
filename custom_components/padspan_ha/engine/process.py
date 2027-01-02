# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's process: start, heartbeat, commands, streams and stop (CONVERSION_PLAN.md, section 7).

The bridge writes frames to this process's stdin and reads frames from its
stdout. The process:

- takes the exclusive lock on its data folder, or says that another engine holds it and exits with code 3;
- opens the database while the heartbeat runs, or says why it does not open and exits with code 4 (storage/database.py);
- creates the database from the pre-engine version's store files at the first start, or says why it cannot and exits
  with code 5 (first_start.py);
- sends HELLO with the contract version and its epoch, a number that changes at each start;
- sends HEARTBEAT at a fixed interval;
- keeps the INIT message, which names the folders and Home Assistant's own settings;
- runs each COMMAND as a task and answers it with a REPLY on the same request number (command_registry.py);
- sends each request from the engine to the bridge and hands the RESULT to the rule that waits (bridge_calls.py);
- serves each stream of a topic: a snapshot on a SUBSCRIBE, and one delta for each window with a change (streams.py);
- stops on SHUTDOWN, and when stdin ends, so no engine outlives its parent. It then writes the open batch and closes
  the database.

Its stdout carries frames only. `sys.stdout` points at stderr from the start,
so a stray `print` cannot corrupt a frame.

The frame loop runs on an asyncio loop. A thread reads stdin and hands each
piece to the loop.

`main` starts the engine with no command, no topic and no request of its own.
The one command that it answers is `padspan_engine/info`.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, BinaryIO

from . import codec, first_start, streams
from .bridge_calls import BridgeCalls
from .command_registry import UNKNOWN, CommandRegistry
from .contract import CONTRACT_VERSION, frames, messages
from .contract.frames import Frame, Kind
from .lock import EngineLock
from .storage.connection import DatabaseRefused
from .storage.database import Database, wall_clock_ms

EXIT_OK = 0
EXIT_PROTOCOL = 2
EXIT_LOCKED = 3
EXIT_DATABASE = 4
EXIT_UPGRADE = 5
LOCK_NAME = "padspan_engine.lock"
INFO_COMMAND = "padspan_engine/info"
READ_SIZE = 65536
# How many faults of the streams get a log line. Each one is counted.
STREAM_FAULT_LOG_LINES = 5

# The state of one topic: a function of the stream's role and the topic's parameters that gives the entities, each one
# an object under its id. It raises PermissionError for a role that may not read the topic.
Topic = Callable[[str, dict[str, Any]], streams.Entities]


def take_stdout() -> BinaryIO:
    """The binary stream for frames. After the call, `sys.stdout` is stderr."""
    out = sys.stdout.buffer
    sys.stdout = sys.stderr
    return out


def stdin_reader() -> Callable[[], bytes]:
    """A function that gives the next piece of stdin, and no bytes at its end.

    It reads the file descriptor and not `sys.stdin.buffer`. With a thread that waited in the buffered reader, the
    process ended with exit code 0xC0000005 on Windows at each stop, measured with Python 3.13. A read of the file
    descriptor takes no lock on a Python object, and the process ends with its own exit code.
    """
    fd = sys.stdin.fileno()
    if sys.platform == "win32":
        import msvcrt

        msvcrt.setmode(fd, os.O_BINARY)
    return lambda: os.read(fd, READ_SIZE)


def log(text: str) -> None:
    print(f"padspan_engine: {text}", file=sys.stderr, flush=True)


class EngineProcess:
    """The frame loop of one engine process, on an asyncio loop."""

    def __init__(
        self,
        read: Callable[[], bytes],
        sink: BinaryIO,
        heartbeat_s: float = 1.0,
        *,
        commands: CommandRegistry | None = None,
        topics: Mapping[str, Topic] | None = None,
        bridge: BridgeCalls | None = None,
        database: Database | None = None,
        window_scale: float = 1.0,
    ) -> None:
        self._read_piece = read
        self._sink = sink
        self._heartbeat_s = heartbeat_s
        self.commands = commands if commands is not None else CommandRegistry()
        self.topics: Mapping[str, Topic] = topics if topics is not None else {}
        self.bridge = bridge if bridge is not None else BridgeCalls()
        self.database = database
        # The task that opens the database and then cares for it, and the exit code when the database does not open.
        self._database_task: asyncio.Task[None] | None = None
        self._exit_code: int | None = None
        # Each open stream by its number, and the task that ends each window of a client class (streams.py). A test
        # makes the windows shorter with `window_scale`.
        self.streams: dict[int, streams.Stream] = {}
        self._window_tasks: dict[str, asyncio.Task[None]] = {}
        self._window_scale = window_scale
        # The commands that run now. The loop holds only a weak reference to a task, so this set keeps each one alive.
        self._command_tasks: set[asyncio.Task[None]] = set()
        self._started = time.monotonic()
        self.epoch = time.time_ns() // 1_000_000
        self.init: messages.Init | None = None
        self._init_arrived = asyncio.Event()
        self.counts = {
            "unknown_kinds": 0,
            "not_handled_yet": 0,
            "bad_payloads": 0,
            "commands": 0,
            "requests": 0,
            "stream_faults": 0,
        }

    def _read(self, loop: asyncio.AbstractEventLoop, inbox: asyncio.Queue[bytes | None]) -> None:
        """Runs in its own thread: each piece of stdin goes to the loop's inbox, and None marks its end."""

        def _hand_over(item: bytes | None) -> bool:
            try:
                loop.call_soon_threadsafe(inbox.put_nowait, item)
            except RuntimeError:  # the loop closed: the engine stops
                return False
            return True

        try:
            while True:
                data = self._read_piece()
                if not data or not _hand_over(data):
                    break
        except (OSError, ValueError):
            pass
        _hand_over(None)

    def _write(self, frame: Frame) -> bool:
        """Writes one frame. False when the parent no longer reads."""
        try:
            self._sink.write(frames.encode(frame))
            self._sink.flush()
        except (OSError, ValueError):
            return False
        return True

    def _send(self, kind: int, message: Any, stream: int = 0) -> bool:
        return self._write(Frame(kind, stream, 0, codec.dumps(messages.to_dict(message))))

    def info(self) -> dict[str, Any]:
        """What the engine says about itself, for the diagnostics and for the test of the import boundary."""
        return {
            "contract_version": CONTRACT_VERSION,
            "epoch": self.epoch,
            "pid": os.getpid(),
            "uptime_s": time.monotonic() - self._started,
            "init": self.init is not None,
            "counts": dict(self.counts),
            "bridge": dict(self.bridge.counts),
            "database": self.database.info() if self.database is not None else None,
            "streams": {
                str(number): {
                    "topic": stream.topic,
                    "client_class": stream.client_class,
                    "role": stream.role,
                    "seq": stream.seq,
                }
                for number, stream in sorted(self.streams.items())
            },
            "modules": sorted({name.split(".")[0] for name in sys.modules}),
        }

    # -- frames from the bridge --------------------------------------------------------------------------------------

    def _handle(self, frame: Frame) -> bool | None:
        """True to continue, False when the parent is gone, None on SHUTDOWN."""
        if frame.kind == Kind.SHUTDOWN:
            return None
        if frame.kind == Kind.INIT:
            self._init(frame)
        elif frame.kind == Kind.COMMAND:
            return self._command(frame)
        elif frame.kind == Kind.RESULT:
            self._result(frame)
        elif frame.kind == Kind.SUBSCRIBE:
            return self._subscribe(frame)
        elif frame.kind == Kind.UNSUBSCRIBE:
            self.streams.pop(frame.stream, None)
        elif frame.kind in (Kind.BATCH, Kind.INPUT):  # no part of the engine reads these two yet
            self.counts["not_handled_yet"] += 1
        else:
            self.counts["unknown_kinds"] += 1
        return True

    def _init(self, frame: Frame) -> None:
        try:
            self.init = messages.from_dict(messages.Init, codec.loads(frame.payload))
        except (codec.CodecError, messages.ContractError) as err:
            self.counts["bad_payloads"] += 1
            log(f"an INIT frame that is not an Init message: {err}")
            return
        self._init_arrived.set()
        if self.init.contract_version != CONTRACT_VERSION:
            log(
                f"the bridge speaks contract version {self.init.contract_version}, and the engine speaks {CONTRACT_VERSION}"
            )

    def _command(self, frame: Frame) -> bool:
        try:
            command = messages.from_dict(messages.Command, codec.loads(frame.payload))
        except (codec.CodecError, messages.ContractError) as err:
            self.counts["bad_payloads"] += 1
            return self._send(
                Kind.REPLY, messages.Reply(ok=False, error=str(err), code="bad_payload"), stream=frame.stream
            )
        if command.type == INFO_COMMAND:
            return self._send(Kind.REPLY, messages.Reply(ok=True, result=self.info()), stream=frame.stream)
        if command.type not in self.commands:
            reply = messages.Reply(ok=False, error=f"the engine has no command {command.type}", code=UNKNOWN)
            return self._send(Kind.REPLY, reply, stream=frame.stream)
        # A command runs as a task, so a command that takes time holds up no other frame. Its reply carries the
        # command frame's stream number, which is the bridge's number for the request.
        self.counts["commands"] += 1
        task = asyncio.get_running_loop().create_task(
            self._run_command(frame.stream, command), name=f"padspan-engine-command-{frame.stream}"
        )
        self._command_tasks.add(task)
        task.add_done_callback(self._command_tasks.discard)
        return True

    async def _run_command(self, number: int, command: messages.Command) -> None:
        reply = await self.commands.run(command.type, command.data)
        try:
            self._send(Kind.REPLY, reply, stream=number)
        except codec.CodecError as err:  # a result that JSON cannot hold
            log(f"the command {command.type} gave a result that no reply can carry: {err}")
            self._send(
                Kind.REPLY,
                messages.Reply(ok=False, error=f"the result is not a JSON value: {err}", code="failed"),
                stream=number,
            )

    def _result(self, frame: Frame) -> None:
        """The bridge's answer to one request of the engine. It ends the wait of the rule that asked."""
        try:
            result = messages.from_dict(messages.Result, codec.loads(frame.payload))
        except (codec.CodecError, messages.ContractError) as err:
            self.counts["bad_payloads"] += 1
            result = messages.Result(ok=False, error=f"a RESULT frame that is not a Result message: {err}")
        self.bridge.answer(frame.stream, result)

    def _send_requests(self) -> bool:
        """Each request of the engine that waits goes to the bridge, with its number in the stream field. False when
        the parent no longer reads."""
        for number, request in self.bridge.take():
            if not self._send(Kind.REQUEST, request, stream=number):
                return False
            self.counts["requests"] += 1
        return True

    # -- streams ----------------------------------------------------------------------------------------------------

    def _send_event(self, number: int, event: streams.Event) -> bool:
        """One event of a stream as a frame, with the payload's bytes as the stream made them."""
        kind = {"snapshot": Kind.SNAPSHOT, "delta": Kind.DELTA, "resync": Kind.RESYNC}[event.kind]
        return self._write(Frame(kind, number, event.seq, event.payload))

    def _resync(self, number: int, reason: str) -> bool:
        return self._send(Kind.RESYNC, messages.Resync(reason=reason, epoch=self.epoch), stream=number)

    def _subscribe(self, frame: Frame) -> bool:
        """A SUBSCRIBE frame names a stream by the frame's stream number. For a number that holds no stream, the
        engine makes the stream from the topic's state and sends its snapshot. For a number that holds one, a client
        that comes back gets each delta that it missed, and any other client gets the snapshot. Each case that the
        engine cannot serve gets a resync with its reason. False when the parent no longer reads."""
        try:
            request = messages.from_dict(messages.Subscribe, codec.loads(frame.payload))
        except (codec.CodecError, messages.ContractError) as err:
            self.counts["bad_payloads"] += 1
            log(f"a SUBSCRIBE frame that is not a Subscribe message: {err}")
            return self._resync(frame.stream, messages.RESYNC_BAD_REQUEST)
        number = frame.stream
        if number == 0:  # the number 0 is for the frames with no stream
            self.counts["bad_payloads"] += 1
            return self._resync(number, messages.RESYNC_BAD_REQUEST)
        stream = self.streams.get(number)
        if stream is None:
            return self._begin(number, request)
        if (request.topic, request.client_class, request.role, dict(request.params)) != (
            stream.topic,
            stream.client_class,
            stream.role,
            stream.params,
        ):
            self.counts["bad_payloads"] += 1
            return self._resync(number, messages.RESYNC_BAD_REQUEST)
        if not request.epoch and not request.since_seq:
            return self._send_event(number, stream.snapshot())
        missed = stream.since(request.since_seq, request.epoch, time.monotonic())
        if missed is None:
            return self._resync(
                number, messages.RESYNC_EPOCH if request.epoch != self.epoch else messages.RESYNC_BEHIND
            )
        return all(self._send_event(number, event) for event in missed)

    def _begin(self, number: int, request: messages.Subscribe) -> bool:
        """Makes the stream of a number that holds none, from the topic's state, and sends its snapshot."""
        topic = self.topics.get(request.topic)
        if topic is None:
            return self._resync(number, messages.RESYNC_UNKNOWN_TOPIC)
        try:
            stream = streams.Stream(request.topic, request.client_class, request.role, self.epoch, request.params)
        except ValueError as err:
            log(f"a SUBSCRIBE frame for the topic {request.topic} that the engine cannot serve: {err}")
            return self._resync(number, messages.RESYNC_BAD_REQUEST)
        try:
            stream.begin(topic(stream.role, stream.params))
        except PermissionError:
            self.counts["bad_payloads"] += 1
            log(f"a SUBSCRIBE frame for the topic {request.topic} with the role {request.role}, which may not read it")
            return self._resync(number, messages.RESYNC_NOT_ALLOWED)
        except Exception as err:  # noqa: BLE001 - one topic that fails costs the engine nothing
            self._stream_fault(f"the engine could not make the state of the topic {request.topic}", err)
            return self._resync(number, messages.RESYNC_NOT_READY)
        self.streams[number] = stream
        self._run_window(stream.client_class)
        return self._send_event(number, stream.snapshot())

    def _stream_fault(self, what: str, err: Exception) -> None:
        self.counts["stream_faults"] += 1
        if self.counts["stream_faults"] <= STREAM_FAULT_LOG_LINES:
            log(f"{what}: {type(err).__name__}: {err}")

    def _run_window(self, client_class: str) -> None:
        """Starts the task that ends each window of one client class, when none runs."""
        task = self._window_tasks.get(client_class)
        if task is None or task.done():
            self._window_tasks[client_class] = asyncio.get_running_loop().create_task(
                self._window_loop(client_class), name=f"padspan-engine-window-{client_class}"
            )

    async def _window_loop(self, client_class: str) -> None:
        """At the end of each window of one client class, each stream of that class takes its topic's state and
        sends one delta when the state changed. The task ends when the parent no longer reads."""
        while True:
            await asyncio.sleep(streams.WINDOW_S[client_class] * self._window_scale)
            for number, stream in list(self.streams.items()):
                if stream.client_class != client_class:
                    continue
                try:
                    stream.offer(self.topics[stream.topic](stream.role, stream.params))
                    event = stream.flush(time.monotonic())
                except Exception as err:  # noqa: BLE001 - one topic that fails costs no other stream its delta
                    self._stream_fault(f"the stream {number} of the topic {stream.topic} gave no delta", err)
                    continue
                if event is not None and not self._send_event(number, event):
                    return

    # -- the database -------------------------------------------------------------------------------------------------

    async def _wait_for_init(self) -> messages.Init:
        while self.init is None:
            await self._init_arrived.wait()
        return self.init

    async def _run_database(self, database: Database, wake: Callable[[], None]) -> None:
        """Opens the database and then cares for it. When it does not open, the frame loop stops with its exit code. In a
        home with store files from the pre-engine version, the upgrade creates the database first."""
        try:
            await first_start.upgrade_when_needed(database, self.bridge, self._wait_for_init, wall_clock_ms)
            await database.open()
        except first_start.UpgradeFailed as err:
            log(f"the upgrade from the pre-engine version created no database, so the engine stops: {err}")
            self._exit_code = EXIT_UPGRADE
            wake()
            return
        except Exception as err:  # noqa: BLE001 - an engine with no database can serve nothing, whatever the reason is
            reason = str(err) if isinstance(err, DatabaseRefused) else f"{type(err).__name__}: {err}"
            log(f"the engine cannot use its database, so it stops: {reason}")
            self._exit_code = EXIT_DATABASE
            wake()
            return
        await database.run_care()

    # -- the run ----------------------------------------------------------------------------------------------------

    async def run(self) -> int:
        """Runs until SHUTDOWN, the end of stdin or a frame that breaks the wire format. Each task ends with it."""
        try:
            return await self._run_frames()
        finally:
            tasks = [
                *self._window_tasks.values(),
                *self._command_tasks,
                *([self._database_task] if self._database_task else []),
            ]
            self._window_tasks = {}
            for task in tasks:
                task.cancel()
            for ended in await asyncio.gather(*tasks, return_exceptions=True):
                if isinstance(ended, Exception):  # a canceled task gives a CancelledError, which is not an Exception
                    log(f"a task ended with a fault at the stop: {type(ended).__name__}: {ended}")
            if self.database is not None:
                await self.database.close()

    async def _run_frames(self) -> int:
        inbox: asyncio.Queue[bytes | None] = asyncio.Queue()
        threading.Thread(
            target=self._read, args=(asyncio.get_running_loop(), inbox), name="padspan-engine-stdin", daemon=True
        ).start()
        if not self._send(
            Kind.HELLO, messages.Hello(contract_version=CONTRACT_VERSION, epoch=self.epoch, pid=os.getpid())
        ):
            return EXIT_OK
        decoder = frames.Decoder()
        next_beat = time.monotonic() + self._heartbeat_s

        # A task of the engine can ask the bridge between two frames. An empty piece in the inbox wakes this loop,
        # which then sends what waits. The reader's thread never hands over an empty piece: for it, no bytes mean the
        # end of stdin.
        def _wake() -> None:
            inbox.put_nowait(b"")

        self.bridge.on_waiting = _wake
        if self.database is not None:
            self._database_task = asyncio.get_running_loop().create_task(
                self._run_database(self.database, _wake), name="padspan-engine-database"
            )
        while True:
            try:
                data = await asyncio.wait_for(inbox.get(), timeout=max(0.0, next_beat - time.monotonic()))
            except TimeoutError:
                if not self._send(Kind.HEARTBEAT, messages.Heartbeat(uptime_s=time.monotonic() - self._started)):
                    return EXIT_OK
                next_beat += self._heartbeat_s
                continue
            if data is None:
                return EXIT_OK
            if self._exit_code is not None:
                return self._exit_code
            try:
                arrived = decoder.feed(data)
            except frames.FrameError as err:
                log(f"a frame that breaks the wire format: {err}")
                return EXIT_PROTOCOL
            for frame in arrived:
                if not self._handle(frame):  # None on SHUTDOWN, False when the parent is gone
                    return EXIT_OK
            if not self._send_requests():
                return EXIT_OK


async def _run(sink: BinaryIO, data_dir: Path, heartbeat_s: float) -> int:
    return await EngineProcess(stdin_reader(), sink, heartbeat_s, database=Database(data_dir)).run()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="The PadSpan engine. The bridge starts it, and nobody runs it by hand."
    )
    parser.add_argument(
        "--data-dir", type=Path, required=True, help="the folder that holds the engine's data and its lock"
    )
    parser.add_argument("--heartbeat-s", type=float, default=1.0, help="the time between two heartbeats")
    parser.add_argument("--sys-path", default="[]", help="the bridge's sys.path as a JSON list. The launcher uses it")
    args = parser.parse_args(argv)
    sink = take_stdout()
    lock = EngineLock(args.data_dir / LOCK_NAME)
    if not lock.acquire():
        log(f"another engine holds the lock {lock.path}. One data folder takes one engine, so this one stops")
        return EXIT_LOCKED
    try:
        return asyncio.run(_run(sink, args.data_dir, args.heartbeat_s))
    finally:
        lock.release()
