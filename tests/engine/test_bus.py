# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""An engine rule fires an event for Home Assistant's bus under the legacy name, and the process sends it to the
bridge (context.py, process.py, contract/messages.py)."""
from __future__ import annotations

import asyncio
import io

import pytest

from padspan_engine import codec
from padspan_engine.context import Bus, Engine
from padspan_engine.contract import frames, messages
from padspan_engine.contract.frames import Frame, Kind
from padspan_engine.process import EXIT_OK, EngineProcess
from padspan_engine.storage import db

ARRIVED = {"device_key": "ibeacon:example", "label": "Example keys", "room": "Hall"}


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    connection.close()


def _frames_of(sink: io.BytesIO) -> list[Frame]:
    return frames.Decoder().feed(sink.getvalue())


def test_an_event_waits_in_the_order_of_its_firing_and_a_type_outside_the_contract_is_refused() -> None:
    bus = Bus()
    data = dict(ARRIVED)
    bus.async_fire("padspan_device_arrived", data)
    bus.async_fire("padspan_device_departed", {"device_key": "ibeacon:example", "label": "Example keys"})
    bus.async_fire("padspan_ha_guest")
    bus.async_fire("call_service", {"domain": "light", "service": "turn_on"})
    bus.async_fire("call_service")
    data["room"] = "changed after the firing"
    events = bus.take()
    assert [e.type for e in events] == ["padspan_device_arrived", "padspan_device_departed", "padspan_ha_guest"]
    assert events[0].data == ARRIVED and events[2].data == {}, "an event holds its data as it was at the firing"
    assert bus.refused == {"call_service": 2} and bus.take() == []


def test_the_engines_bus_has_the_legacy_name_and_each_type_is_a_message_of_the_contract(database, tmp_path) -> None:
    engine = Engine(database=database, data_dir=tmp_path / "data")
    engine.bus.async_fire("padspan_device_arrived", ARRIVED)
    assert messages.to_dict(engine.bus.outbox[0]) == {"type": "padspan_device_arrived", "data": ARRIVED}
    assert messages.Event in messages.MESSAGES and len(set(messages.BUS_EVENTS)) == len(messages.BUS_EVENTS) == 3


def test_the_process_sends_each_event_as_a_frame_after_the_frame_that_it_handled(database, tmp_path) -> None:
    sink = io.BytesIO()
    pieces = [frames.encode(Frame(Kind.INPUT, 0, 0, codec.dumps({"kind": "areas", "data": {"areas": []}}))), b""]
    process = EngineProcess(lambda: pieces.pop(0), sink, heartbeat_s=60.0, database=database, data_dir=tmp_path / "data")
    # The solver is not in the process yet, so the test fires for it. The loop sends what waits after a frame.
    process.engine.bus.async_fire("padspan_device_arrived", ARRIVED)
    process.engine.bus.async_fire("padspan_device_departed", {"device_key": "ibeacon:example", "label": "Example keys"})
    assert asyncio.run(process.run()) == EXIT_OK
    sent = _frames_of(sink)
    assert [f.kind for f in sent] == [Kind.HELLO, Kind.EVENT, Kind.EVENT]
    first = messages.from_dict(messages.Event, codec.loads(sent[1].payload))
    assert (first.type, first.data) == ("padspan_device_arrived", ARRIVED)
    assert codec.loads(sent[2].payload)["type"] == "padspan_device_departed"
    assert process.counts["events"] == 2 and process.engine.bus.outbox == []


def test_an_event_of_the_engines_own_task_goes_out_at_the_next_heartbeat(database, tmp_path) -> None:
    sink = io.BytesIO()
    waited = []

    def read() -> bytes:
        # The bridge sends nothing. The second read ends stdin, after the loop had time for one heartbeat.
        if not waited:
            waited.append(True)
            import time
            time.sleep(0.3)
        return b""

    process = EngineProcess(read, sink, heartbeat_s=0.05, database=database, data_dir=tmp_path / "data")
    process.engine.bus.async_fire("padspan_ha_guest", {"type": "arrived", "guest": "Example Guest"})
    assert asyncio.run(process.run()) == EXIT_OK
    kinds = [f.kind for f in _frames_of(sink)]
    assert kinds[:3] == [Kind.HELLO, Kind.EVENT, Kind.HEARTBEAT], "the event did not go out before the first heartbeat"
