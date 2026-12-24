# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The topic `status`: the holder of the config entry's values, the saved room list and the health times, as one
entity for each role (topics.py, coordinator.py).

Each case is new. The legacy read `status` gave each user the holder's ten fields as the one item of `entries`, and
the panel repeated it at each poll. The cases run a real frame loop with the stores that the engine's start makes.
"""
from __future__ import annotations

import json

import pytest

from padspan_engine import topics
from padspan_engine.const import DATA_COORDINATOR, DOMAIN
from padspan_engine.contract import messages
from padspan_engine.contract.frames import Kind
from padspan_engine.coordinator import status_get
from padspan_engine.storage import db, stored
from tests.engine.test_process_streams import TABLE, Loop, _run

MEMBER = messages.Subscribe(topic="status", client_class="desktop", role="member")
ADMINISTRATOR = messages.Subscribe(topic="status", client_class="desktop", role="administrator")
TAG = "ble:02:00:00:5A:5A:73"


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _entry(payload: dict) -> dict:
    assert list(payload["entities"]) == ["entry"]
    return payload["entities"]["entry"]


def test_each_role_gets_the_holders_fields_as_the_legacy_read_gave_its_one_entry(database, tmp_path) -> None:
    table = json.loads(TABLE.read_text(encoding="utf-8"))["topics"]["status"]

    async def steps(loop: Loop) -> None:
        await loop.init()
        engine = loop.process.engine
        loop.put(Kind.SUBSCRIBE, MEMBER, stream=1)
        loop.put(Kind.SUBSCRIBE, ADMINISTRATOR, stream=2)
        member = _entry((await loop.until(lambda: loop.sent(1)))[0][3])
        whole = _entry((await loop.until(lambda: loop.sent(2)))[0][3])
        assert member == whole, "the topic table gives each role the same content"
        # The one item of the legacy read's `entries`. A field with no value, such as `last_error`, is in no entity.
        (legacy,) = status_get(engine)["entries"]
        assert whole == {name: value for name, value in legacy.items() if value is not None}
        assert whole["status"] == "local_only" and whole["scan_interval"] == 30 and "last_error" not in whole
        assert table["streams"]["each role"] == ["entries"] and table["access"] == "each role"

    _run(tmp_path, database, steps)


def test_a_new_value_of_the_config_entry_and_a_change_of_the_saved_room_list_each_give_a_delta(database, tmp_path) -> None:
    async def steps(loop: Loop) -> None:
        await loop.init()
        engine = loop.process.engine
        loop.put(Kind.SUBSCRIBE, MEMBER, stream=1)
        await loop.until(lambda: loop.sent(1))
        # The bridge sends the config entry's values. The stream's next window holds the fields that changed alone.
        loop.put(Kind.INPUT, messages.Input(kind="bridge_settings", data={"scan_interval": 45, "enable_cloud": True}))
        delta = (await loop.until(lambda: len(loop.sent(1)) == 2 and loop.sent(1)))[1]
        assert delta[0] == "DELTA" and delta[3]["upserts"] == {"entry": {"scan_interval": 45, "cloud_enabled": True}}
        # A rule of the engine changes the saved room list.
        engine.data[DOMAIN][DATA_COORDINATOR].room_tag_map = {"Kitchen": [TAG]}
        delta = (await loop.until(lambda: len(loop.sent(1)) == 3 and loop.sent(1)))[2]
        assert delta[3]["upserts"] == {"entry": {"room_tag_map": {"Kitchen": [TAG]}}}

    _run(tmp_path, database, steps)


def test_with_no_holder_the_topic_is_empty(database, tmp_path) -> None:
    async def steps(loop: Loop) -> None:
        await loop.init()
        engine = loop.process.engine
        engine.data[DOMAIN].pop(DATA_COORDINATOR)
        assert topics.state(engine, "status", "member") == {}

    _run(tmp_path, database, steps)
