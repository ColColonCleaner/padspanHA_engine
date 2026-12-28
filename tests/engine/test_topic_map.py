# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The topic `map`: one map, which the parameter `id` names, as a stream (topics.py).

The legacy read `padspan_ha/maps_list` gave each map. The topic `maps` gives each one under its id, and the topic `map`
gives one of them as the entity `map`, so a view of one plan gets the deltas of that plan alone. The cases run a real
frame loop with the maps store that the engine's start makes.
"""
from __future__ import annotations

import json

import pytest

from padspan_engine import topics
from padspan_engine.const import DATA_MAPS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.contract.frames import Kind
from padspan_engine.storage import db, stored
from tests.engine.test_process_streams import TABLE, Loop, _run


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _maps() -> dict:
    return {"maps": [{"id": "m1", "name": "Example plan", "floor_id": "main", "scale_m_per_px": 0.02, "receivers": []},
                     {"id": "m2", "name": "Example loft", "floor_id": "loft", "scale_m_per_px": 0.03, "receivers": []},
                     {"name": "no id"}]}


def test_the_entity_is_the_record_of_the_topic_maps_under_that_id_and_each_other_case_is_empty(database, tmp_path) -> None:
    async def steps(loop: Loop) -> None:
        await loop.init()
        engine = loop.process.engine
        engine.data[DOMAIN][DATA_MAPS].data = _maps()
        every = topics.state(engine, "maps", "member")
        for map_id in ("m1", "m2"):
            assert topics.state(engine, "map", "member", {"id": map_id}) == {"map": every[map_id]}
        assert topics.state(engine, "map", "administrator", {"id": "m1"})["map"] is every["m1"]
        assert topics.state(engine, "map", "member") == {} and topics.state(engine, "map", "member", {"id": ""}) == {}
        assert topics.state(engine, "map", "member", {"id": "none"}) == {}
        assert topics.state(engine, "map", "member", {"device": "m1"}) == {}, "the parameter is id"

    _run(tmp_path, database, steps)
    # Before the store loads, the engine holds no maps store.
    engine = Engine(database=database, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {}
    assert topics.state(engine, "map", "member", {"id": "m1"}) == {}


def test_two_streams_with_two_ids_hold_two_maps_and_a_change_or_a_delete_reaches_its_own_stream_alone(database, tmp_path) -> None:
    async def steps(loop: Loop) -> None:
        await loop.init()
        maps = loop.process.engine.data[DOMAIN][DATA_MAPS]
        maps.data = _maps()
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="map", client_class="desktop", params={"id": "m1"}), stream=1)
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="map", client_class="wall", params={"id": "m2"}), stream=2)
        await loop.until(lambda: len(loop.sent()) == 2)
        assert [(kind, stream, payload["entities"]["map"]["name"]) for kind, stream, _q, payload in loop.sent()] == [
            ("SNAPSHOT", 1, "Example plan"), ("SNAPSHOT", 2, "Example loft")]
        assert list(loop.sent(1)[0][3]["entities"]) == ["map"]

        # A change of one field of one map is a delta of that field, on that map's stream alone.
        maps.data["maps"][0]["scale_m_per_px"] = 0.025
        await loop.until(lambda: len(loop.sent(1)) == 2)
        kind, _stream, seq, payload = loop.sent(1)[1]
        assert (kind, seq, payload["upserts"], payload["removals"]) == ("DELTA", 1, {"map": {"scale_m_per_px": 0.025}}, [])
        # A deleted map is a removal of the entity.
        del maps.data["maps"][1]
        await loop.until(lambda: len(loop.sent(2)) == 2)
        kind, _stream, seq, payload = loop.sent(2)[1]
        assert (kind, seq, payload["upserts"], payload["removals"]) == ("DELTA", 1, {}, ["map"])
        assert len(loop.sent(1)) == 2, "the stream of another map got a delta"

    _run(tmp_path, database, steps)


def test_the_topic_is_in_the_table_with_its_parameter_and_the_access_rule_of_the_read_that_its_state_comes_from() -> None:
    table = json.loads(TABLE.read_text(encoding="utf-8"))["topics"]
    commands = json.loads((TABLE.parent / "commands.json").read_text(encoding="utf-8"))["commands"]
    rule = next(row["admin"] for row in commands if row["type"] == "padspan_ha/maps_list")
    row = table["map"]
    assert "map" in topics.TOPICS and "map" not in topics.PREPARE and "map" not in topics.SHARED_STATE
    assert row["reads"] == {} and row["from"]["padspan_ha/maps_list"]["access"] == rule == "never"
    assert row["access"] == "each role" and row["side"] == "engine" and row["parameter"] == "id"
    assert table["movement"]["parameter"] == "device", "the row of movement names its parameter in the same form"
