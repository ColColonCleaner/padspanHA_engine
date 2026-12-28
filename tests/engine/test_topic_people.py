# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The topic `people`: the slim set of the screen's copy for a wall screen (topics.py, process.py).

The legacy read `padspan_ha/live_snapshot` with `slim` true gave a wall screen the slim copy of the live snapshot
while the setting `optimize_for_scale` was on. The topic gives the same content as entities, whatever that setting
holds, and a client makes the legacy slim object again with `snapshot_of`. The first cases hold that to exact
equality. The last cases run a real frame loop with streams of `devices`, `people` and `receivers`: the three
topics share one screen's copy, so one poll makes one copy, and the copy stays while one of them has a stream.
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from padspan_engine import codec, quiet_errors, streams, topics
from padspan_engine import snapshot_builder as SB
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.context import Engine
from padspan_engine.contract import messages
from padspan_engine.contract.frames import Kind
from padspan_engine.storage import db, stored
from tests.engine.test_process_streams import TABLE, Loop, _run
from tests.engine.test_topic_devices import RECEIVER, _batch, _deltas, _raw, _with_no_null_field

# The followed addresses as a person saved them, in lower case. The legacy read made the set in upper case.
FOLLOWED = ["ble:02:00:00:5a:5a:84", "02:00:00:5a:5a:85", "device_tracker.example_86", "canon:02:00:00:5a:5a:87"]
KEPT = ["ibeacon:example", "ble:02:00:00:5A:5A:82", "ble:02:00:00:5A:5A:83", "ble:02:00:00:5A:5A:84", "ble:x85", "ble:x86",
        "ble:x87", "ble:02:00:00:5A:5A:88"]


@pytest.fixture
def database(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    stored.Store.waiting.clear()
    connection.close()


def _copy() -> dict:
    """A screen's copy with each kind of device that the slim set decides on."""
    radios = [{"source": RECEIVER, "name": "Hall receiver"}]
    return {
        "objects": {
            "list": [
                {"kind": "ibeacon", "key": "ibeacon:example", "address": "02:00:00:5A:5A:80"},       # no bare address
                {"kind": "ble", "key": "ble:02:00:00:5A:5A:81", "address": "02:00:00:5A:5A:81", "rssi": -80},  # bare
                {"kind": "ble", "key": "ble:02:00:00:5A:5A:82", "address": "02:00:00:5A:5A:82", "identified": True},
                {"kind": "ble", "key": "ble:02:00:00:5A:5A:83", "address": "02:00:00:5A:5A:83", "user_label": "Example keys"},
                {"kind": "ble", "key": "ble:02:00:00:5A:5A:84", "address": "02:00:00:5A:5A:94"},     # followed by its key
                {"kind": "ble", "key": "ble:x85", "address": "02:00:00:5A:5A:85"},                   # by its address
                {"kind": "ble", "key": "ble:x86", "entity_id": "device_tracker.example_86"},         # by its entity
                {"kind": "ble", "key": "ble:x87", "canonical_id": "canon:02:00:00:5A:5A:87"},        # by its canonical id
                {"kind": "ble", "key": "ble:02:00:00:5A:5A:88", "address": "02:00:00:5A:5A:88", "room": "Den"},
                {"kind": "ble", "key": "ble:02:00:00:5A:5A:89", "address": "02:00:00:5A:5A:89", "room": ""},     # bare
            ],
            "summary": {"total": 10, "unidentified": 7},
            "receiver_beacons": [],
        },
        "ble": {"radios": radios, "advertisements": [{"address": "02:00:00:5A:5A:81", "rssi": -80}], "diag": {"ok": True}},
        "radios": radios,
        "room_tag_map": {"Den": ["ble:02:00:00:5A:5A:88"]},
        "suspended": False,
    }


def _engine(database, tmp_path, telemetry: bool = True, scale: bool = False) -> Engine:
    engine = Engine(database=database, data_dir=tmp_path / "data")
    settings = SimpleNamespace(data={"followed_addrs": list(FOLLOWED), "telemetry_enabled": telemetry, "optimize_for_scale": scale})
    engine.data[DOMAIN] = {DATA_SETTINGS: settings}
    return engine


def _upper() -> set[str]:
    return {address.upper() for address in FOLLOWED}


def test_a_client_makes_the_legacy_slim_object_from_the_entities(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    snap = _copy()
    engine.data[DOMAIN][SB.SCREEN_COPY] = snap
    entities = topics.state(engine, "people", "member")
    made = topics.snapshot_of(entities)
    expected = SB.slim_snapshot(snap, _upper())
    assert made == expected and streams.same(made, expected), "the object from the entities is not the legacy slim object"
    # Each kind of device that the slim set keeps is there, and the two bare ones are not. The lower-case setting
    # keeps each device that it follows.
    assert [device["key"] for device in made["objects"]["list"]] == KEPT
    assert made["ble"]["advertisements"] == [] and made["slim"] == {"objects_kept": 8, "objects_total": 10}
    assert made["objects"]["summary"] == {"total": 10, "unidentified": 7}
    # Through a real stream, as a client gets it: encoded, with no null field, and decoded again.
    stream = streams.Stream("people", "wall", "member", epoch=1)
    stream.begin(entities)
    through = topics.snapshot_of(codec.loads(stream.snapshot().payload)["entities"])
    assert streams.same(through, _with_no_null_field(expected))
    # The legacy object is not changed, and each role gets the same content.
    assert len(snap["objects"]["list"]) == 10 and "slim" not in snap and len(snap["ble"]["advertisements"]) == 1
    assert topics.state(engine, "people", "administrator") is entities


def test_the_engine_serves_the_slim_set_whatever_the_setting_optimize_for_scale_holds(database, tmp_path) -> None:
    for scale in (False, True):
        engine = _engine(database, tmp_path, scale=scale)
        engine.data[DOMAIN][SB.SCREEN_COPY] = _copy()
        assert topics.snapshot_of(topics.state(engine, "people", "member"))["slim"] == {"objects_kept": 8, "objects_total": 10}


def test_a_change_of_one_kept_device_is_a_delta_with_its_changed_field_and_a_device_that_leaves_is_a_removal(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    engine.data[DOMAIN][SB.SCREEN_COPY] = _copy()
    stream = streams.Stream("people", "wall", "member", epoch=1)
    stream.begin(topics.state(engine, "people", "member"))
    later = _copy()
    later["objects"]["list"][2]["room"] = "Hall"
    later["objects"]["list"][1]["rssi"] = -70                    # a device that is not in the slim set
    engine.data[DOMAIN][SB.SCREEN_COPY] = later
    stream.offer(topics.state(engine, "people", "member"))
    delta = codec.loads(stream.flush(1.0).payload)
    assert delta["upserts"] == {"device:ble:02:00:00:5A:5A:82": {"room": "Hall"}} and delta["removals"] == []
    # The device in the Den leaves its room, so it is a bare address again and leaves the slim set.
    gone = _copy()
    gone["objects"]["list"][2]["room"] = "Hall"
    gone["objects"]["list"][8]["room"] = ""
    engine.data[DOMAIN][SB.SCREEN_COPY] = gone
    stream.offer(topics.state(engine, "people", "member"))
    delta = codec.loads(stream.flush(2.0).payload)
    assert delta["removals"] == ["device:ble:02:00:00:5A:5A:88"]
    assert delta["upserts"] == {"objects": {"order": [f"device:{key}" for key in KEPT[:-1]]},
                                "snapshot": {"slim": {"objects_kept": 7, "objects_total": 10}}}


def test_a_fault_of_the_slim_copy_counts_its_site_and_gives_the_whole_copy(database, tmp_path, monkeypatch) -> None:
    def fails(_snap, _followed):
        raise RuntimeError("no slim copy")

    engine = _engine(database, tmp_path)
    snap = _copy()
    engine.data[DOMAIN][SB.SCREEN_COPY] = snap
    monkeypatch.setattr(SB, "slim_snapshot", fails)
    before = quiet_errors.COUNTS.get("snapshot:ws_slim", 0)
    entities = topics.state(engine, "people", "member")
    assert quiet_errors.COUNTS["snapshot:ws_slim"] == before + 1
    assert topics.snapshot_of(entities) == snap and entities == topics.devices_entities(snap)
    # The legacy read counted a slim copy only when it made one.
    assert topics.SLIM_SENT not in engine.counts


def test_each_new_copy_counts_one_slim_copy_and_no_count_while_the_report_is_off(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    engine.data[DOMAIN][SB.SCREEN_COPY] = _copy()
    for role in ("member", "administrator", "member"):
        topics.state(engine, "people", role)
    assert engine.counts[topics.SLIM_SENT] == 1 == engine.counts.get("snapshot_slim_sent")
    engine.data[DOMAIN][SB.SCREEN_COPY] = _copy()
    topics.state(engine, "people", "member")
    topics.state(engine, "people", "member")
    assert engine.counts[topics.SLIM_SENT] == 2
    off = _engine(database, tmp_path, telemetry=False)
    off.data[DOMAIN][SB.SCREEN_COPY] = _copy()
    assert topics.state(off, "people", "member") and topics.SLIM_SENT not in off.counts


def test_the_state_is_the_same_object_until_the_engine_makes_the_next_copy(database, tmp_path) -> None:
    engine = _engine(database, tmp_path)
    assert topics.state(engine, "people", "member") == {}, "a state with no copy made"
    engine.data[DOMAIN][SB.SCREEN_COPY] = _copy()
    first = topics.state(engine, "people", "member")
    assert first is topics.state(engine, "people", "member")
    engine.data[DOMAIN][SB.SCREEN_COPY] = _copy()
    second = topics.state(engine, "people", "member")
    assert second is not first and second == first
    topics.RELEASE["devices"](engine)
    assert topics.state(engine, "people", "member") == {} and SB.SCREEN_COPY not in engine.data[DOMAIN]


def test_the_topic_is_in_the_table_with_the_access_rule_of_the_read_that_its_state_comes_from() -> None:
    table = json.loads(TABLE.read_text(encoding="utf-8"))["topics"]
    commands = json.loads((TABLE.parent / "commands.json").read_text(encoding="utf-8"))["commands"]
    rule = next(row["admin"] for row in commands if row["type"] == "padspan_ha/live_snapshot")
    row = table["people"]
    assert "people" in topics.TOPICS and topics.SHARED_STATE["people"] == "devices"
    assert row["reads"] == {} and row["from"]["padspan_ha/live_snapshot"]["access"] == rule == "never"
    assert row["access"] == "each role" and row["side"] == "engine"


# The shared copy: a real frame loop with streams of the three topics of the screen's copy.

POLLS = "padspan-engine-polls"


def _watch(monkeypatch, process) -> tuple[list[str], list[int]]:
    """Counts each call of screen_copy by the name of the task that made it, and the calls of each pass after a poll."""
    calls: list[str] = []
    passes: list[int] = []
    real_copy = SB.screen_copy

    async def counted(engine):
        calls.append(asyncio.current_task().get_name())
        return await real_copy(engine)

    real_pass = process._prepare_open_topics

    async def one_pass(after_a_command: bool = False):
        before = calls.count(POLLS)
        await real_pass(after_a_command)
        passes.append(calls.count(POLLS) - before)

    monkeypatch.setattr(SB, "screen_copy", counted)
    monkeypatch.setattr(process, "_prepare_open_topics", one_pass)
    return calls, passes


def _subscribe(loop: Loop, topic: str, stream: int, client_class: str = "desktop") -> None:
    loop.put(Kind.SUBSCRIBE, messages.Subscribe(topic=topic, client_class=client_class, role="member"), stream=stream)


def _own(topic: str, keys) -> bool:
    """Whether each entity id belongs to the topic."""
    if topic == "receivers":
        return all(key == "receivers" or key.startswith(topics.RECEIVER) for key in keys)
    return all(key in ("objects", "snapshot") or key.startswith(topics.DEVICE) for key in keys)


def test_the_three_topics_share_one_copy_for_each_poll_and_the_copy_stays_until_the_groups_last_stream(database, tmp_path, monkeypatch) -> None:
    async def steps(loop: Loop) -> None:
        await loop.init()
        engine, process = loop.process.engine, loop.process
        held = engine.data[DOMAIN]
        calls, passes = _watch(monkeypatch, process)
        await held[DATA_SETTINGS].async_set(presence_poll_interval_s=1)
        _raw(loop, Kind.INPUT, {"kind": "receivers", "data": {"receivers": [], "callbacks": True, "per_address": False}})
        _batch(loop, -60, 100.0)
        await loop.until(lambda: process.polls["done"] >= 2)
        assert calls == [] and SB.SCREEN_COPY not in held, "a copy with no stream"

        # The group's first stream gets a new copy before its snapshot.
        _subscribe(loop, "devices", 1)
        await loop.until(lambda: loop.sent(1))
        assert [name for name in calls if name != POLLS] == ["padspan-engine-prepare-1"]
        # A second topic's first stream takes the copy that is there.
        _subscribe(loop, "people", 2, "wall")
        first = (await loop.until(lambda: loop.sent(2)))[0]
        assert first[0] == "SNAPSHOT" and _own("people", first[3]["entities"])
        assert "slim" in topics.snapshot_of(first[3]["entities"]), "the snapshot holds no slim copy"
        assert [name for name in calls if name != POLLS] == ["padspan-engine-prepare-1"], "the second topic made a copy"

        # With streams of two topics open, each poll makes one copy.
        _batch(loop, -65, 101.0)
        done = len(passes)
        await loop.until(lambda: len([made for made in passes[done:] if made]) >= 2)
        assert all(made == 1 for made in passes[done:]), f"copies of each pass: {passes[done:]}"

        # A third topic: still one copy for each poll, and no copy for its first stream.
        _subscribe(loop, "receivers", 3)
        third = (await loop.until(lambda: loop.sent(3)))[0]
        assert third[0] == "SNAPSHOT" and _own("receivers", third[3]["entities"]) and "receivers" in third[3]["entities"]
        done = len(passes)
        await loop.until(lambda: len([made for made in passes[done:] if made]) >= 2)
        assert all(made == 1 for made in passes[done:]), f"copies of each pass: {passes[done:]}"
        assert [name for name in calls if name != POLLS] == ["padspan-engine-prepare-1"]
        # Each stream's deltas hold its own topic's entities.
        await loop.until(lambda: _deltas(loop, 1))
        assert all(_own("people", delta["upserts"]) and _own("people", delta["removals"]) for delta in _deltas(loop, 2))
        assert all(_own("receivers", delta["upserts"]) and _own("receivers", delta["removals"]) for delta in _deltas(loop, 3))
        assert all(_own("devices", delta["upserts"]) for delta in _deltas(loop, 1))

        # The copy stays while one topic of the group has a stream, and it goes with the group's last stream.
        for number in (1, 2):
            loop.put(Kind.UNSUBSCRIBE, stream=number)
            await loop.until(lambda number=number: number not in process.streams)
            assert SB.SCREEN_COPY in held, f"the copy left at the close of stream {number}"
        done = len(passes)
        await loop.until(lambda: len([made for made in passes[done:] if made]) >= 1)
        assert all(made == 1 for made in passes[done:]), "the open topic receivers gets no copy at a poll"
        loop.put(Kind.UNSUBSCRIBE, stream=3)
        await loop.until(lambda: 3 not in process.streams)
        assert SB.SCREEN_COPY not in held and process._took == {}
        assert not {key for key in held if key in ("_devices_entities", "_people_entities", "_receivers_entities")}
        made = len(calls)
        polls = process.polls["done"]
        await loop.until(lambda: process.polls["done"] >= polls + 2)
        assert len(calls) == made and SB.SCREEN_COPY not in held, "a copy with no stream of the group"

        # A first stream of `people` with no stream of the group gets a new copy before its snapshot.
        _subscribe(loop, "people", 4, "wall")
        alone = (await loop.until(lambda: loop.sent(4)))[0]
        assert alone[0] == "SNAPSHOT" and "padspan-engine-prepare-4" in calls and SB.SCREEN_COPY in held
        assert streams.same(topics.snapshot_of(alone[3]["entities"]), _with_no_null_field(
            SB.slim_snapshot(held[SB.SCREEN_COPY], set()))) or process.polls["done"] > polls + 2

    loop = _run(tmp_path, database, steps)
    assert loop.process.counts["stream_faults"] == 0
