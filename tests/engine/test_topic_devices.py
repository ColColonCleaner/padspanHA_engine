# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The topic `devices`: the screen's copy of the live snapshot as a stream (topics.py, process.py).

The legacy read `padspan_ha/live_snapshot` gave one object, `snapshot`, to each screen that asked every 5s. The topic
gives the same content as entities. A client makes the legacy object again from them, and the first cases hold that
to exact equality. The other cases run a real frame loop: the engine makes the topic's state for the first stream,
after each poll of the solver while a stream is open, and never with no stream.
"""
from __future__ import annotations

import asyncio
import time

import pytest

from padspan_engine import codec, streams, topics
from padspan_engine import snapshot_builder as SB
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract import frames, messages
from padspan_engine.contract.frames import Frame, Kind
from padspan_engine.storage import db, stored
from tests.engine.test_process_streams import SCALE, Loop, _run

PHONE = "02:00:00:5A:5A:71"
RECEIVER = "02:00:00:5A:5A:F1"
SUBSCRIBE = messages.Subscribe(topic="devices", client_class="desktop", role="member")


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _copy() -> dict:
    """A screen's copy with what makes the shape hard: a null field at each depth, two devices with one key, a
    number that is no whole number, a true and a 1, and a part beside the list."""
    return {
        "objects": {
            "list": [
                {"key": "ble:02:00:00:5A:5A:71", "room": "Office", "age_s": 1, "x_m": 2.5, "identified": True, "name": None,
                 "device": {"model": None, "maker": "Example"}},
                {"key": "ibeacon:example", "room": "", "age_s": 1.0, "all_addresses": ["02:00:00:5A:5A:72", None]},
                {"key": "ble:02:00:00:5A:5A:71", "room": "Hall", "age_s": 40},
            ],
            "summary": {"total": 3, "unidentified": 1},
            "receiver_beacons": [],
            "truncated": None,
        },
        "ble": {"radios": [{"source": RECEIVER, "name": None}]},
        "room_tag_map": {"Office": ["ble:02:00:00:5A:5A:71"]},
        "suspended": False,
        "generated_at": None,
    }


def _with_no_null_field(snap: dict) -> dict:
    """The legacy object as a client holds it: a stream carries no field with the value null (streams.py). That
    holds for a field of an entity. A null inside a field's value stays."""
    objects = snap["objects"]
    return {
        **{name: value for name, value in snap.items() if name != "objects" and value is not None},
        "objects": {**{name: value for name, value in objects.items() if name != "list" and value is not None},
                    "list": [{name: value for name, value in device.items() if value is not None} for device in objects["list"]]},
    }


def test_a_client_makes_the_legacy_snapshot_object_from_the_entities() -> None:
    snap = _copy()
    entities = topics.devices_entities(snap)
    assert list(entities) == ["device:ble:02:00:00:5A:5A:71", "device:ibeacon:example", "device:ble:02:00:00:5A:5A:71#2",
                              "objects", "snapshot"]
    assert entities["objects"]["order"] == list(entities)[:3] and "list" not in entities["objects"]
    assert "objects" not in entities["snapshot"]
    # Through a real stream, as a client gets it: encoded, with no null field, and decoded again.
    stream = streams.Stream("devices", "desktop", "member", epoch=1)
    stream.begin(entities)
    made = topics.snapshot_of(codec.loads(stream.snapshot().payload)["entities"])
    expected = _with_no_null_field(snap)
    assert streams.same(made, expected), "the object from the entities is not the legacy object"
    assert made["objects"]["list"][0]["device"] == {"model": None, "maker": "Example"}, "a null inside a value left"
    # The comparison is strict by type: a 1 for a true, or a 1 for a 1.0, is another object.
    wrong = _with_no_null_field(snap)
    wrong["objects"]["list"][1]["age_s"] = 1
    assert not streams.same(made, wrong)


def test_a_change_of_one_device_is_a_delta_with_that_devices_changed_field_alone() -> None:
    snap = _copy()
    stream = streams.Stream("devices", "desktop", "member", epoch=1)
    stream.begin(topics.devices_entities(snap))
    later = _copy()
    later["objects"]["list"][0]["room"] = "Den"
    del later["objects"]["list"][2]
    stream.offer(topics.devices_entities(later))
    delta = codec.loads(stream.flush(1.0).payload)
    assert delta["upserts"] == {"device:ble:02:00:00:5A:5A:71": {"room": "Den"},
                                "objects": {"order": ["device:ble:02:00:00:5A:5A:71", "device:ibeacon:example"]}}
    assert delta["removals"] == ["device:ble:02:00:00:5A:5A:71#2"]


def test_each_log_of_the_held_lists_reaches_a_client_and_a_change_of_one_is_a_delta_of_its_entity_alone() -> None:
    """A big crowd holds old devices and old advertisements back from the snapshot. The build writes what joined
    and left each held list into `objects.summary.held_log` and `ble.held_log`, and a screen asks for a held list
    again when its log shows a gap. So each log must reach a client through the topic."""
    def copy_with(devices: dict, adverts: dict) -> dict:
        snap = _copy()
        snap["objects"]["summary"]["held_log"] = devices
        snap["ble"]["held_log"] = adverts
        return snap

    dom: dict = {}
    key, advert = "ble:02:00:00:5A:5A:73", f"02:00:00:5A:5A:74|{RECEIVER}"
    SB._held_log(dom, "devices", 1000.0, {}, set(), None)
    SB._held_log(dom, "adverts", 1000.0, {}, set(), None)
    devices = SB._held_log(dom, "devices", 1002.0, {key: 990.0}, set(), 990.0)
    adverts = SB._held_log(dom, "adverts", 1002.0, {advert: 991.0}, set(), 991.0)
    assert devices["events"] == [[key, 1]] and adverts["events"] == [[advert, 1]]

    entities = topics.devices_entities(copy_with(devices, adverts))
    assert entities["objects"]["summary"]["held_log"] == devices
    assert entities["snapshot"]["ble"]["held_log"] == adverts
    stream = streams.Stream("devices", "desktop", "member", epoch=1)
    stream.begin(entities)
    made = topics.snapshot_of(codec.loads(stream.snapshot().payload)["entities"])
    assert made["objects"]["summary"]["held_log"] == devices and made["ble"]["held_log"] == adverts

    # The held device leaves: the next log has a second event, and the delta carries the entity `objects` alone.
    later = SB._held_log(dom, "devices", 1004.0, {}, set(), None)
    assert later["seq"] == 2 and later["events"] == [[key, 1], [key, 0]]
    stream.offer(topics.devices_entities(copy_with(later, adverts)))
    delta = codec.loads(stream.flush(1.0).payload)
    assert list(delta["upserts"]) == ["objects"] and delta["removals"] == []
    assert delta["upserts"]["objects"]["summary"]["held_log"] == later


async def test_the_state_is_the_same_object_until_the_engine_makes_the_next_copy(database, tmp_path) -> None:
    engine = Engine(database=database, data_dir=tmp_path / "data")
    engine.data[DOMAIN] = {}
    assert topics.state(engine, "devices", "member") == {}, "a state with no copy made"
    engine.data[DOMAIN][SB.SCREEN_COPY] = _copy()
    first = topics.state(engine, "devices", "member")
    assert first is topics.state(engine, "devices", "administrator") and set(first) >= {"objects", "snapshot"}
    engine.data[DOMAIN][SB.SCREEN_COPY] = _copy()
    second = topics.state(engine, "devices", "member")
    assert second is not first and second == first
    topics.RELEASE["devices"](engine)
    assert topics.state(engine, "devices", "member") == {} and SB.SCREEN_COPY not in engine.data[DOMAIN]


def _raw(loop: Loop, kind: int, payload: dict) -> None:
    loop.pieces.put(frames.encode(Frame(kind, 0, 0, codec.dumps(payload))))


def _batch(loop: Loop, rssi: int, now: float) -> None:
    _raw(loop, Kind.BATCH, {"now": now, "wall": 1_790_000_000.0 + now, "records": [
        [messages.PATH_CALLBACK, PHONE, RECEIVER, rssi, now - 0.5,
         {"name": "", "manufacturer_data": {"65535": "0102"}, "service_data": {}, "service_uuids": [], "connectable": False}]]})


def _deltas(loop: Loop, stream: int) -> list[dict]:
    return [payload for kind, _s, _q, payload in loop.sent(stream) if kind == "DELTA"]


def test_the_engine_makes_the_state_for_a_stream_and_after_each_poll_and_never_with_no_stream(database, tmp_path, monkeypatch) -> None:
    async def steps(loop: Loop) -> None:
        await loop.init()
        engine, process = loop.process.engine, loop.process
        held = engine.data[DOMAIN]
        await held[DATA_SETTINGS].async_set(presence_poll_interval_s=1)
        _raw(loop, Kind.INPUT, {"kind": "receivers", "data": {"receivers": [], "callbacks": True, "per_address": False}})
        _batch(loop, -60, 100.0)
        await loop.until(lambda: process.polls["done"] >= 2)
        # With no stream, the engine made no copy, as the legacy read ran only for a screen that asked.
        assert SB.SCREEN_COPY not in held

        loop.put(Kind.SUBSCRIBE, SUBSCRIBE, stream=3)
        first = (await loop.until(lambda: loop.sent(3)))[0]
        assert first[0] == "SNAPSHOT" and first[2] == 0 and process._preparing == {}
        entities = first[3]["entities"]
        devices = [key for key in entities if key.startswith(topics.DEVICE)]
        assert len(devices) == 1 and entities["objects"]["order"] == devices
        snapshot = topics.snapshot_of(entities)
        assert streams.same(snapshot, _with_no_null_field(held[SB.SCREEN_COPY])), "the snapshot is not the engine's copy"
        assert PHONE.lower() in str(snapshot["objects"]["list"][0]["key"]).lower()

        # A later poll makes the next copy, and the stream sends one delta for it. Between two polls, each window
        # sees the same state object and sends nothing.
        polls = process.polls["done"]
        offers: list[int] = []
        offer = process.streams[3].offer
        monkeypatch.setattr(process.streams[3], "offer", lambda state: (offers.append(1), offer(state))[1])
        _batch(loop, -70, 103.0)
        await loop.until(lambda: process.polls["done"] >= polls + 2 and _deltas(loop, 3))
        assert len(_deltas(loop, 3)) <= process.polls["done"] - polls, "a window with no new copy sent a delta"
        # About 40 windows end in the time of one poll. The stream takes a state once for each copy, not once for
        # each window, so a large house costs no encoding between two polls.
        assert 1 <= len(offers) <= process.polls["done"] - polls + 1, f"the stream took a state {len(offers)} times"
        # Each poll makes a copy with new content, and the stream takes it at the end of its next window. So the
        # stream's state is the last copy within one window after a poll, and the wait covers that window.
        await loop.until(lambda: streams.same(topics.snapshot_of(process.streams[3].state),
                                              _with_no_null_field(held[SB.SCREEN_COPY])))

        # A second stream of the open topic takes the state as it is, with no new copy.
        copy_before = held[SB.SCREEN_COPY]
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="devices", client_class="wall", role="administrator"), stream=4)
        await loop.until(lambda: loop.sent(4))
        assert loop.sent(4)[0][0] == "SNAPSHOT" and held.get(SB.SCREEN_COPY) is not None
        assert held[SB.SCREEN_COPY] is copy_before or process.polls["done"] > polls + 2

        # The topic's last stream closes: the engine drops the copy and makes none at the next polls.
        loop.put(Kind.UNSUBSCRIBE, stream=3)
        await loop.until(lambda: 3 not in process.streams)
        assert SB.SCREEN_COPY in held, "the copy left while a stream of the topic was open"
        loop.put(Kind.UNSUBSCRIBE, stream=4)
        await loop.until(lambda: 4 not in process.streams)
        assert SB.SCREEN_COPY not in held and process._took == {}
        polls = process.polls["done"]
        await loop.until(lambda: process.polls["done"] >= polls + 2)
        assert SB.SCREEN_COPY not in held

    loop = _run(tmp_path, database, steps)
    assert loop.process.counts["stream_faults"] == 0


def test_a_state_that_the_engine_cannot_make_gets_a_resync_and_costs_the_engine_nothing(database, tmp_path, monkeypatch) -> None:
    async def fails(_engine) -> None:
        raise RuntimeError("no build")

    async def steps(loop: Loop) -> None:
        await loop.init()
        monkeypatch.setitem(topics.PREPARE, "devices", fails)
        loop.put(Kind.SUBSCRIBE, SUBSCRIBE, stream=5)
        refused = await loop.until(lambda: loop.sent(5))
        assert [(kind, payload["reason"]) for kind, _s, _q, payload in refused] == [("RESYNC", "not_ready")]
        assert loop.process.streams == {} and loop.process._preparing == {} and loop.process.counts["stream_faults"] == 1
        # Another topic is served as before.
        loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic="lost_and_found", role="member"), stream=6)
        assert (await loop.until(lambda: loop.sent(6)))[0][0] == "SNAPSHOT"

    _run(tmp_path, database, steps)


def test_two_subscribes_in_the_time_of_the_first_copy_get_one_snapshot_and_an_unsubscribe_gets_none(database, tmp_path, monkeypatch) -> None:
    real = topics.PREPARE["devices"]
    made: list[float] = []

    async def slow(engine) -> None:
        await asyncio.sleep(0.2)
        made.append(time.monotonic())
        await real(engine)

    async def steps(loop: Loop) -> None:
        await loop.init()
        monkeypatch.setitem(topics.PREPARE, "devices", slow)
        loop.put(Kind.SUBSCRIBE, SUBSCRIBE, stream=7)
        loop.put(Kind.SUBSCRIBE, SUBSCRIBE, stream=7)
        await loop.until(lambda: loop.sent(7))
        await asyncio.sleep(0.25 * SCALE * 10)
        assert [kind for kind, _s, _q, _p in loop.sent(7)] == ["SNAPSHOT"] and len(made) == 1
        loop.put(Kind.UNSUBSCRIBE, stream=7)
        await loop.until(lambda: 7 not in loop.process.streams)

        # An unsubscribe in the time of the copy ends the wait: no stream, no snapshot and no copy.
        loop.put(Kind.SUBSCRIBE, SUBSCRIBE, stream=8)
        await loop.until(lambda: 8 in loop.process._preparing)
        loop.put(Kind.UNSUBSCRIBE, stream=8)
        await loop.until(lambda: 8 not in loop.process._preparing)
        await asyncio.sleep(0.4)
        assert loop.sent(8) == [] and 8 not in loop.process.streams
        assert SB.SCREEN_COPY not in loop.process.engine.data[DOMAIN]

    _run(tmp_path, database, steps)
