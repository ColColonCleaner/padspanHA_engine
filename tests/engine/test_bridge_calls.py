# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""An engine rule asks the bridge for an act on Home Assistant and waits for the result (bridge_calls.py, process.py)."""
from __future__ import annotations

import asyncio
import io
import queue

import pytest

from padspan_engine import codec
from padspan_engine.bridge_calls import BridgeCalls
from padspan_engine.contract import frames, messages
from padspan_engine.contract.frames import Frame, Kind
from padspan_engine.process import EXIT_OK, EngineProcess
from padspan_engine.storage import db

NOTICE = {"session": "stay-1", "target": "", "title": "PadSpan: Example Guest arrived", "message": "Example Guest (the tag) arrived."}
WAIT_S = 5.0


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    connection.close()


async def _frame_of(sink: io.BytesIO, kind: int, count: int = 1) -> Frame:
    """The frame number `count` of one kind in the sink, once the process wrote it."""
    for _ in range(int(WAIT_S / 0.01)):
        found = [frame for frame in frames.Decoder().feed(sink.getvalue()) if frame.kind == kind]
        if len(found) >= count:
            return found[count - 1]
        await asyncio.sleep(0.01)
    raise AssertionError(f"the process wrote no frame number {count} of kind {kind}")


def test_a_replay_answers_a_request_at_once_and_keeps_the_record_of_what_the_rules_asked() -> None:
    async def run() -> tuple:
        calls = BridgeCalls()
        calls.handler = lambda request_type, data: messages.Result(ok=True, result=data["session"] == "stay-1")
        went = await calls.ask("guest_notify", NOTICE)
        refused = await calls.ask("switch_any_entity", {"entity_id": "lock.front_door"})

        def broken(_request_type, _data):
            raise RuntimeError("the stand-in failed")

        calls.handler = broken
        failed = await calls.ask("guest_notify", NOTICE)
        return calls, went, refused, failed

    calls, went, refused, failed = asyncio.run(run())
    assert (went.ok, went.result) == (True, True)
    assert not refused.ok and "switch_any_entity" in refused.error, "a type outside the contract reached the bridge's stand-in"
    assert not failed.ok and "the stand-in failed" in failed.error
    assert [(r.type, r.data) for r in calls.asked] == [("guest_notify", NOTICE), ("guest_notify", NOTICE)]
    assert calls.counts == {"asked": 2, "refused": 1, "timeouts": 0, "late": 0} and calls.outbox == []


def test_the_process_sends_a_request_at_once_and_the_bridges_result_ends_the_rules_wait(database, tmp_path) -> None:
    async def run() -> tuple:
        pieces: queue.Queue = queue.Queue()
        sink = io.BytesIO()
        # A heartbeat each 60s: the request must go out with no frame of the bridge and with no heartbeat.
        process = EngineProcess(pieces.get, sink, heartbeat_s=60.0, database=database, data_dir=tmp_path / "data")
        running = asyncio.create_task(process.run())
        await _frame_of(sink, Kind.HELLO)
        first = asyncio.create_task(process.engine.bridge.ask("guest_notify", NOTICE))
        second = asyncio.create_task(process.engine.bridge.ask("guest_notify", {**NOTICE, "session": "stay-2"}))
        request_1, request_2 = await _frame_of(sink, Kind.REQUEST, 1), await _frame_of(sink, Kind.REQUEST, 2)
        waiting = (first.done(), second.done())
        # The bridge answers the second request first. Each result reaches the rule that asked.
        pieces.put(frames.encode(Frame(Kind.RESULT, request_2.stream, 0, codec.dumps({"ok": False, "error": "no such notify service"}))))
        pieces.put(frames.encode(Frame(Kind.RESULT, request_1.stream, 0, codec.dumps({"ok": True, "result": True}))))
        results = (await asyncio.wait_for(first, WAIT_S), await asyncio.wait_for(second, WAIT_S))
        pieces.put(b"")                                             # the end of stdin
        code = await asyncio.wait_for(running, WAIT_S)
        return process, (request_1, request_2), waiting, results, code

    process, requests, waiting, results, code = asyncio.run(run())
    assert code == EXIT_OK and waiting == (False, False)
    assert requests[0].stream != requests[1].stream and 0 not in (requests[0].stream, requests[1].stream)
    sent = messages.from_dict(messages.Request, codec.loads(requests[0].payload))
    assert (sent.type, sent.data) == ("guest_notify", NOTICE)
    assert (results[0].ok, results[0].result) == (True, True)
    assert (results[1].ok, results[1].error) == (False, "no such notify service")
    assert process.counts["requests"] == 2 and process.engine.bridge.counts["late"] == 0


def test_a_request_with_no_result_in_time_counts_as_not_done_and_a_late_result_is_counted(database, tmp_path) -> None:
    async def run() -> tuple:
        pieces: queue.Queue = queue.Queue()
        sink = io.BytesIO()
        process = EngineProcess(pieces.get, sink, heartbeat_s=60.0, database=database, data_dir=tmp_path / "data")
        running = asyncio.create_task(process.run())
        await _frame_of(sink, Kind.HELLO)
        result = await process.engine.bridge.ask("guest_notify", NOTICE, timeout_s=0.05)
        request = await _frame_of(sink, Kind.REQUEST)
        pieces.put(frames.encode(Frame(Kind.RESULT, request.stream, 0, codec.dumps({"ok": True, "result": True}))))
        # A result that is no Result message, for a second request: its rule gets an answer that is not ok.
        second = asyncio.create_task(process.engine.bridge.ask("guest_notify", NOTICE))
        request_2 = await _frame_of(sink, Kind.REQUEST, 2)
        pieces.put(frames.encode(Frame(Kind.RESULT, request_2.stream, 0, b"{not json")))
        broken = await asyncio.wait_for(second, WAIT_S)
        pieces.put(b"")
        await asyncio.wait_for(running, WAIT_S)
        return process, result, broken

    process, result, broken = asyncio.run(run())
    assert not result.ok and "no result in time" in result.error
    assert process.engine.bridge.counts["timeouts"] == 1 and process.engine.bridge.counts["late"] == 1
    assert not broken.ok and "no Result message" in broken.error and process.counts["bad_payloads"] == 1


def test_the_contract_names_each_request_and_its_two_messages() -> None:
    assert {messages.Request, messages.Result} <= set(messages.MESSAGES)
    assert messages.BRIDGE_REQUESTS == ("guest_notify", "follow_alert", "rule_switch", "alert_move", "auto_backup", "device_area_set",
                                        "subzone_entities_remove", "alert_rooms_rename", "tasmota_list_request")
    assert messages.REQUEST_TIMEOUT_S == 10.0 and messages.AUTO_BACKUP_TIMEOUT_S == 60.0
    assert (int(Kind.REQUEST), int(Kind.RESULT)) == (24, 10)
