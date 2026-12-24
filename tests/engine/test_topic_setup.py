# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The topic `setup`: the phones that PadSpan follows as a person's and the accuracy tips, with a content for each
role (topics.py).

Each case is new. The legacy read `setup_phones` answered each user. The legacy read `setup_tips` answered each
user too, and its handler gave the tips to an administrator alone. The topic's member stream holds the phones
alone. The cases run a real frame loop with the stores that the engine's start makes. The legacy cases of the tips
rule itself are in tests/engine/test_setup_checks.py.
"""
from __future__ import annotations

import json

import pytest

from padspan_engine import fabric_truth, ha_views, setup_checks, topics
from padspan_engine.const import DATA_FABRIC, DATA_MAPS, DATA_MODEL, DATA_SETTINGS, DOMAIN
from padspan_engine.contract import messages
from padspan_engine.contract.frames import Kind
from padspan_engine.storage import db, stored
from tests.engine.test_process_streams import TABLE, Loop, _run

UUID = "6a1b2c3d-0000-4000-8000-123456789abc"
PHONE = f"IBEACON:{UUID.upper()}:100:40004"
ADMINISTRATOR = messages.Subscribe(topic="setup", client_class="desktop", role="administrator")
MEMBER = messages.Subscribe(topic="setup", client_class="desktop", role="member")
THREE_TIPS = ["floor_heights", "receiver_heights", "scale"]


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


@pytest.fixture
def no_scale(monkeypatch):
    """A house model with no real-world scale, so the tip `scale` applies to a home with a floor plan."""
    monkeypatch.setattr(fabric_truth, "metre_gauge", lambda store: None)


async def _house(loop: Loop):
    """A started engine with two floors of no height, two receivers at one height, one floor plan, and one phone
    that the Companion app sends and that a person follows."""
    await loop.init()
    engine = loop.process.engine
    held = engine.data[DOMAIN]
    held[DATA_MODEL].data["floors"] = [{"id": "main"}, {"id": "up"}]
    held[DATA_FABRIC].data["scanner_positions_m"] = {"a": {"z_m": 2.4}, "b": {"z_m": 2.4}}
    held[DATA_MAPS].data["maps"] = [{"id": "m1"}]
    await held[DATA_SETTINGS].async_set(followed_addrs=[PHONE])
    ha_views.apply_input(engine, "entity_states", {"states": [
        {"entity_id": "sensor.example_phone_ble_transmitter", "state": f"{UUID}-100-40004",
         "attributes": {"friendly_name": "Example phone BLE Transmitter"}},
        {"entity_id": "sensor.example_phone_battery", "state": "80", "attributes": {}}]})
    return engine


def _fields(payload: dict) -> dict:
    assert list(payload["entities"]) == ["setup"]
    return payload["entities"]["setup"]


def test_an_administrator_gets_the_phones_and_the_tips_and_a_member_gets_the_phones_alone(database, tmp_path, no_scale) -> None:
    table = json.loads(TABLE.read_text(encoding="utf-8"))["topics"]["setup"]["streams"]

    async def steps(loop: Loop) -> None:
        engine = await _house(loop)
        loop.put(Kind.SUBSCRIBE, ADMINISTRATOR, stream=1)
        whole = _fields((await loop.until(lambda: loop.sent(1)))[0][3])
        assert whole == {"tips": THREE_TIPS, "phones": [{"name": PHONE, "how": "app"}]}
        # The whole state is what the two legacy reads gave an administrator. No plan is out of shape, so the read of
        # the tips gave no `plan_shape`, and the entity holds none.
        assert whole == {**setup_checks.setup_tips_get(engine), **(await setup_checks.setup_phones_get(engine))}
        assert set(whole) <= set(table["administrator"])

        loop.put(Kind.SUBSCRIBE, MEMBER, stream=2)
        member = _fields((await loop.until(lambda: loop.sent(2)))[0][3])
        assert member == {"phones": [{"name": PHONE, "how": "app"}]} and sorted(member) == sorted(table["member"])

    _run(tmp_path, database, steps)


def test_a_plan_out_of_shape_comes_with_its_tip_and_a_hidden_tip_leaves_at_the_next_state(database, tmp_path, no_scale) -> None:
    table = json.loads(TABLE.read_text(encoding="utf-8"))["topics"]["setup"]["streams"]

    async def steps(loop: Loop) -> None:
        engine = await _house(loop)
        held = engine.data[DOMAIN]
        # A nearly square picture that is placed 4.0m by 5.7m, with a receiver on it.
        held[DATA_MAPS].data["maps"] = [{"id": "study", "name": "Study", "image": {"width": 975, "height": 945},
                                         "receivers": [{"id": "r"}], "room_bounds": {}}]
        held[DATA_MODEL].data["map_transforms"] = {"study": {"scale_x_m": 4.0146, "scale_y_m": 5.6793}}
        loop.put(Kind.SUBSCRIBE, ADMINISTRATOR, stream=1)
        loop.put(Kind.SUBSCRIBE, MEMBER, stream=2)
        whole = _fields((await loop.until(lambda: loop.sent(1)))[0][3])
        assert whole["tips"] == [*THREE_TIPS, "plan_shape"] and whole["plan_shape"] == [{"id": "study", "name": "Study", "off": -31}]
        assert sorted(whole) == sorted(table["administrator"])
        await loop.until(lambda: loop.sent(2))

        # The administrator hides each tip. The streams keep their state until the engine makes the next one, which
        # the process does after each poll of the solver. The member's stream has no change, so it gets no frame.
        await held[DATA_SETTINGS].async_set(accuracy_tips_hidden=["all"])
        first = topics.state(engine, "setup", "administrator")
        assert first is topics.state(engine, "setup", "administrator") and first["setup"]["tips"] != []
        await loop.process._prepare_open_topics()
        delta = (await loop.until(lambda: len(loop.sent(1)) == 2 and loop.sent(1)))[1]
        assert delta[0] == "DELTA" and delta[3]["upserts"] == {"setup": {"tips": [], "plan_shape": None}}
        assert len(loop.sent(2)) == 1

    _run(tmp_path, database, steps)


def test_the_engine_makes_the_state_only_while_a_stream_is_open(database, tmp_path, no_scale) -> None:
    async def steps(loop: Loop) -> None:
        engine = await _house(loop)
        held = engine.data[DOMAIN]
        assert topics.state(engine, "setup", "administrator") == {} and topics._SETUP_WHOLE not in held
        loop.put(Kind.SUBSCRIBE, MEMBER, stream=2)
        await loop.until(lambda: loop.sent(2))
        assert topics._SETUP_WHOLE in held
        loop.put(Kind.UNSUBSCRIBE, stream=2)
        await loop.until(lambda: 2 not in loop.process.streams)
        assert topics._SETUP_WHOLE not in held and topics._SETUP_ENTITIES not in held
        await loop.process._prepare_open_topics()
        assert topics._SETUP_WHOLE not in held

    _run(tmp_path, database, steps)
