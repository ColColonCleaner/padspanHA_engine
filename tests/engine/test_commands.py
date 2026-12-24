# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's commands: the registry, a command's reply, and the frames in the process (commands.py, process.py)."""
from __future__ import annotations

import asyncio
import io
import json
import queue
from pathlib import Path

import pytest

from padspan_engine import codec, commands
from padspan_engine.const import DATA_LOST_AND_FOUND, DOMAIN, refusal
from padspan_engine.context import Engine
from padspan_engine.contract import CONTRACT_VERSION, frames, messages
from padspan_engine.contract.frames import Frame, Kind
from padspan_engine.process import EXIT_OK, EngineProcess
from padspan_engine.storage import db, stored

WAIT_S = 20.0
TABLE = Path(__file__).resolve().parents[2] / "tools" / "conversion" / "tables" / "commands.json"
ADDED = TABLE.with_name("commands-added.json")
KEYS = "ble:02:00:00:5A:5A:41"
FORGET = "padspan_ha/lost_and_found_forget"


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def test_each_command_that_the_engine_serves_is_a_command_of_the_engines_side_in_the_table() -> None:
    table = {row["type"]: row for row in json.loads(TABLE.read_text(encoding="utf-8"))["commands"]}
    added = {row["type"]: row for row in json.loads(ADDED.read_text(encoding="utf-8"))["commands"]}
    assert not set(table) & set(added), "a command of the legacy build is no command that the conversion adds"
    assert commands.COMMANDS, "the engine serves no command"
    for name in commands.COMMANDS:
        row = table.get(name) or added.get(name)
        assert row is not None, f"{name} is no legacy command, and the table of the added commands does not name it"
        assert row["side"] == "engine", f"the table gives {name} to the bridge"
        assert row.get("fate") != "topic", f"{name} is a read that a topic replaces"


def test_each_served_command_that_a_table_calls_a_read_is_in_the_list_of_reads_and_no_other_is() -> None:
    """After a command that is no read, the process makes the state of each open prepared topic again (process.py).
    So a read that the list lacks costs a pass for nothing, and an act in the list leaves a screen with old data."""
    rows = {row["type"]: row for table in (TABLE, ADDED) for row in json.loads(table.read_text(encoding="utf-8"))["commands"]}
    reads = {name for name in commands.COMMANDS if rows[name]["class"] == "read"}
    assert commands.READS == reads, (sorted(reads - commands.READS), sorted(commands.READS - reads))
    assert all(rows[name]["class"] == "act" for name in set(commands.COMMANDS) - reads)


def test_each_command_that_the_conversion_adds_says_what_the_bridge_needs_for_its_handler() -> None:
    """A new command has no legacy handler with a schema and an access rule. Its row holds both for Phase 3, with
    the reason for the command, and the engine serves it. A command that only the bridge sends has no access rule,
    because it has no websocket handler: its row says what makes the bridge send it."""
    rows = json.loads(ADDED.read_text(encoding="utf-8"))["commands"]
    assert [(row["type"], row["sender"]) for row in rows] == [
        ("padspan_ha/calibration_points", "client"), ("padspan_ha/house3d_person_removed", "bridge"),
        ("padspan_ha/house3d_person_renamed", "bridge"), ("padspan_ha/area_renamed", "bridge"),
        ("padspan_ha/house3d_models_import", "bridge")], \
        "a new row: read it, and add it to this list"
    for row in rows:
        assert row["type"].startswith(commands.PREFIX) and row["type"] in commands.COMMANDS, row["type"]
        assert (row["side"], row["fate"]) == ("engine", "command") and row["class"] in ("read", "act"), row["type"]
        if row["sender"] == "client":
            assert row["admin"] in ("never", "always", "with Enhanced security") and "when" not in row, row["type"]
        else:
            assert "admin" not in row and len(row["when"].split()) >= 5 and row["class"] == "act", row["type"]
        assert len(row["why"].split()) >= 10 and row["result"] and row["module"].endswith(".py"), row["type"]
        for name, field in row["fields"].items():
            assert field["kind"] in ("integer", "number", "text", "boolean", "object", "list"), (row["type"], name)
            assert isinstance(field["required"], bool) and field["holds"], (row["type"], name)
            assert field["required"] or "default" in field, f"{row['type']}: the field {name} is not required and has no default"


def test_a_name_gets_one_handler_and_a_name_keeps_the_legacy_prefix() -> None:
    with pytest.raises(ValueError, match="two handlers"):
        commands.command(FORGET)(commands.lost_and_found_forget)
    with pytest.raises(ValueError, match="starts with"):
        commands.command("lost_and_found_forget")


async def test_a_reply_holds_the_result_or_the_refusal_or_the_fault_and_the_engine_goes_on(database, tmp_path, monkeypatch, caplog) -> None:
    engine = Engine(database=database, data_dir=tmp_path / "data")

    async def refuses(_engine, _data):
        raise commands.CommandError("not_found", "No such session.")

    async def breaks(_engine, _data):
        raise RuntimeError("a made-up fault")

    monkeypatch.setitem(commands.COMMANDS, "padspan_ha/example_refuses", refuses)
    monkeypatch.setitem(commands.COMMANDS, "padspan_ha/example_breaks", breaks)
    assert await commands.run(engine, "padspan_ha/no_such_command", {}) == messages.Reply(
        ok=False, error="the engine has no command padspan_ha/no_such_command", code="unknown_command")
    # A refusal keeps the legacy code and the legacy sentence.
    assert await commands.run(engine, "padspan_ha/example_refuses", {}) == messages.Reply(ok=False, error="No such session.", code="not_found")

    # A refusal with a value keeps the sentence's template and its values, as the legacy handler gave them to Home
    # Assistant's send_error, so a client says the sentence in its own language.
    async def refuses_a_room(_engine, _data):
        raise commands.CommandError("not_found", **refusal("{room} is not a room on the map.", room="Loft"))

    monkeypatch.setitem(commands.COMMANDS, "padspan_ha/example_refuses_a_room", refuses_a_room)
    named = await commands.run(engine, "padspan_ha/example_refuses_a_room", {})
    assert named == messages.Reply(ok=False, error="Loft is not a room on the map.", code="not_found",
                                   translation_key="{room} is not a room on the map.", translation_placeholders={"room": "Loft"})
    assert messages.from_dict(messages.Reply, codec.loads(codec.dumps(messages.to_dict(named)))) == named
    broken = await commands.run(engine, "padspan_ha/example_breaks", {})
    assert (broken.ok, broken.code, broken.error) == (False, "failed", "RuntimeError: a made-up fault")
    assert "The command padspan_ha/example_breaks failed" in caplog.text
    # A field of a wrong kind, and a missing one.
    for data in ({}, {"key": 7}, {"key": None}, {"key": True}):
        refused = await commands.run(engine, FORGET, data)
        assert (refused.ok, refused.code, refused.error) == (False, "invalid_format", "the command needs the field key"), data


async def test_the_forget_of_a_last_room_removes_the_record_from_the_store_and_from_the_database(database, tmp_path) -> None:
    from padspan_engine.lost_and_found_store import LostAndFoundStore

    engine = Engine(database=database, data_dir=tmp_path / "data")
    store = LostAndFoundStore(engine)
    await store.async_load()
    engine.data[DOMAIN] = {DATA_LOST_AND_FOUND: store}
    store.records[KEYS] = {"room": "Hall", "ts": 1_790_000_000.0}
    store.records["ble:02:00:00:5A:5A:42"] = {"room": "Den", "ts": 1_790_000_000.0}
    await store.store.async_save(store.records)
    assert await commands.run(engine, FORGET, {"key": KEYS}) == messages.Reply(ok=True, result={"ok": True})
    assert list(store.records) == ["ble:02:00:00:5A:5A:42"]
    again = LostAndFoundStore(engine)
    await again.async_load()
    assert list(again.records) == ["ble:02:00:00:5A:5A:42"]
    # A key that the store does not hold is no fault, as in the legacy handler.
    assert (await commands.run(engine, FORGET, {"key": "no such key"})).ok
    # With no store, the legacy handler answered ok too.
    engine.data[DOMAIN] = {}
    assert (await commands.run(engine, FORGET, {"key": KEYS})).ok


def test_a_command_frame_runs_as_a_task_and_its_reply_carries_the_request_number(database, tmp_path) -> None:
    async def run() -> tuple:
        pieces: queue.Queue = queue.Queue()
        sink = io.BytesIO()
        process = EngineProcess(pieces.get, sink, heartbeat_s=60.0, database=database, data_dir=tmp_path / "data")
        running = asyncio.create_task(process.run())

        def put(kind: int, message, stream: int = 0) -> None:
            pieces.put(frames.encode(Frame(kind, stream, 0, codec.dumps(messages.to_dict(message)))))

        async def replies(count: int) -> list:
            for _ in range(int(WAIT_S / 0.02)):
                found = [(f.stream, codec.loads(f.payload)) for f in frames.Decoder().feed(sink.getvalue()) if f.kind == Kind.REPLY]
                if len(found) >= count:
                    return found
                await asyncio.sleep(0.02)
            raise AssertionError(f"the process sent no {count} replies")

        # Before the engine's start, a command of the engine waits for nothing: the reply says that it is too early.
        put(Kind.COMMAND, messages.Command(type=FORGET, data={"key": KEYS}), stream=11)
        early = (await replies(1))[0]
        (tmp_path / "config" / ".storage").mkdir(parents=True)
        put(Kind.INIT, messages.Init(config_dir=str(tmp_path / "config"), data_dir=str(tmp_path / "data"),
                                     contract_version=CONTRACT_VERSION))
        for _ in range(int(WAIT_S / 0.02)):
            if process.started is not None:
                break
            await asyncio.sleep(0.02)
        records = process.engine.data[DOMAIN][DATA_LOST_AND_FOUND].records
        records[KEYS] = {"room": "Hall", "ts": 1_790_000_000.0}
        put(Kind.COMMAND, messages.Command(type=FORGET, data={"key": KEYS}), stream=12)
        put(Kind.COMMAND, messages.Command(type="padspan_ha/no_such_command"), stream=13)
        found = await replies(3)
        pieces.put(b"")                                             # the end of stdin
        code = await asyncio.wait_for(running, WAIT_S)
        return process, early, found, dict(records), code

    process, early, found, records, code = asyncio.run(run())
    assert code == EXIT_OK
    no_values = {"translation_key": "", "translation_placeholders": {}}
    assert early == (11, {"ok": False, "result": None, "error": "the engine has not made its stores yet", "code": "not_ready", **no_values})
    by_number = dict(found)
    assert by_number[12] == {"ok": True, "result": {"ok": True}, "error": "", "code": "", **no_values} and records == {}
    assert by_number[13]["code"] == "unknown_command"
    assert process.counts["commands"] == 1
