# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's process under a fake parent: start, heartbeat, commands, the lock and each way to stop.

Each test starts the real launcher as a child process and talks to it in
frames over pipes, as the bridge does. A test waits for a frame or for the
child's exit, and never for a fixed time.
"""
from __future__ import annotations

import json
import queue
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from padspan_engine import codec, process
from padspan_engine.contract import CONTRACT_VERSION, frames, messages
from padspan_engine.contract.frames import Frame, Kind
from padspan_engine.storage import db, snapshots

LAUNCHER = Path(__file__).resolve().parents[2] / "custom_components" / "padspan_ha" / "engine" / "run_padspan_engine.py"
WAIT_S = 20


class Child:
    """A running engine, with its frames in a queue."""

    def __init__(self, data_dir: Path, *extra: str) -> None:
        self.proc = subprocess.Popen([sys.executable, "-E", str(LAUNCHER), "--data-dir", str(data_dir), "--heartbeat-s", "0.05", *extra],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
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
        """The next frame of this kind. Frames of another kind before it are dropped."""
        while True:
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
            try:
                self.proc.stdin.close()
            except OSError:
                pass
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

    def _start(*extra: str, data_dir: Path | None = None) -> Child:
        child = Child(data_dir or tmp_path / "data", *extra)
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


def test_an_init_frame_is_kept(start, tmp_path) -> None:
    child = start()
    init = messages.Init(config_dir=str(tmp_path), data_dir=str(tmp_path / "data"), contract_version=CONTRACT_VERSION)
    child.send(Kind.INIT, codec.dumps(messages.to_dict(init)))
    child.command(process.INFO_COMMAND, request=1)
    assert child.reply(1).result["init"] is True


def test_the_engine_takes_home_assistants_own_settings_from_init_and_from_each_later_change(start, tmp_path) -> None:
    child = start()
    init = messages.Init(config_dir=str(tmp_path), data_dir=str(tmp_path / "data"), contract_version=CONTRACT_VERSION,
                         time_zone="Europe/Berlin", unit_system="metric", language="de", latitude=10.0, longitude=20.0)
    child.send(Kind.INIT, codec.dumps(messages.to_dict(init)))
    child.command(process.INFO_COMMAND, request=1)
    assert child.reply(1).result["home"] == {"time_zone": "Europe/Berlin", "unit_system": "metric", "language": "de",
                                             "latitude": 10.0, "longitude": 20.0}
    # A change of one setting: the others stay.
    child.send(Kind.INPUT, codec.dumps({"kind": "home", "data": {"time_zone": "America/Chicago"}}))
    child.command(process.INFO_COMMAND, request=2)
    home = child.reply(2).result["home"]
    assert (home["time_zone"], home["language"], home["latitude"]) == ("America/Chicago", "de", 10.0)


def _start_with_storage(start, config: Path, data_dir: Path, request: int) -> dict:
    """One start of the engine on a config folder: its report on the stored data, then a clean stop."""
    child = start(data_dir=data_dir)
    child.next(Kind.HELLO)
    init = messages.Init(config_dir=str(config), data_dir=str(data_dir), contract_version=CONTRACT_VERSION)
    child.send(Kind.INIT, codec.dumps(messages.to_dict(init)))
    child.command(process.INFO_COMMAND, request=request)
    told = child.reply(request).result["storage"]
    child.send(Kind.SHUTDOWN)
    assert child.exit_code() == process.EXIT_OK
    return told


def _dump(data_dir: Path) -> str:
    conn = sqlite3.connect(data_dir / "padspan.db")
    try:
        return "\n".join(conn.iterdump())
    finally:
        conn.close()


def test_the_engine_opens_its_database_at_its_start_and_says_so_before_any_init(start, tmp_path) -> None:
    child = start()
    child.command(process.INFO_COMMAND, request=1)
    assert child.reply(1).result["storage"] is None
    assert (tmp_path / "data" / "padspan.db").is_file()


def test_the_first_start_takes_the_legacy_data_and_reports_it(start, synthetic_config, tmp_path) -> None:
    told = _start_with_storage(start, synthetic_config, tmp_path / "data", 1)
    assert len(told["imported"]) == 23 and told["failed"] == [] and told["changed"] == [] and told["healthy"] is True
    assert "padspan_ha.calibration" in told["imported"] and told["originals_copied"] > 20


def test_ten_restarts_and_a_second_import_leave_the_database_unchanged(start, synthetic_config, tmp_path) -> None:
    data_dir = tmp_path / "data"
    first = _start_with_storage(start, synthetic_config, data_dir, 1)
    dump = _dump(data_dir)
    for n in range(2, 12):
        told = _start_with_storage(start, synthetic_config, data_dir, n)
        assert told["imported"] == [] and told["unchanged"] == len(first["imported"]), f"start {n}"
        assert told["database_id"] == first["database_id"] and told["originals_copied"] == 0
        assert _dump(data_dir) == dump, f"the database changed at start {n}"


def test_a_database_file_that_is_no_database_stops_the_engine_with_exit_code_4(start, tmp_path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "padspan.db").write_bytes(b"this is no database file, and it is longer than a page header" * 40)
    child = start(data_dir=data_dir)
    assert child.exit_code() == process.EXIT_DATABASE
    assert "does not open" in child.stderr()


def test_a_bad_database_with_a_snapshot_comes_back_and_the_engine_says_so(start, tmp_path) -> None:
    data_dir = tmp_path / "data"
    path = data_dir / db.DATABASE_NAME
    db.open_database(path).close()
    good = snapshots.write(path, data_dir / snapshots.FOLDER, "auto")
    path.write_bytes(b"this is no database file, and it is longer than a page header" * 40)
    child = start(data_dir=data_dir)
    child.next(Kind.HELLO)
    child.command(process.INFO_COMMAND, request=1)
    result = child.reply(1).result
    recovery = result["recovery"]
    assert recovery["restored_from"] == good.name and recovery["skipped"] == [] and "not a database" in recovery["fault"]
    assert (data_dir / recovery["bad_file"]).read_bytes().startswith(b"this is no database file")
    assert result["storage"] is None, "no init came, so the engine imported nothing"
    child.send(Kind.SHUTDOWN)
    assert child.exit_code() == process.EXIT_OK
    assert f"came back from the snapshot {good.name}" in child.stderr()
    # The database that came back passes the check.
    restored = sqlite3.connect(path)
    try:
        assert restored.execute("PRAGMA quick_check").fetchall() == [("ok",)]
    finally:
        restored.close()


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


def test_an_input_frame_reaches_its_view_in_the_engine_process(start) -> None:
    child = start()
    child.command(process.INFO_COMMAND, request=1)
    assert child.reply(1).result["views"] == {"areas": 0, "floors": 0, "states": 0, "devices": 0, "entities": 0, "config_entries": 0}
    child.send(Kind.INPUT, codec.dumps({"kind": "areas", "data": {
        "areas": [{"id": "hall", "name": "Hall", "floor_id": "ground"}, {"id": "den", "name": "Den"}],
        "floors": [{"floor_id": "ground", "name": "Ground", "level": 0}]}}))
    child.send(Kind.INPUT, codec.dumps({"kind": "entity_states", "data": {"states": [{"entity_id": "person.example_owner", "state": "home"}]}}))
    child.send(Kind.INPUT, codec.dumps({"kind": "devices", "data": {"devices": [{"id": "dev-1", "name": "hall-proxy", "area_id": "hall"}]}}))
    child.send(Kind.INPUT, codec.dumps({"kind": "entities", "data": {"entities": [
        {"entity_id": "sensor.hall_proxy_uptime", "device_id": "dev-1"}, {"entity_id": "binary_sensor.den_motion", "area_id": "den"}]}}))
    child.send(Kind.INPUT, codec.dumps({"kind": "ripple", "data": {"kinds": {"binary_sensor.den_motion": "room"}}}))
    child.send(Kind.INPUT, codec.dumps({"kind": "features", "data": {"tier": "free", "addons": []}}))
    # A kind that the contract does not hold, and a payload that is no Input.
    child.send(Kind.INPUT, codec.dumps({"kind": "from a newer bridge", "data": {}}))
    child.send(Kind.INPUT, b"{not json")
    child.command(process.INFO_COMMAND, request=2)
    result = child.reply(2).result
    assert result["views"] == {"areas": 2, "floors": 1, "states": 1, "devices": 1, "entities": 2, "config_entries": 0}
    assert (result["counts"]["inputs"], result["counts"]["not_handled_yet"], result["counts"]["bad_payloads"]) == (6, 1, 1)
    # A later message of a kind is whole: the den is gone.
    child.send(Kind.INPUT, codec.dumps({"kind": "areas", "data": {"areas": [{"id": "hall", "name": "Hall"}]}}))
    child.command(process.INFO_COMMAND, request=3)
    assert child.reply(3).result["views"] == {"areas": 1, "floors": 0, "states": 1, "devices": 1, "entities": 2, "config_entries": 0}


def test_after_init_the_engine_makes_its_stores_and_its_feed_and_a_batch_reaches_the_feed(start, tmp_path) -> None:
    child = start()
    batch = {"now": 100.0, "wall": 1_790_000_000.0, "records": [
        [messages.PATH_CALLBACK, "02:00:00:5A:5A:01", "02:00:00:5A:5A:F1", -60, 99.5,
         {"name": "", "manufacturer_data": {"65535": "0102"}, "service_data": {}, "service_uuids": [], "connectable": False}]]}
    # Before INIT the engine has no feed: a batch is counted, and it breaks nothing.
    child.send(Kind.BATCH, codec.dumps(batch))
    child.command(process.INFO_COMMAND, request=1)
    before = child.reply(1).result
    assert before["started"] is None and (before["counts"]["batches"], before["counts"]["not_handled_yet"]) == (0, 1)
    (tmp_path / "config" / ".storage").mkdir(parents=True)
    init = messages.Init(config_dir=str(tmp_path / "config"), data_dir=str(tmp_path / "data"), contract_version=CONTRACT_VERSION)
    child.send(Kind.INIT, codec.dumps(messages.to_dict(init)))
    # The frames after INIT wait until the start is done, so each one finds the feed.
    child.send(Kind.INPUT, codec.dumps({"kind": "receivers", "data": {"receivers": [], "callbacks": True, "per_address": False}}))
    child.send(Kind.BATCH, codec.dumps(batch))
    child.send(Kind.BATCH, b"{not json")
    child.command(process.INFO_COMMAND, request=2)
    result = child.reply(2).result
    assert result["started"] == {"ready": ["settings", "maps", "model", "objects", "movement", "lost_and_found", "forensics", "adaptive", "calibration",
                                           "traceback", "device_registry", "capture", "coordinator", "bluetooth_live",
                                           "presence_coordinator"],
                                 "failed": {},
                                 "ingest": {"records": 1, "unknown_paths": 0, "content_missing": 0, "mqtt": 0, "mqtt_off": 0,
                                            "mqtt_unknown": 0}}
    assert (result["counts"]["batches"], result["counts"]["inputs"], result["counts"]["bad_payloads"]) == (1, 1, 1)
    # The start loaded each store's module, and still no module of Home Assistant.
    assert "padspan_engine" in result["modules"] and "homeassistant" not in result["modules"] and "custom_components" not in result["modules"]
    # A second INIT makes nothing again: the feed keeps its record.
    child.send(Kind.INIT, codec.dumps(messages.to_dict(init)))
    child.command(process.INFO_COMMAND, request=3)
    assert child.reply(3).result["started"]["ingest"]["records"] == 1
    child.send(Kind.SHUTDOWN)
    assert child.exit_code() == process.EXIT_OK


def test_after_init_the_solver_polls_in_the_engine_process_and_stops_with_it(start, tmp_path) -> None:
    """The real process: the feed takes a batch, the snapshot build gives the solver its input, and the solver's tick
    runs a poll. No bridge answers here, so the test reads the tick's counts from the info command."""
    child = start()
    child.command(process.INFO_COMMAND, request=1)
    assert child.reply(1).result["polls"] == {"done": 0, "failed": 0, "last_s": None, "told": 0, "devices": None,
                                              "waits_for_batch": True}
    (tmp_path / "config" / ".storage").mkdir(parents=True)
    init = messages.Init(config_dir=str(tmp_path / "config"), data_dir=str(tmp_path / "data"), contract_version=CONTRACT_VERSION)
    child.send(Kind.INIT, codec.dumps(messages.to_dict(init)))
    child.send(Kind.INPUT, codec.dumps({"kind": "receivers", "data": {"receivers": [], "callbacks": True, "per_address": False}}))
    # The solver's first poll waits for the bridge's first batch: a poll of an empty house takes each device as gone.
    time.sleep(1.5)
    child.command(process.INFO_COMMAND, request=100)
    waiting = child.reply(100).result
    assert waiting["polls"]["done"] == 0 and waiting["polls"]["waits_for_batch"] is True
    assert "presence_coordinator" in waiting["started"]["ready"]
    child.send(Kind.BATCH, codec.dumps({"now": 100.0, "wall": 1_790_000_000.0, "records": [
        [messages.PATH_CALLBACK, "02:00:00:5A:5A:01", "02:00:00:5A:5A:F1", -60, 99.5,
         {"name": "", "manufacturer_data": {"65535": "0102"}, "service_data": {}, "service_uuids": [], "connectable": False}]]}))
    polls = {}
    for request in range(2, 60):
        child.command(process.INFO_COMMAND, request=request)
        result = child.reply(request).result
        polls = result["polls"]
        # The first poll runs after the batch's frame, so it holds the device that the batch named.
        if polls["done"] >= 1 and polls["devices"] == 1:
            break
        time.sleep(0.25)
    assert polls["done"] >= 1 and polls["failed"] == 0 and polls["devices"] == 1, child.stderr()
    assert isinstance(polls["last_s"], float) and result["started"]["ingest"]["records"] == 1
    # Each poll's POLL frame went in the same step as the poll's count.
    assert polls["told"] == polls["done"], child.stderr()
    assert "presence_coordinator" in result["started"]["ready"] and result["started"]["failed"] == {}
    assert "homeassistant" not in result["modules"]
    child.send(Kind.SHUTDOWN)
    assert child.exit_code() == process.EXIT_OK


def test_the_models_sync_runs_in_the_process_once_the_bridge_sent_the_devices_and_the_areas(start, tmp_path) -> None:
    child = start()
    (tmp_path / "config" / ".storage").mkdir(parents=True)
    init = messages.Init(config_dir=str(tmp_path / "config"), data_dir=str(tmp_path / "data"), contract_version=CONTRACT_VERSION)
    child.send(Kind.INIT, codec.dumps(messages.to_dict(init)))
    child.send(Kind.INPUT, codec.dumps({"kind": "devices", "data": {"devices": [
        {"id": "d1", "name": "kitchen-proxy", "area_id": "kitchen", "identifiers": [["esphome", "kitchen-proxy"]]}]}}))
    child.command(process.INFO_COMMAND, request=1)
    assert child.reply(1).result["model_synced"] is False          # devices, and no area yet
    child.send(Kind.INPUT, codec.dumps({"kind": "areas", "data": {"areas": [{"id": "kitchen", "name": "Kitchen"}]}}))
    synced = False
    for request in range(2, 40):
        child.command(process.INFO_COMMAND, request=request)
        synced = child.reply(request).result["model_synced"]
        if synced:
            break
        time.sleep(0.1)
    assert synced is True, child.stderr()
    child.send(Kind.SHUTDOWN)
    assert child.exit_code() == process.EXIT_OK


def test_bytes_that_break_the_wire_format_stop_the_engine_with_exit_code_2(start) -> None:
    child = start()
    child.next(Kind.HELLO)
    child.proc.stdin.write(b"\x00\x00\x00\x01\x00")
    child.proc.stdin.flush()
    assert child.exit_code() == process.EXIT_PROTOCOL
    assert "breaks the wire format" in child.stderr()


# A child process runs the launcher as a script with this code. After the engine's stop, the code tells on stderr where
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
    modules = {"only_in_the_bridges_first_entry": tmp_path / "site-1", "only_in_the_bridges_second_entry": tmp_path / "site-2"}
    for name, folder in modules.items():
        folder.mkdir()
        (folder / f"{name}.py").write_text("X = 1\n", encoding="utf-8")
    launch = [sys.executable, "-E", "-c", _LAUNCH_AND_TELL, json.dumps(list(modules)), str(LAUNCHER), "--data-dir", str(tmp_path / "data")]

    def _found(*extra: str) -> list:
        run = subprocess.run([*launch, *extra], input=b"", capture_output=True, timeout=WAIT_S, check=False)
        text = run.stderr.decode("utf-8", errors="replace")
        assert run.returncode == 0 and frames.Decoder().feed(run.stdout)[0].kind == Kind.HELLO, text
        return json.loads(text.splitlines()[-1])

    assert _found("--sys-path", json.dumps([str(folder) for folder in modules.values()])) == [
        process.EXIT_OK, [str(folder / f"{name}.py") for name, folder in modules.items()]]
    # Without the argument, Python finds neither module.
    assert _found() == [process.EXIT_OK, [None, None]]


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
