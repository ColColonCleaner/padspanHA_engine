# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's process under a fake parent: start, heartbeat, commands, the lock and each way to stop.

Each test starts the real launcher as a child process and talks to it in
frames over pipes, as the bridge does. A test waits for a frame or for the
child's exit, and never for a fixed time.
"""

from __future__ import annotations

import itertools
import json
import queue
import shutil
import subprocess
import sys
import threading
import time
from contextlib import suppress
from pathlib import Path

import pytest

from padspan_engine import codec, process
from padspan_engine.contract import CONTRACT_VERSION, frames, messages
from padspan_engine.contract.frames import Frame, Kind

LAUNCHER = Path(__file__).resolve().parents[2] / "custom_components" / "padspan_ha" / "engine" / "run_padspan_engine.py"
WAIT_S = 20


class Child:
    """A running engine, with its frames in a queue."""

    def __init__(self, data_dir: Path, *extra: str, launcher: Path = LAUNCHER) -> None:
        self.proc = subprocess.Popen(
            [sys.executable, "-E", str(launcher), "--data-dir", str(data_dir), "--heartbeat-s", "0.05", *extra],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.frames: queue.Queue[Frame | None] = queue.Queue()
        self.errors: list[str] = []
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        decoder = frames.Decoder()
        try:
            while True:
                data = self.proc.stdout.read1(65536)
                if not data:
                    break
                for frame in decoder.feed(data):
                    self.frames.put(frame)
        except frames.FrameError as err:
            self.errors.append(str(err))
        self.frames.put(None)

    def send(self, kind: int, payload: bytes = b"", stream: int = 0) -> None:
        self.proc.stdin.write(frames.encode(Frame(kind, stream, 0, payload)))
        self.proc.stdin.flush()

    def command(self, name: str, request: int, **data) -> None:
        self.send(Kind.COMMAND, codec.dumps({"type": name, "data": data}), stream=request)

    def next(self, kind: int) -> Frame:
        """The next frame of this kind. Frames of another kind before it are dropped. The heartbeats never stop, so the
        wait has a limit of its own."""
        end = time.monotonic() + WAIT_S
        while True:
            assert time.monotonic() < end, f"no frame of kind {kind} came within {WAIT_S}s"
            frame = self.frames.get(timeout=WAIT_S)
            assert frame is not None, f"the engine's stdout ended before a frame of kind {kind}: {self.stderr()}"
            if frame.kind == kind:
                return frame

    def reply(self, request: int) -> messages.Reply:
        frame = self.next(Kind.REPLY)
        assert frame.stream == request
        return messages.from_dict(messages.Reply, codec.loads(frame.payload))

    def exit_code(self) -> int:
        return self.proc.wait(timeout=WAIT_S)

    def stderr(self) -> str:
        return self.proc.stderr.read().decode("utf-8", errors="replace") if self.proc.poll() is not None else ""

    def stop(self) -> None:
        if self.proc.poll() is None:
            with suppress(OSError):
                self.proc.stdin.close()
            try:
                self.proc.wait(timeout=WAIT_S)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=WAIT_S)
        for stream in (self.proc.stdout, self.proc.stderr):
            stream.close()


@pytest.fixture
def start(tmp_path):
    children: list[Child] = []

    def _start(*extra: str, launcher: Path = LAUNCHER) -> Child:
        child = Child(tmp_path / "data", *extra, launcher=launcher)
        children.append(child)
        return child

    yield _start
    for child in children:
        child.stop()


def test_the_first_frame_is_hello_with_the_contract_version_the_epoch_and_the_pid(start) -> None:
    child = start()
    first = child.frames.get(timeout=WAIT_S)
    assert first.kind == Kind.HELLO
    hello = messages.from_dict(messages.Hello, codec.loads(first.payload))
    assert hello.contract_version == CONTRACT_VERSION
    assert hello.epoch > 0
    # A virtual environment's python on Windows is a launcher that starts the real one, so the two IDs can differ.
    assert hello.pid > 0


def test_heartbeats_follow_and_the_uptime_grows(start) -> None:
    child = start()
    beats = [messages.from_dict(messages.Heartbeat, codec.loads(child.next(Kind.HEARTBEAT).payload)) for _ in range(3)]
    assert beats[0].uptime_s < beats[1].uptime_s < beats[2].uptime_s


def test_a_shutdown_frame_stops_the_engine_with_exit_code_0(start) -> None:
    child = start()
    child.next(Kind.HELLO)
    child.send(Kind.SHUTDOWN, codec.dumps({"reason": "test"}))
    assert child.exit_code() == process.EXIT_OK


def test_the_engine_stops_when_its_stdin_ends(start) -> None:
    child = start()
    child.next(Kind.HELLO)
    child.proc.stdin.close()
    assert child.exit_code() == process.EXIT_OK


def test_a_second_engine_on_the_same_data_folder_says_so_and_stops(start, tmp_path) -> None:
    first = start()
    first.next(Kind.HELLO)
    second = start()
    assert second.exit_code() == process.EXIT_LOCKED
    assert "another engine holds the lock" in second.stderr()
    assert second.frames.get(timeout=WAIT_S) is None, "the second engine sent a frame"
    first.next(Kind.HEARTBEAT)


def test_a_new_engine_takes_the_lock_after_the_first_one_stops(start) -> None:
    first = start()
    first.next(Kind.HELLO)
    first.send(Kind.SHUTDOWN)
    assert first.exit_code() == process.EXIT_OK
    second = start()
    assert second.next(Kind.HELLO).kind == Kind.HELLO


def test_a_later_start_has_a_later_epoch(start) -> None:
    epochs = []
    for _ in range(2):
        child = start()
        epochs.append(messages.from_dict(messages.Hello, codec.loads(child.next(Kind.HELLO).payload)).epoch)
        child.send(Kind.SHUTDOWN)
        assert child.exit_code() == process.EXIT_OK
    assert epochs[1] > epochs[0]


def test_the_info_command_answers_on_its_request_number_and_the_engine_loaded_no_home_assistant(start) -> None:
    child = start()
    child.command(process.INFO_COMMAND, request=41)
    reply = child.reply(41)
    assert reply.ok
    info = reply.result
    assert info["contract_version"] == CONTRACT_VERSION and info["pid"] > 0
    assert "padspan_engine" in info["modules"]
    assert "homeassistant" not in info["modules"]
    assert "custom_components" not in info["modules"]


def send_init(child: Child, config_dir: Path) -> None:
    init = messages.Init(
        config_dir=str(config_dir),
        data_dir=str(config_dir / "data"),
        contract_version=CONTRACT_VERSION,
        time_zone="America/Chicago",
    )
    child.send(Kind.INIT, codec.dumps(messages.to_dict(init)))


def test_an_init_frame_is_kept(start, tmp_path) -> None:
    child = start()
    send_init(child, tmp_path)
    child.command(process.INFO_COMMAND, request=1)
    assert child.reply(1).result["init"] is True


def test_an_unknown_command_gets_a_reply_that_says_so(start) -> None:
    child = start()
    child.command("padspan_ha/no_such_command", request=7)
    reply = child.reply(7)
    assert (reply.ok, reply.code) == (False, "unknown_command")
    assert "padspan_ha/no_such_command" in reply.error


def test_a_command_whose_payload_is_no_command_gets_a_reply_and_the_engine_goes_on(start) -> None:
    child = start()
    child.send(Kind.COMMAND, b"{not json", stream=9)
    reply = child.reply(9)
    assert (reply.ok, reply.code) == (False, "bad_payload")
    child.send(Kind.COMMAND, codec.dumps({"data": {}}), stream=10)
    assert child.reply(10).code == "bad_payload"
    child.command(process.INFO_COMMAND, request=11)
    assert child.reply(11).result["counts"]["bad_payloads"] == 2


def test_a_kind_that_the_engine_does_not_know_is_counted_and_breaks_nothing(start) -> None:
    child = start()
    child.send(200, b"from a newer bridge")
    child.send(Kind.BATCH, b"[]")
    child.command(process.INFO_COMMAND, request=2)
    counts = child.reply(2).result["counts"]
    assert counts["unknown_kinds"] == 1
    assert counts["not_handled_yet"] == 1


def test_bytes_that_break_the_wire_format_stop_the_engine_with_exit_code_2(start) -> None:
    child = start()
    child.next(Kind.HELLO)
    child.proc.stdin.write(b"\x00\x00\x00\x01\x00")
    child.proc.stdin.flush()
    assert child.exit_code() == process.EXIT_PROTOCOL
    assert "breaks the wire format" in child.stderr()


def wait_for_the_database(child: Child, config_dir: Path = Path("no such folder")) -> dict:
    """Asks the engine about itself until its database is open, and gives what it says about it. A new home waits for the
    INIT frame first."""
    send_init(child, config_dir)
    end = time.monotonic() + WAIT_S
    for request in itertools.takewhile(lambda _: time.monotonic() < end, itertools.count(1)):
        child.command(process.INFO_COMMAND, request=request)
        database = child.reply(request).result["database"]
        if database["open"]:
            return database
        child.next(Kind.HEARTBEAT)
    raise AssertionError("the database did not open")


def test_the_engine_creates_its_database_and_leaves_one_whole_file_at_the_stop(start, tmp_path) -> None:
    child = start()
    database = wait_for_the_database(child)
    assert (database["write_ahead_log"], database["batch_error"]) == (True, "")
    child.send(Kind.SHUTDOWN)
    assert child.exit_code() == process.EXIT_OK
    assert sorted(file.name for file in (tmp_path / "data").iterdir()) == ["padspan.db", process.LOCK_NAME]
    wait_for_the_database(start())


def test_a_killed_engine_leaves_a_database_that_the_next_one_opens(start) -> None:
    first = start()
    wait_for_the_database(first)
    first.proc.kill()
    first.exit_code()
    wait_for_the_database(start())


def test_a_database_that_does_not_open_stops_the_engine_with_exit_code_4(start, tmp_path) -> None:
    file = tmp_path / "data" / "padspan.db"
    file.parent.mkdir()
    file.write_bytes(b"a file of another program")
    child = start()
    child.next(Kind.HELLO)
    assert child.exit_code() == process.EXIT_DATABASE
    assert "the engine cannot use its database" in child.stderr()
    assert file.read_bytes() == b"a file of another program"


# A child process runs the launcher as a script with this code. After the engine stops, the code says on stderr where
# Python finds each module.
_LAUNCH_AND_TELL = """
import importlib.util, json, runpy, sys
names = json.loads(sys.argv[1])
sys.argv = sys.argv[2:]
try:
    runpy.run_path(sys.argv[0], run_name="__main__")
except SystemExit as stop:
    found = [importlib.util.find_spec(name) for name in names]
    print(json.dumps([stop.code, [spec and spec.origin for spec in found]]), file=sys.stderr)
"""


def test_the_launcher_adds_each_entry_of_the_bridges_sys_path(tmp_path) -> None:
    """The real launcher runs the real engine in a child process, whose stdin is at its end, so the engine stops by
    itself. Then the same process finds a module that only an entry of the bridge's path holds, for each entry."""
    modules = {
        "only_in_the_bridges_first_entry": tmp_path / "site-1",
        "only_in_the_bridges_second_entry": tmp_path / "site-2",
    }
    for name, folder in modules.items():
        folder.mkdir()
        (folder / f"{name}.py").write_text("X = 1\n", encoding="utf-8")
    launch = [
        sys.executable,
        "-E",
        "-c",
        _LAUNCH_AND_TELL,
        json.dumps(list(modules)),
        str(LAUNCHER),
        "--data-dir",
        str(tmp_path / "data"),
    ]

    def _found(*extra: str) -> list:
        run = subprocess.run([*launch, *extra], input=b"", capture_output=True, timeout=WAIT_S, check=False)
        text = run.stderr.decode("utf-8", errors="replace")
        assert run.returncode == 0 and frames.Decoder().feed(run.stdout)[0].kind == Kind.HELLO, text
        return json.loads(text.splitlines()[-1])

    assert _found("--sys-path", json.dumps([str(folder) for folder in modules.values()])) == [
        process.EXIT_OK,
        [str(folder / f"{name}.py") for name, folder in modules.items()],
    ]
    # Without the argument, Python finds neither module.
    assert _found() == [process.EXIT_OK, [None, None]]


def test_no_module_of_the_engines_folder_hides_a_module_of_the_standard_library(start, tmp_path) -> None:
    """The launcher and the engine import `json` and `queue`. A copy of the engine's folder holds a file of each name
    that raises, and the engine in that copy still starts and answers."""
    copy = tmp_path / "engine"
    shutil.copytree(LAUNCHER.parent, copy, ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("json", "queue"):
        (copy / f"{name}.py").write_text("raise RuntimeError('this file hid a module of Python')\n", encoding="utf-8")
    child = start(launcher=copy / LAUNCHER.name)
    child.next(Kind.HELLO)
    child.command(process.INFO_COMMAND, request=1)
    assert child.reply(1).ok
    child.send(Kind.SHUTDOWN)
    assert child.exit_code() == process.EXIT_OK


def test_the_launcher_reads_the_sys_path_argument_in_both_forms_and_survives_a_broken_one() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("run_padspan_engine_for_test", LAUNCHER)
    launcher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)
    assert launcher.extra_paths(["--data-dir", "x", "--sys-path", '["a", "b"]']) == ["a", "b"]
    assert launcher.extra_paths(['--sys-path=["a", 5, "c"]']) == ["a", "c"]
    assert launcher.extra_paths(["--sys-path", "not json"]) == []
    assert launcher.extra_paths(["--sys-path", '{"a": 1}']) == []
    assert launcher.extra_paths(["--data-dir", "x"]) == []


def test_after_take_stdout_a_print_goes_to_stderr(monkeypatch, capsys) -> None:
    class Fake:
        buffer = object()

    fake = Fake()
    monkeypatch.setattr(sys, "stdout", fake)
    assert process.take_stdout() is fake.buffer
    assert sys.stdout is sys.stderr
