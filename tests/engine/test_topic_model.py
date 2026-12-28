# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The topic `model`: the house model as the legacy read `padspan_ha/model_get` gave it (ws_model.py, topics.py).

Each case is new. The cases run a real frame loop, so the model store and the fabric store are the ones that the
engine's start makes on the engine's database, and the bridge's facts come as input frames.
"""
from __future__ import annotations

import json

import pytest

from padspan_engine import codec, topics
from padspan_engine.const import DATA_FABRIC, DATA_MODEL, DOMAIN
from padspan_engine.contract import frames, messages
from padspan_engine.contract.frames import Frame, Kind
from padspan_engine.receiver_beacons import RECEIVER_PIN_KIND
from padspan_engine.storage import db, stored
from padspan_engine.ws_model import model_get
from tests.engine.test_process_streams import TABLE, Loop, _run

SUBSCRIBE = messages.Subscribe(topic="model", client_class="desktop", role="member")


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _input(loop: Loop, kind: str, data: dict) -> None:
    loop.pieces.put(frames.encode(Frame(Kind.INPUT, 0, 0, codec.dumps({"kind": kind, "data": data}))))


def test_the_topic_holds_each_field_of_the_legacy_read_and_no_other(database, tmp_path) -> None:
    table = json.loads(TABLE.read_text(encoding="utf-8"))["topics"]["model"]

    async def steps(loop: Loop) -> None:
        await loop.init()
        engine = loop.process.engine
        state = topics.state(engine, "model", "member")
        assert list(state) == ["model"] and state == topics.state(engine, "model", "administrator")
        assert sorted(state["model"]) == sorted(table["streams"]["each role"]) and len(state["model"]) == 17
        assert state["model"] == model_get(engine)
        # A new house: the main floor, no area, no room, and no time of Home Assistant's start yet.
        model = state["model"]
        assert model["floors"] == [{"id": "main", "name": "Main Floor"}]
        assert (model["areas"], model["room_meta"], model["ha_started_at"]) == ([], {}, None)

    _run(tmp_path, database, steps)


def test_the_floors_and_the_areas_come_from_the_bridges_inputs_with_the_stores_heights(database, tmp_path) -> None:
    async def steps(loop: Loop) -> None:
        await loop.init()
        engine = loop.process.engine
        engine.floors.replace([{"floor_id": "upper", "name": "Upper", "level": 1}, {"floor_id": "main", "name": "Main", "level": 0}])
        engine.areas.replace([{"id": "office", "name": "Office", "floor_id": "upper"}, {"id": "attic", "name": "Attic"},
                              {"id": "hall", "name": "Hall", "floor_id": "main"}])
        store = engine.data[DOMAIN][DATA_MODEL]
        store.data["floors"] = [{"id": "upper", "name": "Stored name", "level": 2, "floor_to_floor_m": 2.6, "base_elevation_m": 2.9},
                                {"id": "gone", "name": "No such floor", "level": 5}]
        model = model_get(engine)
        # The registry gives the floors, their names and their order. The store's level and heights lie over them.
        assert model["floors"] == [{"id": "main", "name": "Main", "level": 0},
                                   {"id": "upper", "name": "Upper", "level": 2, "floor_to_floor_m": 2.6, "base_elevation_m": 2.9}]
        # The height of each floor that the store holds: a floor's own base, and the next storey stands on it.
        assert model["floor_elevations"] == {"upper": 2.9, "gone": 5.5}
        # The areas come by name, and an area with no floor says so with None.
        assert model["areas"] == [{"id": "attic", "name": "Attic", "floor_id": None}, {"id": "hall", "name": "Hall", "floor_id": "main"},
                                  {"id": "office", "name": "Office", "floor_id": "upper"}]

    _run(tmp_path, database, steps)


def test_a_receivers_own_pin_is_in_no_view_and_the_start_time_is_the_bridges(database, tmp_path) -> None:
    async def steps(loop: Loop) -> None:
        await loop.init()
        engine = loop.process.engine
        fabric = engine.data[DOMAIN][DATA_FABRIC]
        pins = {"ibeacon:example:1:2": {"x_m": 1.0, "y_m": 2.0, "floor_id": "main", "kind": "beacon", "label": "Example keys"},
                "ibeacon:example:9:9": {"x_m": 3.0, "y_m": 1.0, "floor_id": "main", "kind": RECEIVER_PIN_KIND}}
        fabric.beacon_positions_m = lambda: dict(pins)
        fabric.beacon_heights_m = lambda: {}
        assert set(model_get(engine)["beacon_positions_m"]) == {"ibeacon:example:1:2"}

        # The time when PadSpan came up in Home Assistant comes in the input `home`, and Init does not hold it.
        _input(loop, "home", {"started_at": "2026-12-01T10:00:00+00:00"})
        await loop.until(lambda: engine.home.get("started_at"))
        assert model_get(engine)["ha_started_at"] == "2026-12-01T10:00:00+00:00"
        # A later input `home` with another key keeps the time.
        _input(loop, "home", {"language": "nl"})
        await loop.until(lambda: engine.home.get("language") == "nl")
        assert engine.home["started_at"] == "2026-12-01T10:00:00+00:00"

    _run(tmp_path, database, steps)


def test_a_stream_gets_the_model_and_a_save_gives_a_delta_with_the_changed_field_alone(database, tmp_path) -> None:
    async def steps(loop: Loop) -> None:
        await loop.init()
        engine = loop.process.engine
        store = engine.data[DOMAIN][DATA_MODEL]
        loop.put(Kind.SUBSCRIBE, SUBSCRIBE, stream=4)
        first = (await loop.until(lambda: loop.sent(4)))[0]
        assert first[0] == "SNAPSHOT" and list(first[3]["entities"]) == ["model"]
        whole = first[3]["entities"]["model"]
        # A field with the value None is not in a snapshot: the time of the start is not there yet.
        assert "ha_started_at" not in whole and len(whole) == 16 and whole["room_meta"] == {}

        store.data.setdefault("room_meta", {})["Office"] = {"floor_id": "main", "color": "#336699"}
        delta = (await loop.until(lambda: len(loop.sent(4)) == 2 and loop.sent(4)))[1]
        assert delta[0] == "DELTA" and delta[3]["upserts"] == {"model": {"room_meta": {"Office": {"floor_id": "main", "color": "#336699"}}}}
        assert delta[3]["removals"] == []

        _input(loop, "home", {"started_at": "2026-12-01T10:00:00+00:00"})
        delta = (await loop.until(lambda: len(loop.sent(4)) == 3 and loop.sent(4)))[2]
        assert delta[3]["upserts"] == {"model": {"ha_started_at": "2026-12-01T10:00:00+00:00"}}

    _run(tmp_path, database, steps)
