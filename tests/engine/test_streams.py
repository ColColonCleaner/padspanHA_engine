# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""One stream of a topic: its snapshot, its deltas and its ring (streams.py)."""

from __future__ import annotations

import json
import random

import pytest

from padspan_engine import codec, streams
from padspan_engine.contract import messages
from padspan_engine.streams import Stream

EPOCH = 1_790_000_000_000


def _json(value) -> str:
    """A value's JSON text with sorted keys, for a comparison that tells `0` from `false`."""
    return json.dumps(value, sort_keys=True)


def _apply(state: dict, event: streams.Event) -> dict:
    """What a client holds after one event, according to the contract: a snapshot replaces its state, and a delta changes it.
    A field with the value null leaves its entity."""
    data = codec.loads(event.payload)
    if event.kind == "snapshot":
        return {key: dict(entity) for key, entity in data["entities"].items()}
    assert event.kind == "delta" and data["seq"] == event.seq
    for key, fields in data["upserts"].items():
        entity = state.setdefault(key, {})
        for name, value in fields.items():
            if value is None:
                entity.pop(name, None)
            else:
                entity[name] = value
    for key in data["removals"]:
        del state[key]
    return state


def test_a_delta_holds_a_new_entity_whole_a_changed_one_by_its_changed_fields_and_each_one_that_left_by_its_id() -> (
    None
):
    old = {"a": {"room": "Hall", "rssi": -60, "name": "Example keys"}, "b": {"room": "Den"}, "c": {"room": "Loft"}}
    new = {"a": {"room": "Kitchen", "rssi": -60}, "b": {"room": "Den"}, "d": {"room": "Hall", "rssi": -70}}
    upserts, removals = streams.difference(old, new)
    # `a` changed its room and lost its name. `b` did not change. `d` is new, and `c` left.
    assert upserts == {"a": {"room": "Kitchen", "name": None}, "d": {"room": "Hall", "rssi": -70}}
    assert removals == ["c"]
    assert streams.difference(new, new) == ({}, [])
    # A list or an object as a value counts as changed only when its content differs.
    assert streams.difference(
        {"a": {"rooms": ["Hall"], "at": {"x": 1}}}, {"a": {"rooms": ["Hall"], "at": {"x": 1}}}
    ) == ({}, [])
    assert streams.difference({"a": {"rooms": ["Hall"]}}, {"a": {"rooms": ["Hall", "Den"]}}) == (
        {"a": {"rooms": ["Hall", "Den"]}},
        [],
    )


@pytest.mark.parametrize(
    "before,after", [(0, False), (1, True), (1, 1.0), ([0], [False]), ({"on": 1}, {"on": True}), ("1", 1)]
)
def test_a_value_of_another_type_is_a_change_also_where_python_takes_the_two_as_equal(before, after) -> None:
    """`0` and `false` are two JSON values, and Python's `==` treats them as one. A client must get the new one."""
    upserts, _removals = streams.difference({"a": {"value": before}}, {"a": {"value": after}})
    assert list(upserts) == ["a"] and _json(upserts["a"]["value"]) == _json(after)
    assert streams.difference({"a": {"value": after}}, {"a": {"value": after}}) == ({}, [])


def test_the_first_event_is_the_whole_state_and_each_message_is_the_contracts() -> None:
    stream = Stream("devices", "desktop", "member", EPOCH)
    empty = stream.snapshot()
    assert (empty.kind, empty.seq) == ("snapshot", 0)
    assert messages.from_dict(messages.Snapshot, codec.loads(empty.payload)) == messages.Snapshot(
        seq=0, epoch=EPOCH, entities={}
    )
    stream.offer({"a": {"room": "Hall", "floor": None}, 7: {"room": "Den"}, "no entity": "a text"})
    # An offered state is in no snapshot before its window ends: each client gets it with the same delta.
    assert codec.loads(stream.snapshot().payload)["entities"] == {}
    delta = stream.flush(10.0)
    sent = messages.from_dict(messages.Delta, codec.loads(delta.payload))
    # An id is a text, a null field is not a field, and a value that is not an object is not an entity.
    assert sent == messages.Delta(
        seq=1, epoch=EPOCH, upserts={"a": {"room": "Hall"}, "7": {"room": "Den"}}, removals=[]
    )
    assert (delta.kind, delta.seq, stream.seq) == ("delta", 1, 1)
    whole = messages.from_dict(messages.Snapshot, codec.loads(stream.snapshot().payload))
    assert whole == messages.Snapshot(seq=1, epoch=EPOCH, entities={"a": {"room": "Hall"}, "7": {"room": "Den"}})
    again = stream.resync("the ring does not hold the delta")
    assert again.kind == "resync" and codec.loads(again.payload) == {
        "reason": "the ring does not hold the delta",
        "epoch": EPOCH,
        "event": "resync",
    }


def test_a_window_with_ten_changes_costs_one_delta_and_a_window_with_no_change_costs_none() -> None:
    stream = Stream("devices", "wall", "member", EPOCH)
    assert (stream.window_s, Stream("devices", "desktop", "member", EPOCH).window_s) == (1.0, 0.25)
    assert stream.flush(1.0) is None, "a stream with no offered state sent a delta"
    for step in range(10):
        stream.offer({"a": {"rssi": -60 - step}})
    delta = stream.flush(2.0)
    assert codec.loads(delta.payload)["upserts"] == {"a": {"rssi": -69}} and stream.seq == 1
    assert stream.flush(3.0) is None
    stream.offer({"a": {"rssi": -69}})  # the same state again
    assert stream.flush(4.0) is None and stream.seq == 1
    stream.offer({"a": {"rssi": -50}})
    stream.offer({"a": {"rssi": -69}})  # a change that went back within one window
    assert stream.flush(5.0) is None and stream.seq == 1


def test_a_change_that_the_source_makes_in_place_goes_out_in_the_next_delta() -> None:
    """A store changes its own lists and objects in place. The stream must not hold the store's objects as what the
    clients have: the change would then be in both at once, and no delta would carry it."""
    source = {"m1": {"name": "Example plan", "receivers": [{"id": "rx_hall"}], "stack": {"z_level": 0}}}
    stream = Stream("maps", "desktop", "member", EPOCH)
    stream.offer(source)
    stream.flush(1.0)
    source["m1"]["receivers"].append({"id": "rx_loft"})  # a list of the entity, changed in place
    source["m1"]["stack"]["z_level"] = 1  # an object of the entity, changed in place
    source["m1"]["name"] = "Example plan 2"
    stream.offer(source)
    delta = stream.flush(2.0)
    assert delta is not None, "the stream took the source's own objects as the clients' state"
    assert codec.loads(delta.payload)["upserts"] == {
        "m1": {"name": "Example plan 2", "receivers": [{"id": "rx_hall"}, {"id": "rx_loft"}], "stack": {"z_level": 1}}
    }
    # A change between the offer and the window's end does not reach the clients before the next offer.
    stream.offer(source)
    source["m1"]["name"] = "Example plan 3"
    assert stream.flush(3.0) is None
    assert codec.loads(stream.snapshot().payload)["entities"]["m1"]["name"] == "Example plan 2"


def test_a_client_that_takes_each_event_holds_the_sources_state_and_a_late_client_holds_the_same() -> None:
    """300 made-up states, each a random change of the one before: entities come and go, and fields change, come
    and go. The first client takes the snapshot and each delta. A second client subscribes in the middle."""
    rng = random.Random(7)
    stream = Stream("devices", "desktop", "administrator", EPOCH)
    first = _apply({}, stream.snapshot())
    late = None
    source: dict = {}
    for step in range(300):
        for _ in range(rng.randint(0, 4)):
            key = f"dev-{rng.randint(0, 11)}"
            choice = rng.random()
            if choice < 0.2:
                source.pop(key, None)
            else:
                entity = dict(source.get(key, {}))
                name = rng.choice(["room", "rssi", "floor", "tags", "at"])
                if choice < 0.35:
                    entity.pop(name, None)
                else:
                    entity[name] = rng.choice(
                        ["Hall", "Den", -60, -75, ["a", "b"], {"x": rng.randint(0, 3)}, 0, False, ""]
                    )
                source[key] = entity
        stream.offer({key: dict(entity) for key, entity in source.items()})
        delta = stream.flush(float(step))
        if step == 150:
            late = _apply({}, stream.snapshot())
        if delta is not None:
            first = _apply(first, delta)
            if late is not None and step != 150:
                late = _apply(late, delta)
        # The JSON text, because Python's `==` treats `0` and `False` as equal.
        assert _json(first) == _json(source) == _json(stream.state), f"step {step}"
        if late is not None:
            assert _json(late) == _json(source), f"step {step}"
    assert stream.seq > 100, "the made-up states changed too seldom to test anything"


def test_a_client_that_comes_back_gets_each_delta_that_it_missed_or_a_resync() -> None:
    stream = Stream("devices", "desktop", "member", EPOCH)
    for step in range(1, 6):
        stream.offer({"a": {"n": step}})
        stream.flush(float(step))
    missed = stream.since(2, EPOCH, 6.0)
    assert [event.seq for event in missed] == [3, 4, 5] and all(event.kind == "delta" for event in missed)
    client = {"a": {"n": 2}}
    for event in missed:
        client = _apply(client, event)
    assert client == stream.state == {"a": {"n": 5}}
    assert stream.since(5, EPOCH, 6.0) == [], "a client that missed nothing got a delta"
    assert stream.since(0, EPOCH, 6.0) is not None and len(stream.since(0, EPOCH, 6.0)) == 5
    # Another engine start, a client ahead of the stream, and a number that is not a seq.
    assert stream.since(2, EPOCH + 1, 6.0) is None
    assert stream.since(6, EPOCH, 6.0) is None and stream.since(-1, EPOCH, 6.0) is None


def test_the_ring_is_60s_deep_and_holds_at_most_256_deltas_or_5mb(monkeypatch) -> None:
    # The depth: a delta that is older than 60s leaves the ring, and a client behind it gets a resync.
    stream = Stream("devices", "desktop", "member", EPOCH)
    for step in range(1, 4):
        stream.offer({"a": {"n": step}})
        stream.flush(step * 30.0)  # at 30s, 60s and 90s
    assert stream.since(1, EPOCH, 90.0) is not None  # the delta of 60s is 30s old
    assert stream.since(0, EPOCH, 90.0) is not None  # the delta of 30s is 60s old, which is still in
    assert stream.since(0, EPOCH, 90.5) is None
    assert [event.seq for event in stream.since(1, EPOCH, 90.5)] == [2, 3]
    # The newest delta stays at any age, for a client that missed that one alone.
    assert [event.seq for event in stream.since(2, EPOCH, 10_000.0)] == [3]
    assert stream.since(1, EPOCH, 10_000.0) is None

    # The count.
    stream = Stream("devices", "desktop", "member", EPOCH)
    for step in range(1, 301):
        stream.offer({"a": {"n": step}})
        stream.flush(1.0)
    assert len(stream._ring) == streams.RING_MAX == 256
    assert stream.since(300 - 256, EPOCH, 1.0) is not None and stream.since(300 - 257, EPOCH, 1.0) is None

    # The bytes.
    monkeypatch.setattr(streams, "RING_BYTES", 1000)
    stream = Stream("devices", "desktop", "member", EPOCH)
    for step in range(1, 21):
        stream.offer({"a": {"text": "x" * 200, "n": step}})
        stream.flush(1.0)
    assert stream._ring_bytes == sum(len(payload) for _then, _seq, payload in stream._ring) <= 1000
    assert 1 <= len(stream._ring) < 20


def test_a_stream_refuses_a_class_and_a_role_that_the_contract_does_not_name() -> None:
    with pytest.raises(ValueError, match="is not a client class"):
        Stream("devices", "phone", "member", EPOCH)
    with pytest.raises(ValueError, match="is not a role"):
        Stream("devices", "desktop", "guest", EPOCH)
