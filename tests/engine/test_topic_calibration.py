# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The topic `calibration`: the calibration model's figures, the held-out result, the radio model and the counts of
the automatic points, with no calibration point in a stream (topics.py).

Each case is new. The legacy read `calibration_get` gave each role the same reply, with each calibration point in
it. The topic holds each field of that reply but `points`, and `points_revision` in their place: a client reads the
points in pages with the command `calibration_points`. The cases run a real frame loop with the stores that the
engine's start makes.
"""
from __future__ import annotations

import json

import pytest

from padspan_engine import commands, topics
from padspan_engine.const import DATA_CALIBRATION, DOMAIN
from padspan_engine.contract import messages
from padspan_engine.contract.frames import Kind
from padspan_engine.storage import db, stored
from padspan_engine.ws_calibration import calibration_get
from tests.engine.test_process_streams import TABLE, Loop, _run

MEMBER = messages.Subscribe(topic="calibration", client_class="desktop", role="member")
ADMINISTRATOR = messages.Subscribe(topic="calibration", client_class="desktop", role="administrator")
RECEIVER = "02:00:00:5A:5A:61"


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _point(pid: str) -> dict:
    return {"id": pid, "map_id": "m1", "room": "Kitchen", "x_m": 1.0, "y_m": 2.0,
            "scanner_readings": [{"source": RECEIVER, "name": "Kitchen proxy", "rssi_samples": [-60.0], "rssi_mean": -60.0}]}


async def _house(loop: Loop):
    """A started engine with three calibration points and a model's figures."""
    await loop.init()
    engine = loop.process.engine
    cal = engine.data[DOMAIN][DATA_CALIBRATION]
    cal.data["points"] = [_point("a"), _point("b"), _point("c")]
    cal.data["model"] = {"points": 3, "loo_median_m": 1.2}
    return engine, cal


def _fields(payload: dict) -> dict:
    assert list(payload["entities"]) == ["calibration"]
    return payload["entities"]["calibration"]


def test_each_role_gets_the_reads_fields_with_a_revision_in_place_of_the_points(database, tmp_path) -> None:
    table = json.loads(TABLE.read_text(encoding="utf-8"))["topics"]["calibration"]

    async def steps(loop: Loop) -> None:
        engine, cal = await _house(loop)
        loop.put(Kind.SUBSCRIBE, MEMBER, stream=1)
        loop.put(Kind.SUBSCRIBE, ADMINISTRATOR, stream=2)
        member = _fields((await loop.until(lambda: loop.sent(1)))[0][3])
        whole = _fields((await loop.until(lambda: loop.sent(2)))[0][3])
        assert member == whole, "the topic table gives each role the same content"
        # The legacy read's reply with no point, and the store's revision. A field with no value is in no entity.
        read = await calibration_get(engine)
        assert whole == {**{k: v for k, v in read.items() if k != "points" and v is not None}, "points_revision": cal.points_revision}
        assert whole["model"] == {"points": 3, "loo_median_m": 1.2} and whole["auto_points"] == {"beacons": 0, "points": 0}
        # The table's fields of a stream, and the one field that the engine adds for the paged command.
        assert set(whole) - set(table["streams"]["each role"]) == {"points_revision"}
        assert "points" not in table["streams"]["each role"]
        assert table["by a command"]["padspan_ha/calibration_get"]["fields"] == ["points"]
        # No frame of a stream holds a calibration point. The points come by the paged command.
        assert all("scanner_readings" not in json.dumps(frame[3]) for frame in loop.sent())
        page = (await commands.run(engine, "padspan_ha/calibration_points", {})).result
        assert [p["id"] for p in page["points"]] == ["a", "b", "c"] and page["revision"] == whole["points_revision"]

    _run(tmp_path, database, steps)


def test_a_change_of_the_points_changes_the_revision_at_the_engines_next_state(database, tmp_path) -> None:
    async def steps(loop: Loop) -> None:
        engine, cal = await _house(loop)
        loop.put(Kind.SUBSCRIBE, MEMBER, stream=1)
        before = _fields((await loop.until(lambda: loop.sent(1)))[0][3])["points_revision"]
        first = topics.state(engine, "calibration", "member")
        assert first is topics.state(engine, "calibration", "member")

        # A new point. The stream keeps its state until the engine makes the next one, which the process does after
        # each poll of the solver. The delta holds the revision alone: the model and the counts did not change.
        cal.data["points"].append(_point("d"))
        cal.rf_points_changed()
        assert topics.state(engine, "calibration", "member") is first
        await loop.process._prepare_open_topics()
        delta = (await loop.until(lambda: len(loop.sent(1)) == 2 and loop.sent(1)))[1]
        assert delta[0] == "DELTA" and delta[3]["upserts"] == {"calibration": {"points_revision": before + 1}}

    _run(tmp_path, database, steps)


def test_the_engine_makes_the_state_only_while_a_stream_is_open(database, tmp_path) -> None:
    async def steps(loop: Loop) -> None:
        engine, _cal = await _house(loop)
        held = engine.data[DOMAIN]
        assert topics.state(engine, "calibration", "member") == {} and topics._CALIBRATION_STATE not in held
        loop.put(Kind.SUBSCRIBE, MEMBER, stream=1)
        await loop.until(lambda: loop.sent(1))
        assert topics._CALIBRATION_STATE in held
        loop.put(Kind.UNSUBSCRIBE, stream=1)
        await loop.until(lambda: 1 not in loop.process.streams)
        assert topics._CALIBRATION_STATE not in held
        await loop.process._prepare_open_topics()
        assert topics._CALIBRATION_STATE not in held

    _run(tmp_path, database, steps)
