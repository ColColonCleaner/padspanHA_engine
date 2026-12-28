# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The topic `receivers`: the receivers of the screen's copy, the list `ble.radios`, as a stream (topics.py).

The legacy read `padspan_ha/live_snapshot` gave the receivers with their live state in `ble.radios`, beside the
devices. The topic gives that list as entities, and a client makes the list again with `receivers_of`. The cases hold
that to exact equality. The state comes from the screen's copy that the topic `devices` uses, and
tests/engine/test_topic_people.py holds the shared copy of the three topics with a real frame loop.
"""
from __future__ import annotations

import json

import pytest

from padspan_engine import codec, streams, topics
from padspan_engine import snapshot_builder as SB
from padspan_engine.const import DOMAIN
from padspan_engine.context import Engine
from padspan_engine.storage import db, stored
from tests.engine.test_process_streams import TABLE

HALL = "02:00:00:5A:5A:F1"
DEN = "02:00:00:5A:5A:F2"


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _radios() -> list[dict]:
    """Two records of one source, a null field, a number that is no whole number, and a true beside a 1."""
    return [
        {"source": HALL, "name": "Hall receiver", "area_name": "Hall", "scanning": True, "rssi_offset": 1},
        {"source": DEN, "name": "Den receiver", "area_name": None, "scanning": True, "rssi_offset": 2.5},
        {"source": HALL, "name": "Hall adapter", "area_name": "Hall", "scanning": False, "rssi_offset": 0},
    ]


def _copy(radios: list[dict] | None = None) -> dict:
    radios = _radios() if radios is None else radios
    return {"objects": {"list": [], "summary": {"total": 0}}, "ble": {"radios": radios, "advertisements": []}, "radios": radios}


def test_a_client_makes_the_legacy_list_from_the_entities() -> None:
    snap = _copy()
    entities = topics.receivers_entities(snap)
    assert list(entities) == [f"receiver:{HALL}", f"receiver:{DEN}", f"receiver:{HALL}#2", "receivers"]
    assert entities["receivers"] == {"order": list(entities)[:3]}, "the entity receivers holds its order alone"
    assert topics.receivers_of(entities) == snap["ble"]["radios"]
    # Through a real stream, as a client gets it: encoded, with no null field, and decoded again.
    stream = streams.Stream("receivers", "wall", "member", epoch=1)
    stream.begin(entities)
    made = topics.receivers_of(codec.loads(stream.snapshot().payload)["entities"])
    expected = [{name: value for name, value in radio.items() if value is not None} for radio in _radios()]
    assert streams.same(made, expected), "the list from the entities is not the legacy list"
    wrong = [dict(radio) for radio in expected]
    wrong[0]["scanning"] = 1
    assert not streams.same(made, wrong)
    assert topics.receivers_entities({"objects": {}}) == {"receivers": {"order": []}}


def test_a_change_of_one_receiver_is_a_delta_with_that_field_alone_and_a_receiver_that_leaves_is_a_removal() -> None:
    stream = streams.Stream("receivers", "wall", "member", epoch=1)
    stream.begin(topics.receivers_entities(_copy()))
    later = _radios()
    later[1]["scanning"] = False
    stream.offer(topics.receivers_entities(_copy(later)))
    delta = codec.loads(stream.flush(1.0).payload)
    assert delta["upserts"] == {f"receiver:{DEN}": {"scanning": False}} and delta["removals"] == []
    del later[2]
    stream.offer(topics.receivers_entities(_copy(later)))
    delta = codec.loads(stream.flush(2.0).payload)
    assert delta["removals"] == [f"receiver:{HALL}#2"]
    assert delta["upserts"] == {"receivers": {"order": [f"receiver:{HALL}", f"receiver:{DEN}"]}}


async def test_the_state_is_the_same_object_until_the_engine_makes_the_next_copy(database, tmp_path) -> None:
    engine = Engine(database=database, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {}
    assert topics.state(engine, "receivers", "member") == {}, "a state with no copy made"
    engine.data[DOMAIN][SB.SCREEN_COPY] = _copy()
    first = topics.state(engine, "receivers", "member")
    assert first is topics.state(engine, "receivers", "administrator") and "receivers" in first
    engine.data[DOMAIN][SB.SCREEN_COPY] = _copy()
    second = topics.state(engine, "receivers", "member")
    assert second is not first and second == first
    topics.RELEASE[topics.SHARED_STATE["receivers"]](engine)
    assert topics.state(engine, "receivers", "member") == {} and SB.SCREEN_COPY not in engine.data[DOMAIN]


def test_the_topic_is_in_the_table_with_the_access_rule_of_the_read_that_its_state_comes_from() -> None:
    table = json.loads(TABLE.read_text(encoding="utf-8"))["topics"]
    commands = json.loads((TABLE.parent / "commands.json").read_text(encoding="utf-8"))["commands"]
    rule = next(row["admin"] for row in commands if row["type"] == "padspan_ha/live_snapshot")
    row = table["receivers"]
    assert "receivers" in topics.TOPICS and topics.SHARED_STATE["receivers"] == "devices"
    assert row["reads"] == {} and row["from"]["padspan_ha/live_snapshot"]["access"] == rule == "never"
    assert row["access"] == "each role" and row["side"] == "engine"
