# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The guest stays run in the engine with the engine's own bus, request to the bridge, clock and database
(guest_tags.py).

The cases that came from the legacy suite, in test_guest_tags.py, replace the notice and the bus with stand-ins.
These cases run `async_poll` with a real Engine, so each place where the legacy module touched Home Assistant has a
proof in its engine form.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from padspan_engine import clock
from padspan_engine import guest_tags as G
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.storage import db
from padspan_engine.storage.stored import Store

# 2026-07-01 21:30:00 UTC. In Berlin that is 23:30, and in UTC it is 21:30.
T0 = 1_782_941_400.0
HERE = {"ble:tag": {"room": "Kitchen", "age_s": 1}}


@pytest.fixture
def engine(tmp_path, monkeypatch):
    monkeypatch.setattr(clock, "DEFAULT_TIME_ZONE", clock.UTC)
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    engine = Engine(database=connection, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {DATA_SETTINGS: SimpleNamespace(data={"guest_tags_enabled": True, "telemetry_enabled": True})}
    yield engine
    connection.close()


def _answers(engine: Engine, went: bool) -> None:
    engine.bridge.handler = lambda _type, _data: messages.Result(ok=True, result=went)


async def _stay(engine: Engine, **opts) -> tuple[G.GuestStore, dict]:
    store = await G.async_get_store(engine)
    store.mark("ps_1", "Guest tag 1", ["ble:tag"], "ibeacon", T0)
    return store, store.start("ps_1", "Example Guest", T0, None, {"notify_arrive": True, "notify_leave": True, **opts})


def test_the_time_of_the_cases_is_what_the_comment_says() -> None:
    assert clock.utc_from_timestamp(T0).isoformat() == "2026-07-01T21:30:00+00:00"


def test_a_stays_changes_go_to_the_engines_bus_and_its_notices_to_the_bridge(engine) -> None:
    async def run() -> dict:
        _answers(engine, went=True)
        store, stay = await _stay(engine, notify_target="notify.example_phone")
        await G.async_poll(engine, HERE, {"ble:tag"}, T0 + 10)       # the first poll: here, and no arrival yet
        await G.async_poll(engine, HERE, set(), T0 + 20)             # left
        await G.async_poll(engine, HERE, {"ble:tag"}, T0 + 30)       # back
        return store.sessions()[stay["id"]]

    stay = asyncio.run(run())
    events = engine.bus.take()
    assert [e.type for e in events] == ["padspan_ha_guest", "padspan_ha_guest"]
    assert events[0].data == {"type": "left", "session": stay["id"], "guest": "Example Guest", "tag": "Guest tag 1", "room": "Kitchen"}
    assert events[1].data["type"] == "arrived" and events[1].data["room"] == "Kitchen"
    asked = [(r.type, r.data) for r in engine.bridge.asked]
    assert asked == [
        ("guest_notify", {"session": stay["id"], "target": "notify.example_phone", "title": "PadSpan: Example Guest left",
                          "message": "Example Guest's tag (Guest tag 1) is no longer heard; last in the Kitchen."
                                     " If the tag's battery is low this can look the same as leaving."}),
        ("guest_notify", {"session": stay["id"], "target": "notify.example_phone", "title": "PadSpan: Example Guest arrived",
                          "message": "Example Guest (Guest tag 1) arrived, in the Kitchen."}),
    ]
    assert stay["summary"]["notices"] == 2 and engine.counts.get("guest_notice_sent") == 2
    assert engine.data[DOMAIN][G.DATA_GUESTS_REV] >= 2, "a change of the guests' data was not counted"
    assert engine.bus.refused == {}, "the guest event is no type of the contract's BUS_EVENTS"


def test_a_notice_that_the_bridge_could_not_send_is_counted_as_failed_and_the_stay_goes_on(engine) -> None:
    async def run() -> dict:
        _answers(engine, went=False)
        store, stay = await _stay(engine)
        await G.async_poll(engine, HERE, {"ble:tag"}, T0 + 10)
        await G.async_poll(engine, HERE, set(), T0 + 20)
        engine.bridge.handler = lambda _type, _data: messages.Result(ok=False, error="no such notify service")
        await G.async_poll(engine, HERE, {"ble:tag"}, T0 + 30)
        return store.sessions()[stay["id"]]

    stay = asyncio.run(run())
    assert stay["summary"].get("notices", 0) == 0 and engine.counts.get("guest_notice_failed") == 2
    assert [r.data["target"] for r in engine.bridge.asked] == ["", ""], "a stay with no target asks for a notification in Home Assistant"
    assert stay["summary"]["departures"] == 1 and stay["live"]["present"] is True


def test_quiet_hours_follow_the_homes_local_time(engine) -> None:
    async def run(zone: str) -> int:
        clock.set_time_zone(zone)
        _answers(engine, went=True)
        engine.bridge.asked.clear()
        engine.data[DOMAIN].pop(G.DATA_GUESTS, None)
        store, _stay_ = await _stay(engine, quiet="22:00-07:00")
        await G.async_poll(engine, HERE, {"ble:tag"}, T0 + 10)
        await G.async_poll(engine, HERE, set(), T0 + 20)
        store.end(_stay_["id"], T0 + 25)
        return len(engine.bridge.asked)

    # 23:30 in Berlin is inside the quiet hours: the leaving gives no notice. 21:30 in UTC is outside them.
    assert asyncio.run(run("Europe/Berlin")) == 0 and engine.counts.get("guest_quiet_held") == 1
    assert asyncio.run(run("UTC")) == 1


def test_the_guests_data_is_in_the_engines_database_and_a_new_store_reads_it(engine) -> None:
    async def run() -> tuple[dict, dict, dict]:
        store, stay = await _stay(engine)
        await store.async_save_now()
        saved = await Store(engine.database, G.STORE_KEY).async_load()
        engine.data[DOMAIN].pop(G.DATA_GUESTS)
        again = await G.async_get_store(engine)
        return stay, saved, again.sessions()

    stay, saved, sessions = asyncio.run(run())
    assert saved["sessions"][stay["id"]]["name"] == "Example Guest" and list(saved["tags"]) == ["ps_1"]
    assert sessions[stay["id"]]["pid"] == "ps_1"
    attributes = G.tracker_attributes(engine, {"padspan_id": "ps_1"})
    assert attributes["guest_name"] == "Example Guest" and attributes["guest_since"] == "2026-07-01T21:30:00+00:00"
