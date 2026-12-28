# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's process: start, heartbeat and stop (CONVERSION_PLAN.md, section 7).

The bridge writes frames to this process's stdin and reads frames from its
stdout. The process:

- takes the exclusive lock of its data folder, or says that another engine holds it and exits;
- opens its database in that folder, or says that it does not open and exits with code 4;
- takes the legacy stores of Home Assistant's config folder into the database once, when INIT names that folder;
- makes its stores, its Bluetooth feed and its solver after that import (start.py), and hands each BATCH to the
  feed's ingest;
- runs the solver's poll at the solver's interval, as a task of its loop;
- sends POLL after each poll, after each event that the poll fired: the solver's result and the values that the
  bridge's entities and its features at a poll's end read (poll_message.py);
- runs the Forensics sampler at its interval, as a task of its loop (forensics_store.py);
- serves each stream of a topic: a snapshot at a SUBSCRIBE, and one delta for each window with a change. For a
  topic whose state the engine makes, such as `devices`, it makes that state for the topic's first stream and after
  each poll while a stream of the topic is open (topics.py);
- sends HELLO with the contract version and its epoch, a number that changes at each start;
- sends HEARTBEAT at a fixed interval;
- answers each COMMAND with a REPLY on the same request number;
- hands each INPUT to the engine module that holds its fact (inputs.py);
- stops on SHUTDOWN, and when stdin ends, so no engine outlives its parent.

Its stdout carries frames only. `sys.stdout` points at stderr from the start,
so a stray `print` cannot corrupt a frame.

The frame loop runs on an asyncio loop, because the legacy solver and its
stores are coroutines and keep that shape in the engine. A thread reads stdin
and hands each piece to the loop. At its stop, the process writes each delayed
save of a store that still waits.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sqlite3
import sys
import threading
import time
from pathlib import Path
from typing import Any, BinaryIO, Callable

from . import codec, commands, forensics_store, inputs, poll_message, start, streams, topics
from .const import DATA_SETTINGS
from .context import Engine
from .contract import CONTRACT_VERSION, frames, messages
from .contract.frames import Frame, Kind
from .lock import EngineLock
from .quiet_errors import note as _quiet_error
from .storage import snapshots, startup, stored

EXIT_OK = 0
EXIT_PROTOCOL = 2
EXIT_LOCKED = 3
EXIT_DATABASE = 4
LOCK_NAME = "padspan_engine.lock"
INFO_COMMAND = "padspan_engine/info"
READ_SIZE = 65536
# How many POLL frames that did not go get a log line. Each one is counted (quiet_errors.py).
POLL_FAULT_LOG_LINES = 5


def take_stdout() -> BinaryIO:
    """The binary stream for frames. After the call, `sys.stdout` is stderr."""
    out = sys.stdout.buffer
    sys.stdout = sys.stderr
    return out


def stdin_reader() -> Callable[[], bytes]:
    """A function that gives the next piece of stdin, and no bytes at its end.

    It reads the file descriptor and not `sys.stdin.buffer`. With a thread that waited in the buffered reader, the
    process ended with exit code 0xC0000005 on Windows at each stop, measured with Python 3.13. A read of the file
    descriptor takes no lock of a Python object, and the process ends with its own exit code.
    """
    fd = sys.stdin.fileno()
    if os.name == "nt":
        import msvcrt

        msvcrt.setmode(fd, os.O_BINARY)
    return lambda: os.read(fd, READ_SIZE)


def log(text: str) -> None:
    print(f"padspan_engine: {text}", file=sys.stderr, flush=True)


class EngineProcess:
    """The frame loop of one engine process, on an asyncio loop."""

    def __init__(self, read: Callable[[], bytes], sink: BinaryIO, heartbeat_s: float = 1.0,
                 database: sqlite3.Connection | None = None, data_dir: Path | None = None,
                 snapshot_s: float = snapshots.INTERVAL_S, recovery: dict[str, Any] | None = None,
                 window_scale: float = 1.0, forensics_s: float = forensics_store.SAMPLE_INTERVAL.total_seconds()) -> None:
        # Each open stream by its number, and the task that ends each window of a client class (streams.py). A test
        # makes the windows shorter with `window_scale`.
        self.streams: dict[int, streams.Stream] = {}
        self._window_tasks: dict[str, asyncio.Task] = {}
        self._window_scale = window_scale
        # A stream whose topic the engine prepares first (topics.PREPARE): the task that makes the topic's state and
        # then begins the stream, by the stream's number. And the state object that each such stream took last: the
        # same object at the next window means no change, with no comparison.
        self._preparing: dict[int, asyncio.Task] = {}
        self._took: dict[int, Any] = {}
        # The time (time.monotonic) at which the engine last made the state of each topic of topics.PREPARE. A topic of
        # topics.PREPARE_EVERY_S gets a new state after a poll only when its interval passed since that time.
        self._made_at: dict[str, float] = {}
        # The pass after a poll and the pass after a command take turns, so one prepare of a topic ends before the
        # next one starts. `_command_ran` says that a command ended since the last pass after a command began, and
        # `_after_a_command` says that such a pass runs.
        self._prepare_turn = asyncio.Lock()
        self._command_ran = False
        self._after_a_command = False
        # What the check of the database did at this start, when the database came back from a snapshot
        # (storage/startup.py). The bridge reads it from the info command, for its repair issue.
        self.recovery = recovery
        self._read_piece = read
        self._sink = sink
        self._heartbeat_s = heartbeat_s
        # The database's snapshots: the time between two looks of the timer, and its task (storage/snapshots.py).
        self._snapshot_s = snapshot_s
        self._snapshot_task: asyncio.Task | None = None
        # The Forensics sampler: the time between two samples, and its task (forensics_store.py).
        self._forensics_s = forensics_s
        self._forensics_task: asyncio.Task | None = None
        # The steps that ask the bridge for a backup, once after the engine's start (start.after_start).
        self._after_start_task: asyncio.Task | None = None
        self._database = database
        self._data_dir = data_dir
        self.storage: dict[str, Any] | None = None
        # What each module of the engine takes in place of Home Assistant's object (context.py).
        self.engine = Engine(database=database, data_dir=data_dir) if database is not None and data_dir is not None else None
        self._started = time.monotonic()
        self.epoch = time.time_ns() // 1_000_000
        self.init: messages.Init | None = None
        # The engine's stores and its feed, made once after INIT (start.py).
        self.started: start.Started | None = None
        self.counts = {"unknown_kinds": 0, "not_handled_yet": 0, "bad_payloads": 0, "inputs": 0, "events": 0, "requests": 0,
                       "batches": 0, "stream_faults": 0, "commands": 0}
        # The solver's tick: how many polls ran, how many failed, how long the last one took, and how many POLL frames
        # went to the bridge.
        self.polls: dict[str, Any] = {"done": 0, "failed": 0, "last_s": None, "told": 0}
        self._poll_task: asyncio.Task | None = None
        # Set by the first batch with content that reaches the feed. The solver's first poll waits for it.
        self._first_batch = asyncio.Event()

    def _read(self, loop: asyncio.AbstractEventLoop, inbox: asyncio.Queue) -> None:
        """Runs in its own thread: each piece of stdin goes to the loop's inbox, and None marks its end."""
        def _hand_over(item: bytes | None) -> bool:
            try:
                loop.call_soon_threadsafe(inbox.put_nowait, item)
            except RuntimeError:        # the loop closed: the engine stops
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

    def _send(self, kind: int, message: Any = None, stream: int = 0, seq: int = 0) -> bool:
        """Writes one frame. False when the parent no longer reads."""
        payload = codec.dumps(messages.to_dict(message)) if message is not None else b""
        try:
            self._sink.write(frames.encode(Frame(kind, stream, seq, payload)))
            self._sink.flush()
        except (OSError, ValueError):
            return False
        return True

    def info(self) -> dict[str, Any]:
        """What the engine says of itself, for the diagnostics and for the import-boundary test."""
        return {"contract_version": CONTRACT_VERSION, "epoch": self.epoch, "pid": os.getpid(),
                "uptime_s": round(time.monotonic() - self._started, 3), "init": self.init is not None,
                "counts": dict(self.counts), "storage": self.storage, "views": self._views(),
                "started": self.started.as_dict() if self.started is not None else None,
                "polls": self._polls_told(),
                "snapshots": self._snapshots().told() if self._snapshots() is not None else None,
                "recovery": self.recovery,
                "streams": self._streams_told(),
                "model_synced": start.model_synced(self.engine) if self.engine is not None else None,
                "home": dict(self.engine.home) if self.engine is not None else None,
                "modules": sorted({name.split(".")[0] for name in sys.modules})}

    def _take_legacy_data(self) -> None:
        """After INIT: the legacy stores of Home Assistant's config folder go into the database, once."""
        if self._database is None or self._data_dir is None or self.init is None:
            return
        try:
            report = startup.take_legacy_data(self._database, Path(self.init.config_dir), self._data_dir)
        except (OSError, sqlite3.Error) as err:
            log(f"the import of the legacy data stopped: {type(err).__name__}: {err}")
            self.storage = {"error": f"{type(err).__name__}: {err}"}
            return
        self.storage = report.as_dict()
        for name in report.names(startup.CHANGED):
            log(f"{name} changed after its import. The engine ignores the file")
        for failed in self.storage["failed"]:
            log(f"{failed['name']} was not imported: {failed['reason']}")

    def _command(self, frame: Frame) -> bool:
        try:
            command = messages.from_dict(messages.Command, codec.loads(frame.payload))
        except (codec.CodecError, messages.ContractError) as err:
            self.counts["bad_payloads"] += 1
            return self._send(Kind.REPLY, messages.Reply(ok=False, error=str(err), code="bad_payload"), stream=frame.stream)
        if command.type == INFO_COMMAND:
            return self._send(Kind.REPLY, messages.Reply(ok=True, result=self.info()), stream=frame.stream)
        if command.type not in commands.COMMANDS:
            reply = messages.Reply(ok=False, error=f"the engine has no command {command.type}", code=commands.UNKNOWN)
            return self._send(Kind.REPLY, reply, stream=frame.stream)
        if self.engine is None or self.started is None:
            reply = messages.Reply(ok=False, error="the engine has not made its stores yet", code=commands.NOT_READY)
            return self._send(Kind.REPLY, reply, stream=frame.stream)
        # A command runs as a task, so a command that takes time holds no other frame. Its reply carries the
        # command frame's stream number, which is the bridge's number for the request.
        self.counts["commands"] += 1
        self.engine.async_create_background_task(self._run_command(frame.stream, command), f"padspan-engine-command-{frame.stream}")
        return True

    async def _run_command(self, number: int, command: messages.Command) -> None:
        reply = await commands.run(self.engine, command.type, command.data)
        self._send(Kind.REPLY, reply, stream=number)
        self._send_events()                     # an event that the command fired goes out with its reply
        if reply.ok and command.type not in commands.READS:
            await self._prepare_after_a_command()

    async def _prepare_after_a_command(self) -> None:
        """After a command that changed something: each open topic whose state the engine makes gets its new state
        at once, as the legacy panel read again at once after a command of its own. One pass runs at a time. A
        command that ends while a pass runs gets one more pass, which it shares with each other such command."""
        self._command_ran = True
        if self._after_a_command:
            return
        self._after_a_command = True
        try:
            while self._command_ran:
                self._command_ran = False
                await self._prepare_open_topics(after_a_command=True)
        finally:
            self._after_a_command = False

    def _input(self, frame: Frame) -> None:
        """One fact of Home Assistant from the bridge, for the engine module that holds it (inputs.py). A kind that
        no module takes yet is counted, and it breaks nothing."""
        try:
            message = messages.from_dict(messages.Input, codec.loads(frame.payload))
        except (codec.CodecError, messages.ContractError) as err:
            self.counts["bad_payloads"] += 1
            log(f"an INPUT frame that is no Input message: {err}")
            return
        ingest = self.started.ingest if self.started is not None else None
        if self.engine is not None and inputs.apply(self.engine, message.kind, message.data, ingest):
            self.counts["inputs"] += 1
            if message.kind in ("devices", "areas") and self.started is not None:
                self._sync_model()
        else:
            self.counts["not_handled_yet"] += 1

    def _sync_model(self) -> None:
        """The model store's sync from Home Assistant's devices and areas, once after a start (start.py). It runs as a
        task, because it saves the model."""
        self.engine.async_create_background_task(start.sync_model_from_views(self.engine), "padspan-engine-model-sync")

    def _batch(self, frame: Frame) -> None:
        """The advertisements of one ingest window, for the Bluetooth feed (ingest.py). Before the engine's start
        there is no feed, and the batch is counted as not handled yet."""
        ingest = self.started.ingest if self.started is not None else None
        if ingest is None:
            self.counts["not_handled_yet"] += 1
            return
        try:
            batch = messages.from_dict(messages.Batch, codec.loads(frame.payload))
        except (codec.CodecError, messages.ContractError) as err:
            self.counts["bad_payloads"] += 1
            log(f"a BATCH frame that is no Batch message: {err}")
            return
        ingest.apply(batch)
        self.counts["batches"] += 1
        # A batch of a quiet window holds nothing and only moves the feed's clocks. The first poll waits for the
        # feed's first content: a record, an MQTT message, or the mark of a whole read of the receivers' lists.
        if batch.records or batch.mqtt or batch.lists_read is not None:
            self._first_batch.set()

    async def _start_engine(self) -> None:
        """After the first INIT: the engine's stores and its feed. The frames that arrive meanwhile wait in the inbox,
        so no batch reaches a feed that is not there yet."""
        if self.engine is None or self.init is None or self.started is not None:
            return
        try:
            self.started = await start.start(self.engine)
        except Exception as err:  # noqa: BLE001 - the engine goes on, and its info says what failed
            log(f"the engine's start stopped: {type(err).__name__}: {err}")
            self.started = start.Started(failed={"start": f"{type(err).__name__}: {err}"})
        for name, reason in self.started.failed.items():
            log(f"{name} did not start: {reason}")
        # The views can hold the bridge's inputs already, when they came before INIT.
        self._sync_model()
        if self.started.solver is not None and self._poll_task is None:
            self._poll_task = asyncio.get_running_loop().create_task(self._poll_loop(), name="padspan-engine-polls")
        held = self._snapshots()
        if held is not None and self._snapshot_task is None:
            imported = bool((self.storage or {}).get("imported"))
            self._snapshot_task = asyncio.get_running_loop().create_task(self._snapshot_loop(held, imported),
                                                                         name="padspan-engine-snapshots")
        if self.engine.data.get(start.DOMAIN, {}).get(start.DATA_FORENSICS) is not None and self._forensics_task is None:
            self._forensics_task = asyncio.get_running_loop().create_task(self._forensics_loop(), name="padspan-engine-forensics")
        # The steps of the legacy setup that ask the bridge for a backup run once after the start (start.after_start):
        # each ignored device loses its places, and Live Aboard's heights join the placement records. They are a
        # task, because a step waits for the bridge's backup, and that answer comes through the frame loop.
        if self._after_start_task is None:
            self._after_start_task = asyncio.get_running_loop().create_task(start.after_start(self.engine), name="padspan-engine-after-start")

    async def _stop_after_start(self) -> None:
        """At the engine's stop: a step after the start that still waits for the bridge's backup ends. What it would
        remove or copy then stays, and the next start runs the step again."""
        task, self._after_start_task = self._after_start_task, None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception:  # noqa: BLE001 - the engine stops, and the count says that a step ended with a fault
                _quiet_error("process:stop_after_start")

    async def _forensics_loop(self) -> None:
        """The Forensics sampler: one sample at each interval. The timer always runs, and the gate of each sample
        (forensics_store._tick) makes a sample a no-op while Forensics is off, so a change of the setting
        `forensics_enabled` needs no restart. A sample catches its own errors."""
        while True:
            await asyncio.sleep(self._forensics_s)
            await forensics_store._tick(self.engine)

    async def _stop_forensics(self) -> None:
        """At the engine's stop: the sampler ends. The engine's stop then saves the sessions that are not saved yet
        (start.stop)."""
        task, self._forensics_task = self._forensics_task, None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception:  # noqa: BLE001 - the engine stops, and the count says that the sampler ended with a fault
                _quiet_error("process:stop_forensics")

    def _snapshots(self) -> snapshots.Snapshots | None:
        """The engine's snapshots, which its start made, or None for an engine with no database file."""
        if self.engine is None:
            return None
        return self.engine.data.get(start.DOMAIN, {}).get(start.DATA_SNAPSHOTS)

    async def _snapshot_loop(self, held: snapshots.Snapshots, imported: bool) -> None:
        """The database's snapshots: one after an import of legacy data, and one at each look of the timer when the
        engine wrote to the database since the last one. The copy runs on the worker thread."""
        if imported:
            await self._snapshot(held, "import")
        while True:
            await asyncio.sleep(self._snapshot_s)
            if held.changed():
                await self._snapshot(held, "auto")

    async def _snapshot(self, held: snapshots.Snapshots, reason: str) -> None:
        try:
            snapshot = await held.take(self.engine, reason)
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001 - the timer goes on, and the next look tries again
            log(f"a snapshot of the database stopped: {type(err).__name__}: {err}")
            return
        if snapshot is None:
            log(f"a snapshot of the database failed: {held.failed}")

    async def _stop_snapshots(self) -> None:
        """At the engine's stop: the timer ends. A copy that runs on the worker thread ends by itself, and its half
        file goes at the next snapshot."""
        task, self._snapshot_task = self._snapshot_task, None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception:  # noqa: BLE001 - the engine stops, and the count says that the timer ended with a fault
                _quiet_error("process:stop_snapshots")

    async def _poll_loop(self) -> None:
        """The solver's tick. A poll starts one interval after the poll before it ended, as Home Assistant's base
        class started the legacy poll. The interval is the solver's own: it takes the setting
        `presence_poll_interval_s` at each poll. An event that a poll fires wakes the frame loop, which sends it.

        The first poll waits for the bridge's first batch with content: a record, an MQTT message, or the mark of
        a whole read of the receivers' lists. The legacy poll's first run read what Home Assistant's Bluetooth held
        at that moment. The engine's feed holds nothing until the bridge sends it, and a poll of an empty house
        takes each device as gone: a guest's stay then records that the guest left, at each start. A batch of a
        quiet window holds nothing, so it starts no poll.
        """
        solver = self.started.solver
        await self._first_batch.wait()
        while True:
            began = time.monotonic()
            try:
                await solver.async_refresh()
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001 - the base class logs each other error itself. The tick goes on
                log(f"a poll of the solver stopped: {type(err).__name__}: {err}")
            ended = time.monotonic()
            self.polls["done"] += 1
            self.polls["failed"] += 0 if solver.last_update_success else 1
            self.polls["last_s"] = round(ended - began, 3)
            # The events that the poll fired go first, as a legacy bus event of a poll fired before the solver's
            # listeners ran. The wake that each event put in the inbox then finds an empty outbox, so no event goes
            # twice. The POLL frame follows.
            self._send_events()
            self._send_poll(solver)
            # The screens' state follows the poll. Its time is no part of the wait: the next poll still starts one
            # interval after this poll ended.
            await self._prepare_open_topics()
            interval = solver.update_interval.total_seconds() if solver.update_interval else 5.0
            await asyncio.sleep(max(0.0, max(1.0, interval) - (time.monotonic() - ended)))

    def _send_poll(self, solver: Any) -> None:
        """The POLL frame of the poll that just ended (poll_message.py). A fault in its build or its send costs the
        tick nothing: it is counted, and the first POLL_FAULT_LOG_LINES faults are logged. When the frame did not go,
        the feed's list `unfollowed` gets its addresses back, so the next message carries them."""
        ingest = self.started.ingest if self.started is not None else None
        feed = ingest.live if ingest is not None else None
        held = self.engine.data.get(start.DOMAIN, {}).get(DATA_SETTINGS) if self.engine is not None else None
        message: messages.Poll | None = None
        sent = False
        fault = ""
        try:
            message = poll_message.build(solver, feed, getattr(held, "data", None), self.polls["done"])
            sent = self._send(Kind.POLL, message)
        # The tick goes on after any fault here, and the next poll sends its own message.
        except Exception as err:  # noqa: BLE001
            _quiet_error("process:poll_message")
            fault = f"{type(err).__name__}: {err}"
        if sent:
            self.polls["told"] += 1
            return
        if not fault:
            # `_send` gives False with no error for a pipe that takes no frame and for a frame over the bound of one
            # frame (contract/frames.py).
            _quiet_error("process:poll_frame")
            fault = "the pipe took no frame, or the frame is longer than the bound of one frame"
        if self.polls["done"] - self.polls["told"] <= POLL_FAULT_LOG_LINES:
            log(f"the POLL frame of poll {self.polls['done']} did not go: {fault}")
        if message is not None and message.unfollowed and feed is not None:
            feed.unfollowed[:0] = message.unfollowed

    def _polls_told(self) -> dict[str, Any]:
        """The tick's counts for the info command, with how many devices the last result holds and how many POLL
        frames went."""
        solver = self.started.solver if self.started is not None else None
        data = getattr(solver, "data", None)
        devices = len([key for key in data if not str(key).startswith("__")]) if isinstance(data, dict) else None
        return {**self.polls, "devices": devices, "waits_for_batch": not self._first_batch.is_set()}

    async def _stop_polls(self) -> None:
        """At the engine's stop: the tick ends, and the solver gives its worker thread back."""
        task, self._poll_task = self._poll_task, None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception:  # noqa: BLE001 - the engine stops, and the count says that the tick ended with a fault
                _quiet_error("process:stop_polls")
        solver = self.started.solver if self.started is not None else None
        if solver is not None:
            try:
                solver.shutdown_compute_executor()
            except Exception as err:  # noqa: BLE001
                log(f"the solver's worker did not stop: {type(err).__name__}: {err}")

    def _send_events(self) -> bool:
        """Each event that an engine rule fired since the last call goes to the bridge, in its order. False when the
        parent no longer reads."""
        if self.engine is None:
            return True
        for event in self.engine.bus.take():
            if not self._send(Kind.EVENT, event):
                return False
            self.counts["events"] += 1
        # Each request of an engine rule to the bridge goes the same way, with its number in the stream field.
        for number, request in self.engine.bridge.take():
            if not self._send(Kind.REQUEST, request, stream=number):
                return False
            self.counts["requests"] += 1
        return True

    def _result(self, frame: Frame) -> None:
        """The bridge's answer to one request of an engine rule. It ends that rule's wait."""
        try:
            result = messages.from_dict(messages.Result, codec.loads(frame.payload))
        except (codec.CodecError, messages.ContractError) as err:
            self.counts["bad_payloads"] += 1
            result = messages.Result(ok=False, error=f"a RESULT frame that is no Result message: {err}")
        if self.engine is not None:
            self.engine.bridge.answer(frame.stream, result)

    def _views(self) -> dict[str, int] | None:
        """How many entries each view of Home Assistant holds, for the diagnostics."""
        engine = self.engine
        if engine is None:
            return None
        return {"areas": len(engine.areas.async_list_areas()), "floors": len(engine.floors.async_list_floors()),
                "states": len(engine.states.async_all()), "devices": len(engine.devices.devices),
                "entities": len(engine.entities.entities), "config_entries": len(engine.config_entries.async_entries())}

    def _handle(self, frame: Frame) -> bool | None:
        """True to go on, False when the parent is gone, None on SHUTDOWN."""
        if frame.kind == Kind.SHUTDOWN:
            return None
        if frame.kind == Kind.COMMAND:
            return self._command(frame)
        if frame.kind == Kind.INIT:
            try:
                self.init = messages.from_dict(messages.Init, codec.loads(frame.payload))
            except (codec.CodecError, messages.ContractError) as err:
                self.counts["bad_payloads"] += 1
                log(f"an INIT frame that is no Init message: {err}")
                return True
            if self.init.contract_version != CONTRACT_VERSION:
                log(f"the bridge speaks contract version {self.init.contract_version}, and the engine speaks {CONTRACT_VERSION}")
            if self.engine is not None:
                # Home Assistant's config folder, for a rule that looks at a legacy file there and never changes it.
                self.engine.config_dir = Path(self.init.config_dir)
                # Home Assistant's own settings at the start. A later change comes as an input of the kind `home`.
                inputs.take_home(self.engine, {key: getattr(self.init, key) for key in messages.HOME_KEYS})
            self._take_legacy_data()
            return True
        if frame.kind == Kind.INPUT:
            self._input(frame)
            return True
        if frame.kind == Kind.RESULT:
            self._result(frame)
            return True
        if frame.kind == Kind.BATCH:
            self._batch(frame)
            return True
        if frame.kind == Kind.SUBSCRIBE:
            return self._subscribe(frame)
        if frame.kind == Kind.UNSUBSCRIBE:
            self._unsubscribe(frame.stream)
            return True
        self.counts["unknown_kinds"] += 1
        return True

    def _send_event(self, number: int, event: streams.Event) -> bool:
        """One event of a stream as a frame, with the payload's bytes as the stream made them."""
        kind = {"snapshot": Kind.SNAPSHOT, "delta": Kind.DELTA, "resync": Kind.RESYNC}[event.kind]
        try:
            self._sink.write(frames.encode(Frame(kind, number, event.seq, event.payload)))
            self._sink.flush()
        except (OSError, ValueError):
            return False
        return True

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
            log(f"a SUBSCRIBE frame that is no Subscribe message: {err}")
            return self._resync(frame.stream, messages.RESYNC_BAD_REQUEST)
        number = frame.stream
        if number == 0:                         # the number 0 is the frames with no stream
            self.counts["bad_payloads"] += 1
            return self._resync(number, messages.RESYNC_BAD_REQUEST)
        if self.engine is None or self.started is None:
            return self._resync(number, messages.RESYNC_NOT_READY)
        stream = self.streams.get(number)
        if stream is None:
            if request.topic not in topics.TOPICS:
                return self._resync(number, messages.RESYNC_UNKNOWN_TOPIC)
            if self._prepared(request.topic) in topics.PREPARE and not self._topic_open(request.topic):
                # The topic's first stream: the engine makes the topic's state, and the snapshot follows it. A
                # second SUBSCRIBE frame for the number in that time gets the same snapshot, once.
                if number not in self._preparing:
                    self._preparing[number] = asyncio.get_running_loop().create_task(
                        self._begin_prepared(number, request), name=f"padspan-engine-prepare-{number}")
                return True
            return self._begin(number, request)
        if (request.topic, request.client_class, request.role, dict(request.params)) != (stream.topic, stream.client_class,
                                                                                         stream.role, stream.params):
            self.counts["bad_payloads"] += 1
            return self._resync(number, messages.RESYNC_BAD_REQUEST)
        if not request.epoch and not request.since_seq:
            return self._send_event(number, stream.snapshot())
        missed = stream.since(request.since_seq, request.epoch, time.monotonic())
        if missed is None:
            return self._resync(number, messages.RESYNC_EPOCH if request.epoch != self.epoch else messages.RESYNC_BEHIND)
        return all(self._send_event(number, event) for event in missed)

    def _begin(self, number: int, request: messages.Subscribe) -> bool:
        """Makes the stream of a number that holds none, from the topic's state, and sends its snapshot."""
        try:
            stream = streams.Stream(request.topic, request.client_class, request.role, self.epoch, request.params)
            state = topics.state(self.engine, stream.topic, stream.role, stream.params)
            stream.begin(state)
        except PermissionError:
            self.counts["bad_payloads"] += 1
            log(f"a SUBSCRIBE frame for the topic {request.topic} with the role {request.role}, which may not read it")
            return self._resync(number, messages.RESYNC_NOT_ALLOWED)
        except (ValueError, codec.CodecError) as err:
            log(f"a SUBSCRIBE frame for the topic {request.topic} that the engine cannot serve: {err}")
            return self._resync(number, messages.RESYNC_BAD_REQUEST)
        self.streams[number] = stream
        if self._prepared(stream.topic) in topics.PREPARE:
            self._took[number] = state
        self._run_window(stream.client_class)
        return self._send_event(number, stream.snapshot())

    @staticmethod
    def _prepared(topic: str) -> str:
        """The topic whose made state a topic reads (topics.SHARED_STATE): the topic itself, or the one that it
        shares its state with."""
        return topics.SHARED_STATE.get(topic, topic)

    def _topic_open(self, topic: str) -> bool:
        """Whether a stream of the topic, or of a topic that shares its made state, is open."""
        prepared = self._prepared(topic)
        return any(self._prepared(stream.topic) == prepared for stream in self.streams.values())

    async def _begin_prepared(self, number: int, request: messages.Subscribe) -> None:
        """The first stream of a topic whose state the engine makes: the state first, then the stream and its
        snapshot. A topic whose state the engine cannot make now gets a resync with the reason `not_ready`."""
        try:
            await topics.PREPARE[self._prepared(request.topic)](self.engine)
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001 - one topic that fails costs the engine nothing
            self.counts["stream_faults"] += 1
            log(f"the engine could not make the state of the topic {request.topic}: {type(err).__name__}: {err}")
            self._preparing.pop(number, None)
            self._resync(number, messages.RESYNC_NOT_READY)
            return
        self._made_at[self._prepared(request.topic)] = time.monotonic()
        self._preparing.pop(number, None)
        self._begin(number, request)

    def _unsubscribe(self, number: int) -> None:
        """An UNSUBSCRIBE frame ends the stream of its number. When it was the last stream of a topic whose state
        the engine makes, the engine drops that state and makes it no more."""
        preparing = self._preparing.pop(number, None)
        if preparing is not None:
            preparing.cancel()
        stream = self.streams.pop(number, None)
        self._took.pop(number, None)
        prepared = self._prepared(stream.topic) if stream is not None else ""
        if stream is not None and prepared in topics.RELEASE and not self._topic_open(stream.topic) and self.engine is not None:
            topics.RELEASE[prepared](self.engine)
            self._made_at.pop(prepared, None)

    async def _prepare_open_topics(self, after_a_command: bool = False) -> None:
        """After a poll of the solver, or after a command that changed something: each topic whose state the engine
        makes, and that has an open stream, gets its new state. A topic with no stream gets none, as the legacy read
        ran only for a screen that asked. After a poll, a topic of topics.PREPARE_EVERY_S gets none until its interval
        passed since the engine last made its state. After a command, such a topic gets a new state only when
        topics.PREPARE_AFTER_A_COMMAND names it, and its interval then starts again."""
        async with self._prepare_turn:
            # A topic that shares the made state of another topic counts as that topic, so the state is made once.
            for topic in sorted({self._prepared(stream.topic) for stream in self.streams.values()} & set(topics.PREPARE)):
                every = topics.PREPARE_EVERY_S.get(topic)
                if every is not None and after_a_command and topic not in topics.PREPARE_AFTER_A_COMMAND:
                    continue
                if (every is not None and not after_a_command and topic in self._made_at
                        and time.monotonic() - self._made_at[topic] < every):
                    continue
                try:
                    await topics.PREPARE[topic](self.engine)
                    self._made_at[topic] = time.monotonic()
                except asyncio.CancelledError:
                    raise
                except Exception as err:  # noqa: BLE001 - the tick goes on, and the streams keep the last state
                    self.counts["stream_faults"] += 1
                    if self.counts["stream_faults"] <= 5:
                        log(f"the engine could not make the state of the topic {topic}: {type(err).__name__}: {err}")

    def _run_window(self, client_class: str) -> None:
        """Starts the task that ends each window of one client class, when none runs."""
        task = self._window_tasks.get(client_class)
        if task is None or task.done():
            self._window_tasks[client_class] = asyncio.get_running_loop().create_task(
                self._window_loop(client_class), name=f"padspan-engine-window-{client_class}")

    async def _window_loop(self, client_class: str) -> None:
        """At the end of each window of one client class, each stream of that class takes its topic's state and
        sends one delta when the state changed. The task ends when the parent no longer reads."""
        while True:
            await asyncio.sleep(streams.WINDOW_S[client_class] * self._window_scale)
            for number, stream in list(self.streams.items()):
                if stream.client_class != client_class:
                    continue
                try:
                    state = topics.state(self.engine, stream.topic, stream.role, stream.params)
                    if self._prepared(stream.topic) in topics.PREPARE:
                        # Such a topic gives the same object until the engine makes its state again.
                        if state is self._took.get(number):
                            continue
                        self._took[number] = state
                    stream.offer(state)
                    event = stream.flush(time.monotonic())
                except Exception as err:  # noqa: BLE001 - one topic that fails costs no other stream its delta
                    self.counts["stream_faults"] += 1
                    if self.counts["stream_faults"] <= 5:
                        log(f"the stream {number} of the topic {stream.topic} gave no delta: {type(err).__name__}: {err}")
                    continue
                if event is not None and not self._send_event(number, event):
                    return

    async def _stop_windows(self) -> None:
        tasks, self._window_tasks = [*self._window_tasks.values(), *self._preparing.values()], {}
        self._preparing = {}
        for task in tasks:
            task.cancel()
        for task in tasks:
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception:  # noqa: BLE001 - the engine stops, and the count says that a window ended with a fault
                _quiet_error("process:stop_windows")

    def _streams_told(self) -> dict[str, Any]:
        return {str(number): {"topic": stream.topic, "client_class": stream.client_class, "role": stream.role, "seq": stream.seq}
                for number, stream in sorted(self.streams.items())}

    async def run(self) -> int:
        """Runs until SHUTDOWN, the end of stdin or a frame that breaks the wire format. The solver's tick stops with
        it, and then each part that the start made gets its stop (start.stop)."""
        try:
            return await self._run_frames()
        finally:
            await self._stop_polls()
            await self._stop_snapshots()
            await self._stop_forensics()
            await self._stop_after_start()
            await self._stop_windows()
            if self.engine is not None and self.started is not None:
                await start.stop(self.engine)

    async def _run_frames(self) -> int:
        inbox: asyncio.Queue[bytes | None] = asyncio.Queue()
        threading.Thread(target=self._read, args=(asyncio.get_running_loop(), inbox), name="padspan-engine-stdin", daemon=True).start()
        if not self._send(Kind.HELLO, messages.Hello(contract_version=CONTRACT_VERSION, epoch=self.epoch, pid=os.getpid())):
            return EXIT_OK
        decoder = frames.Decoder()
        next_beat = time.monotonic() + self._heartbeat_s
        if self.engine is not None:
            self.engine.bind_loop()
            # A task of the engine's own can fire an event or ask the bridge between two frames. An empty piece in
            # the inbox wakes this loop, which then sends what waits. The reader's thread never hands over an empty
            # piece: for it, no bytes mean the end of stdin.
            self.engine.bus.on_waiting = self.engine.bridge.on_waiting = lambda: inbox.put_nowait(b"")
        while True:
            try:
                data = await asyncio.wait_for(inbox.get(), timeout=max(0.0, next_beat - time.monotonic()))
            except asyncio.TimeoutError:
                if not self._send_events():
                    return EXIT_OK
                if not self._send(Kind.HEARTBEAT, messages.Heartbeat(uptime_s=round(time.monotonic() - self._started, 3))):
                    return EXIT_OK
                next_beat += self._heartbeat_s
                continue
            if data is None:
                return EXIT_OK
            try:
                arrived = decoder.feed(data)
            except frames.FrameError as err:
                log(f"a frame that breaks the wire format: {err}")
                return EXIT_PROTOCOL
            for frame in arrived:
                result = self._handle(frame)
                if result is None or result is False:
                    return EXIT_OK
                if frame.kind == Kind.INIT:
                    await self._start_engine()
                if not self._send_events():
                    return EXIT_OK
            if not arrived and not self._send_events():      # a wake of the engine's own, or a piece with no whole frame
                return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The PadSpan engine. The bridge starts it, and no person runs it by hand.")
    parser.add_argument("--data-dir", type=Path, required=True, help="the folder that holds the engine's database and its lock")
    parser.add_argument("--heartbeat-s", type=float, default=1.0, help="the time between two heartbeats")
    parser.add_argument("--sys-path", default="[]", help="the bridge's sys.path as a JSON list. The launcher uses it")
    args = parser.parse_args(argv)
    sink = take_stdout()
    lock = EngineLock(args.data_dir / LOCK_NAME)
    if not lock.acquire():
        log(f"another engine holds the lock {lock.path}. One database takes one engine, so this one stops")
        return EXIT_LOCKED
    database = None
    try:
        database, recovery = startup.open_checked(args.data_dir)
        if recovery is not None:
            log(f"the database failed the check at the start ({recovery.fault}). It came back from the snapshot "
                f"{recovery.restored_from}, and the bad file is kept as {recovery.bad_file}")
        code = asyncio.run(EngineProcess(stdin_reader(), sink, args.heartbeat_s, database, args.data_dir,
                                         recovery=recovery.as_dict() if recovery is not None else None).run())
        stored.flush_all()
        return code
    except sqlite3.Error as err:
        log(f"the database in {args.data_dir} does not open: {type(err).__name__}: {err}")
        return EXIT_DATABASE
    finally:
        if database is not None:
            database.close()
        lock.release()
