# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The topic `devices` on a big Bluetooth crowd (topics.py, streams.py, contract/frames.py).

Past HOLD_STRANGERS_OVER strangers in the object history, the engine's build holds the old strangers back, and the
topic carries the list that the build gives (CONVERSION_PLAN.md, section 6). These cases give the engine's build of
such a house to the topic's entity form and to a stream, as the engine's process does with the screen's copy of a
build. They use the build's own snapshot, and no process runs.

The two crowds are those of tests/engine/test_big_crowd_engine.py. `big` has 2,500 strangers and the switch on.
`before` is the same house with the switch out of reach, so its list holds each stranger: more than the 2,000 that
the rule lets a list hold.
"""
from __future__ import annotations

import pytest

from padspan_engine import codec, streams, topics
from padspan_engine import snapshot_builder as SB
from padspan_engine.contract import frames
from padspan_engine.contract.frames import Frame, Kind
from tests.engine import big_crowd as bc
from tests.engine.big_crowd import FOLLOWED, SOON
from tests.legacy_worktree import needs_legacy_worktree

# The reference set comes from the legacy harness, which runs from the worktree of the starting commit.
pytestmark = needs_legacy_worktree


@pytest.fixture(scope="module")
def big(reference_set, tmp_path_factory):
    mp = pytest.MonkeyPatch()
    try:
        return bc.builds(reference_set(bc.SET), tmp_path_factory.mktemp("big"), mp, 2500)
    finally:
        mp.undo()


@pytest.fixture(scope="module")
def before(reference_set, tmp_path_factory):
    """The same house with the switch out of reach: the list as it was."""
    mp = pytest.MonkeyPatch()
    try:
        return bc.builds(reference_set(bc.SET), tmp_path_factory.mktemp("before"), mp, 2500, over=10**9)
    finally:
        mp.undo()


def _stream(snap: dict) -> streams.Stream:
    stream = streams.Stream("devices", "desktop", "member", epoch=1)
    stream.begin(topics.devices_entities(snap))
    return stream


def _frame(event: streams.Event) -> bytes:
    """The frame that the engine's process sends for a stream's event."""
    return frames.encode(Frame(Kind.SNAPSHOT if event.kind == "snapshot" else Kind.DELTA, 1, event.seq, event.payload))


def _old_strangers(entities: dict) -> list[str]:
    """Each device entity that the crowd rule holds back: a stranger that was not heard for 15 minutes, as the legacy
    case test_past_the_count_the_update_carries_what_is_around_now_and_everyones_own names it."""
    return [key for key, o in entities.items()
            if key.startswith(topics.DEVICE) and o.get("kind") in ("ble", "ibeacon") and not o.get("identified")
            and not o.get("user_label") and (o.get("age_s") or 0) > 900 and not o.get("device")
            and not o.get("linked_entities") and o["key"] != "ble:" + FOLLOWED]


def test_past_the_count_the_topic_holds_no_old_stranger_and_a_client_makes_the_builds_list(big) -> None:
    for b in big:
        assert b["strangers"] > SB.HOLD_STRANGERS_OVER
        entities = topics.devices_entities(b["snap"])
        assert _old_strangers(entities) == []
        assert entities["objects"]["summary"] == b["snap"]["objects"]["summary"]
        assert len(entities["objects"]["order"]) == len(b["snap"]["objects"]["list"]) < 200
        # A client makes the build's object from a snapshot event's entities. A stream carries no field with the
        # value null, so the comparison is with the build's object after the same rule.
        made = topics.snapshot_of(codec.loads(_stream(b["snap"]).snapshot().payload)["entities"])
        want = codec.loads(codec.dumps(b["snap"]))
        assert [d["key"] for d in made["objects"]["list"]] == [d["key"] for d in want["objects"]["list"]]
        for got, device in zip(made["objects"]["list"], want["objects"]["list"]):
            assert got == {name: value for name, value in device.items() if value is not None}
        assert made["objects"]["summary"] == want["objects"]["summary"]


def test_a_snapshot_frame_of_a_list_with_each_stranger_is_far_under_the_frame_bound(big, before) -> None:
    """The bound of one frame is 16MB (contract/frames.py). A list with each of 2,500 strangers is longer than the
    crowd rule lets a list be, and its snapshot frame takes less than a quarter of the bound. The frame of this
    house's 2,539 devices has 1,455,152 bytes, and with the rule on its 37 devices take 54,870 bytes. A stranger of
    this crowd is a short history row, so a real device's entity is longer than one of these."""
    whole = _frame(_stream(before[0]["snap"]).snapshot())
    assert len(before[0]["snap"]["objects"]["list"]) > 2500
    assert len(whole) * 4 < frames.MAX_FRAME
    held_back = _frame(_stream(big[0]["snap"]).snapshot())
    assert len(held_back) * 4 < len(whole)


def test_a_stranger_that_the_rule_starts_to_hold_back_leaves_the_topic_as_a_removal(big) -> None:
    """`SOON` was heard 14 minutes before the first build, so the first build lists it and the third build holds it
    back. The topic's delta removes its entity, and that delta is smaller than the snapshot."""
    soon = f"{topics.DEVICE}ble:{SOON}"
    stream = _stream(big[0]["snap"])
    assert soon in codec.loads(stream.snapshot().payload)["entities"]
    stream.offer(topics.devices_entities(big[2]["snap"]))
    event = stream.flush(1.0)
    delta = codec.loads(event.payload)
    assert soon in delta["removals"] and soon not in delta["upserts"]
    assert len(_frame(event)) < len(_frame(stream.snapshot()))
