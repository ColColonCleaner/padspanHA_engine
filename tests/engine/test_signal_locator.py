# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The signal map at work (signal_locator.py): made from what a house has kept, speaking only where it knows, every packet
used, and nothing at all while the setting is off."""

from __future__ import annotations
from padspan_engine import signal_locator as sl


def test_when_it_speaks():
    w = {"know": 3.0, "floor_p": 0.9, "alone": 0.9, "room_p": 0.7}
    assert sl.speaks(w) and not sl.speaks(None)
    for k, v in (("know", 1.0), ("floor_p", 0.6), ("alone", 0.6), ("room_p", 0.4)):
        assert not sl.speaks({**w, k: v}), k
    assert sl.speaks({**w, "know": 0.6, "room_p": 0.9}) and not sl.speaks({**w, "know": 0.4, "room_p": 1.0}), "little known: surer"


def test_a_device_begins_on_the_map_when_it_is_sure_twice_and_stays_through_a_few_doubtful_polls():
    """Reviewed 2026-12-16: one unsure poll handed the place to another method, 2.9 m away, and the next one took it back."""
    def w(sure, floor=0):
        return {"know": 3.0, "floor_p": 0.9, "alone": 0.9 if sure else 0.5, "room_p": 0.9, "floor": floor}

    def run(steps, every=10.0):
        v = sl.Voice()
        return [v.hears(x, every * k, None if x is None else {"n": k}) for k, x in enumerate(steps)]

    def shown(steps, every=10.0):
        return [x is not None for x in run(steps, every)]
    assert shown([w(s) for s in (1, 0, 1, 1, 0, 0, 0, 1, 0, 0, 0, 0, 1, 1)]) == \
        [False, False, False, True, True, True, True, True, True, True, True, False, False, True]
    assert shown([w(1), w(1), w(0, 1), w(1)]) == [False, True, False, False], "unsure, and on another floor: not held there"
    up = run([w(1), w(1), w(1, 1), w(1, 1), w(1, 1)])
    assert [x and x["n"] for x in up] == [None, 1, 1, 3, 4], "another floor takes two sure polls as well"
    assert [x and x["n"] for x in run([w(1), w(1), w(1, 1), w(1), w(1)])] == [None, 1, 1, 3, 4], "one look at it was no move"
    slow = [w(1) if k % 6 == 0 else None for k in range(40)]
    assert shown(slow, 5.0) == [False] * 6 + [True] * 34, "a beacon heard every 30 s"
    gone = run([w(1), w(1)] + [None] * 9)
    assert [x and x["n"] for x in gone] == [None, 1, 1, 1, 1, 1, 1, 1, None, None, None], "a minute after the last sure one it is over"
