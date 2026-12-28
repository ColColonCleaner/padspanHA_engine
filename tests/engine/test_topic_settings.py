# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The topic `settings`: the engine's settings as the legacy read `padspan_ha/settings_get` gave them (topics.py).

Each case is new. The cases run a real frame loop, so the settings store is the one that the engine's start makes on
the engine's database. The engine serves no command that saves a setting yet, so a case saves through the store.
"""
from __future__ import annotations

import json

import pytest

from padspan_engine import settings_store as ss, topics
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.contract import messages
from padspan_engine.contract.frames import Kind
from padspan_engine.presence_coordinator import PresenceCoordinator
from padspan_engine.storage import db, stored
from padspan_engine.storage.importer import belongs_to_the_bridge
from tests.engine.test_process_streams import TABLE, Loop, _run

ADMINISTRATOR = messages.Subscribe(topic="settings", client_class="desktop", role="administrator")
MEMBER = messages.Subscribe(topic="settings", client_class="desktop", role="member")
# Two made-up phone keys of 16 bytes, as text.
KEY_A, KEY_B = bytes(range(16)).hex(), bytes(range(16, 32)).hex()
PHONES = [{"name": "Example phone", "irk_hex": KEY_A, "via": "irk_capture"}, {"name": "Example tablet", "irk_hex": KEY_B}]
WITHOUT_KEYS = [{"name": "Example phone", "via": "irk_capture"}, {"name": "Example tablet"}]
# Each key that the legacy read took out of its answer, or gave empty or in another form, for each user
# (ws_common.py, _get_settings).
NEVER_IN_THE_LEGACY_ANSWER = (
    "flood_latches", "forensics_license_key", "license_home_token", "license_install_id", "license_refused_keys",
    "license_trial_had", "pro_invite", "report_locked_key", "server_offers", "tester_signup", "vacation_mode_pattern",
    "vacation_mode_pattern_prev", "zigbee_twins_told")


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def test_the_topic_holds_the_two_things_of_the_legacy_read_and_each_key_of_the_engines_store(database, tmp_path) -> None:
    table = json.loads(TABLE.read_text(encoding="utf-8"))["topics"]["settings"]

    async def steps(loop: Loop) -> None:
        await loop.init()
        engine = loop.process.engine
        store = engine.data[DOMAIN][DATA_SETTINGS]
        for role in ("administrator", "member"):
            state = topics.state(engine, "settings", role)
            assert sorted(state) == sorted(table["streams"][role]) == ["cpu_pinning_supported", "settings"]
            assert state["cpu_pinning_supported"] == {"value": PresenceCoordinator.cpu_pinning_supported()}
            # A new install: the store holds the engine's keys alone, and the stream holds each one with its value.
            assert set(state["settings"]) == set(store.data) >= set(ss.DEFAULT_SETTINGS)
            assert {key: value for key, value in state["settings"].items() if key != "irk_devices"} \
                == {key: value for key, value in store.data.items() if key != "irk_devices"}
        assert "settings" in topics.BY_ROLE and "settings" not in topics.NOT_YET and "settings" not in topics.PREPARE

    _run(tmp_path, database, steps)


def test_each_key_that_the_legacy_read_kept_from_each_user_belongs_to_the_bridge() -> None:
    assert [key for key in NEVER_IN_THE_LEGACY_ANSWER if not belongs_to_the_bridge(key)] == []
    assert not set(NEVER_IN_THE_LEGACY_ANSWER) & set(ss.DEFAULT_SETTINGS)
    assert [key for key in ss.DEFAULT_SETTINGS if belongs_to_the_bridge(key)] == []


def test_no_stream_holds_a_key_of_the_bridge_or_a_licence_key(database, tmp_path) -> None:
    async def steps(loop: Loop) -> None:
        await loop.init()
        engine = loop.process.engine
        store = engine.data[DOMAIN][DATA_SETTINGS]
        loop.put(Kind.SUBSCRIBE, ADMINISTRATOR, stream=4)
        loop.put(Kind.SUBSCRIBE, MEMBER, stream=5)
        await loop.until(lambda: loop.sent(4) and loop.sent(5))
        # A save with keys of the bridge stays in the store's memory until the next start. No stream may take them.
        await store.async_set(lights_panel_enabled=True, forensics_license_key="made-up key", license_home_token="made-up token",
                              some_licence_note="made-up", tester_signup={"name": "Example Tester"},
                              pro_invite={"token": "made-up invite"}, vacation_mode_pattern={"light.example": {}}, kalman_r=9.0)
        assert store.data["forensics_license_key"] == "made-up key" and store.data["tester_signup"]
        for number, role in ((4, "administrator"), (5, "member")):
            delta = (await loop.until(lambda: len(loop.sent(number)) == 2 and loop.sent(number)))[1]
            assert delta[0] == "DELTA" and delta[3]["upserts"] == {"settings": {"kalman_r": 9.0}} and delta[3]["removals"] == []
            state = topics.state(engine, "settings", role)["settings"]
            assert [key for key in state if belongs_to_the_bridge(key)] == [] and state["kalman_r"] == 9.0
            assert "made-up" not in json.dumps(state) and "Example Tester" not in json.dumps(state)

    _run(tmp_path, database, steps)


def test_an_administrator_gets_each_phones_key_and_a_member_gets_each_phone_without_it(database, tmp_path) -> None:
    async def steps(loop: Loop) -> None:
        await loop.init()
        engine = loop.process.engine
        store = engine.data[DOMAIN][DATA_SETTINGS]
        await store.async_set(irk_devices=[PHONES[0], "no record"])
        loop.put(Kind.SUBSCRIBE, ADMINISTRATOR, stream=4)
        loop.put(Kind.SUBSCRIBE, MEMBER, stream=5)
        await loop.until(lambda: loop.sent(4) and loop.sent(5))
        full, slim = loop.sent(4)[0], loop.sent(5)[0]
        assert full[0] == slim[0] == "SNAPSHOT" and sorted(slim[3]["entities"]) == ["cpu_pinning_supported", "settings"]
        # An administrator gets the stored list as it is. A member gets each record with no key, and no other item.
        assert full[3]["entities"]["settings"]["irk_devices"] == [PHONES[0], "no record"]
        assert slim[3]["entities"]["settings"]["irk_devices"] == [WITHOUT_KEYS[0]]
        assert KEY_A in json.dumps(full[3]) and KEY_A not in json.dumps(slim[3])
        without = {key: value for key, value in slim[3]["entities"]["settings"].items() if key != "irk_devices"}
        assert without == {key: value for key, value in full[3]["entities"]["settings"].items() if key != "irk_devices"}
        # The store's own list keeps each key: the member's form is a copy.
        assert store.data["irk_devices"][0]["irk_hex"] == KEY_A

        await store.async_set(irk_devices=PHONES)
        full = (await loop.until(lambda: len(loop.sent(4)) == 2 and loop.sent(4)))[1]
        slim = (await loop.until(lambda: len(loop.sent(5)) == 2 and loop.sent(5)))[1]
        assert full[3]["upserts"] == {"settings": {"irk_devices": PHONES}}
        assert slim[3]["upserts"] == {"settings": {"irk_devices": WITHOUT_KEYS}}
        assert KEY_B not in json.dumps([frame[3] for frame in loop.sent(5)])

    _run(tmp_path, database, steps)


def test_a_save_gives_a_delta_with_the_changed_key_alone_and_a_key_with_no_value_is_in_no_snapshot(database, tmp_path) -> None:
    async def steps(loop: Loop) -> None:
        await loop.init()
        engine = loop.process.engine
        store = engine.data[DOMAIN][DATA_SETTINGS]
        await store.async_set(locate_self_key=None)
        loop.put(Kind.SUBSCRIBE, MEMBER, stream=4)
        first = (await loop.until(lambda: loop.sent(4)))[0]
        whole = first[3]["entities"]["settings"]
        # A field with the value None is not in a snapshot, as for each topic.
        with_no_value = {key for key, value in store.data.items() if value is None}
        assert "locate_self_key" in with_no_value and set(whole) == set(store.data) - with_no_value
        assert first[3]["entities"]["cpu_pinning_supported"] == {"value": PresenceCoordinator.cpu_pinning_supported()}

        await store.async_set(kalman_q=4.5, hidden_map_ids=["map-1"])
        delta = (await loop.until(lambda: len(loop.sent(4)) == 2 and loop.sent(4)))[1]
        assert delta[0] == "DELTA" and delta[3]["upserts"] == {"settings": {"kalman_q": 4.5, "hidden_map_ids": ["map-1"]}}
        assert delta[3]["removals"] == []
        await store.async_set(locate_self_key="ble:02:00:00:5A:5A:41")
        delta = (await loop.until(lambda: len(loop.sent(4)) == 3 and loop.sent(4)))[2]
        assert delta[3]["upserts"] == {"settings": {"locate_self_key": "ble:02:00:00:5A:5A:41"}}

    _run(tmp_path, database, steps)
