# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Still things stay where they are (still_watch.py, positioning_stay_put).

A car parked downstairs was shown upstairs for days: its floor was picked afresh every poll from its two loudest
receivers, one swing put it upstairs, and the lead a floor needs to be left again kept it there. Its signal had not
changed all that time.
"""

from __future__ import annotations

import random

import pytest

from padspan_engine import still_watch as sw
NOISE = 8.0
LEVEL = {"a": -62.0, "b": -71.0, "c": -80.0, "d": -88.0}


def _feed(st, polls, rng, levels=LEVEL, sd=2.5, miss=0.2, alive=None):
    return [sw.step(st, {s: round(rng.gauss(v, sd)) for s, v in levels.items() if rng.random() > miss}, NOISE, alive)
            for _ in range(polls)]


def _changes(v):
    return sum(a != b for a, b in zip(v, v[1:]))


# ── has the signal changed? ──────────────────────────────────────────────────

def test_ordinary_noise_is_not_a_change_and_a_receivers_own_spread_is_what_counts():
    fired = 0
    for seed in range(20):
        st = sw.fresh(4)
        fired += sum(_feed(st, 400, random.Random(seed)))
    assert fired < 20 * 400 * 0.02
    # A receiver that always wobbles by 6 dB: the same wobble goes on being noise.
    st, rng = sw.fresh(4), random.Random(5)
    _feed(st, 200, rng, {"a": -70.0, "b": -80.0}, sd=6.0, miss=0.0)
    assert sum(_feed(st, 200, rng, {"a": -70.0, "b": -80.0}, sd=6.0, miss=0.0)) < 12


@pytest.mark.parametrize("after", [{"a": -68.0, "b": -65.0, "c": -80.0, "d": -88.0}, {"a": -62.0, "b": -71.0, "c": -80.0, "e": -80.0}])
def test_receivers_that_never_hear_it_do_not_hide_a_move(after):
    """Each one that is on and never hears the device counted as a comparison that found nothing, so in a house of 20
    or 40 receivers a change on two of the four that do hear it was not noticed for many minutes, or ever."""
    def noticed(silent):
        late = []
        for seed in range(20):
            rng, st, on = random.Random(seed), sw.fresh(4), set(LEVEL) | set(after) | {f"x{i}" for i in range(silent)}
            _feed(st, 90, rng, alive=on)
            while not sw.settled(st):
                _feed(st, 1, rng, alive=on)
            late.append((_feed(st, 30, rng, after, alive=on) + [True]).index(True))
        return late
    assert noticed(40) == noticed(0) and max(noticed(40)) <= 8


def test_a_real_move_is_noticed_at_once_and_everything_starts_again():
    late = []
    for seed in range(30):
        rng, st = random.Random(seed), sw.fresh(4)
        _feed(st, 60, rng)
        while not sw.settled(st):
            _feed(st, 1, rng)
        sw.vote(st, "Den")
        moved = _feed(st, 4, rng, {"a": -74.0, "b": -62.0, "c": -71.0, "d": -90.0})
        late.append(moved.index(True))
        assert not sw.settled(st) and not st["votes"] and not st["looks"]
    assert sorted(late)[15] <= 1 and sum(n <= 2 for n in late) >= 28


def test_a_receiver_that_goes_off_or_a_poll_with_nothing_new_is_not_a_move():
    rest, at_once = {k: v for k, v in LEVEL.items() if k != "a"}, {"unknown": 0, "off": 0, "back": 0, "silent": 0}
    for seed in range(20):
        rng, st = random.Random(seed), sw.fresh(4)
        _feed(st, 80, rng, alive=set(LEVEL))
        calm = st["calm"]
        assert sw.step(st, {}, NOISE) is False and st["calm"] == calm
        at_once["unknown"] += any(_feed(st, 6, rng, rest))                      # nobody says whether "a" hears anything
        at_once["off"] += any(_feed(st, 6, rng, rest, alive=set(rest)))         # it hears nothing at all: it is off
        at_once["back"] += any(_feed(st, 6, rng, alive=set(LEVEL)))             # on again, and the device as it was
        at_once["silent"] += any(_feed(st, 6, rng, {k: v for k, v in LEVEL.items() if k in "cd"}, alive=set(LEVEL)))
    assert at_once["unknown"] <= 1 and at_once["off"] <= 1 and at_once["back"] <= 2 and at_once["silent"] >= 15, at_once
    # (The last: its two loudest are on, hear other things, and no longer hear this one.)


def test_where_a_device_is_heard_says_as_much_as_how_loud():
    """A weak tag: the next spot can have no receiver in common with the last one, or one that reads the same at both."""
    weak = {"e": -86.0, "f": -89.0, "g": -85.0}
    for moved, alive in (({"a": -84.0, "b": -90.0}, None),                          # others hear it now
                         ({"a": -84.0, "g": -85.0}, None),                          # ...and one that did, just as loud
                         ({"g": -85.0}, {"a", "b", "e", "f", "g"})):                # two that did no longer do, though on
        late = []
        for seed in range(20):
            rng, st = random.Random(seed), sw.fresh(4)
            _feed(st, 80, rng, weak, sd=1.5, alive=None if alive is None else set(weak) | alive)
            while not sw.settled(st):
                _feed(st, 1, rng, weak, sd=1.5, alive=None if alive is None else set(weak) | alive)
            got = _feed(st, 12, rng, moved, sd=1.5, alive=alive)
            late.append(got.index(True) if True in got else 99)
        assert sorted(late)[10] <= 4 and sum(n == 99 for n in late) <= 2, (moved, late)


def test_a_false_alarm_gives_back_what_was_known():
    """Somebody passes before a receiver: the alarm goes, and a moment later the signal is what it was."""
    again = went = 0
    for seed in range(20):
        rng, st = random.Random(seed), sw.fresh(4)
        _feed(st, 100, rng)
        while not sw.settled(st):
            _feed(st, 1, rng)
        for _ in range(8):
            sw.vote(st, "Den")
        if not any(_feed(st, 1, rng, {"a": -90.0, "b": -92.0, "c": -96.0}, miss=0.0)):
            continue
        went += 1
        assert not sw.settled(st) and not st["votes"]
        _feed(st, sw.BACK_WINDOWS * 4, rng)
        again += sw.settled(st) and st["votes"].count("Den") == 8
    assert went >= 15 and again >= 0.8 * went, (went, again)


def test_what_noise_usually_does_to_a_device_is_its_own():
    """Polls that fade together (a body near the phone, one every five seconds) are no string of small moves."""
    settled = polls = 0
    for seed in range(10):                                          # ten hours at a poll every five seconds
        rng, st, fade = random.Random(seed), sw.fresh(8), {k: 0.0 for k in LEVEL}
        for i in range(720):
            fade = {k: 0.75 * v + 0.66 * rng.gauss(0.0, 2.5) for k, v in fade.items()}
            sw.step(st, {k: round(v + fade[k] + rng.gauss(0.0, 2.0)) for k, v in LEVEL.items() if rng.random() > 0.2}, NOISE)
            if i >= 60:
                polls, settled = polls + 1, settled + sw.settled(st)
    assert settled > 0.75 * polls


def test_nothing_is_kept_of_a_device_but_its_last_few_minutes():
    rng, st = random.Random(3), sw.fresh(4)
    for _ in range(3000):
        _feed(st, 1, rng)
        sw.floor(st, {"main": -60.0, "upper": -66.0}, "main", 6.0)
        sw.vote(st, "Den")
    assert len(st["last"]) <= 4 and set(st["ref"]) == set(st["now"]) == set(LEVEL)
    assert all(r[0] <= sw.REF_WINDOWS * 4 and r[3] <= sw.REF_WINDOWS * 4 for r in st["ref"].values())
    assert len(st["looks"]) == sw.KEEP_WINDOWS and all(n <= 4 for n, _sums in st["looks"]) and len(st["votes"]) == sw.KEEP_WINDOWS * 4


# ── what everything since says together ──────────────────────────────────────

def _settled(window=4):
    st = sw.fresh(window)
    st["calm"] = sw.SETTLED_WINDOWS * window
    return st


def test_until_it_is_settled_a_device_is_as_it_is_without_this():
    st = sw.fresh(4)
    assert sw.floor(st, {"main": -60.0, "upper": -90.0}, "upper", 6.0) is None
    assert sw.allows(st, "Den", "Loft") is True


def test_one_swing_does_not_change_the_floor_and_a_wrong_one_is_put_right():
    st = _settled()
    for _ in range(20):
        assert sw.floor(st, {"main": -70.0, "upper": -73.0}, "main", 6.0) == "main"
    for _ in range(3):              # three polls far louder upstairs: on their own they would have been a floor change
        assert sw.floor(st, {"main": -72.0, "upper": -63.0}, "main", 6.0) == "main"
    # The other way round: shown upstairs by some swing long ago, the main floor 3 dB louder on average. One look would
    # need 6 dB; all of them together need less the more there are.
    st, got = _settled(), []
    for _ in range(60):
        got.append(sw.floor(st, {"main": -70.0, "upper": -73.0}, "upper", 6.0))
    assert got[0] == "upper" and got[-1] == "main" and _changes(got) == 1 and got.index("main") >= 8
    # And whatever was heard before, two windows of a clear lead are enough: a move its signal did not show.
    st = _settled()
    for _ in range(60):
        assert sw.floor(st, {"main": -70.0, "upper": -90.0}, "main", 6.0) == "main"
    got = [sw.floor(st, {"main": -75.0, "upper": -68.0}, "main", 6.0) for _ in range(16)]
    assert got.index("upper") < (sw.RECENT_WINDOWS + 1) * 4
    # A floor a hair louder than the one it is on is no reason to change it.
    st = _settled()
    assert {sw.floor(st, {"main": -70.0, "upper": -71.5}, "upper", 6.0) for _ in range(500)} == {"upper"}


def test_a_new_room_has_to_lead_by_more_than_chance_and_a_new_floors_rooms_start_level():
    st = _settled()
    for room in ["Den", "Hall"] * 12 + ["Hall"] * 2:
        sw.vote(st, room)
    assert sw.allows(st, "Den", "Hall") is False            # half and half: a wall it lies beside
    for _ in range(sw.VOTE_WINDOWS * 4 - 2):
        sw.vote(st, "Hall")
    assert sw.allows(st, "Den", "Hall") is True             # never held longer than this
    st = _settled()
    for _ in range(20):
        sw.vote(st, "Loft")
    while sw.floor(st, {"main": -70.0, "upper": -75.0}, "upper", 6.0) != "main":
        pass
    for _ in range(4):
        sw.vote(st, "Den")
    assert sw.allows(st, "Loft", "Den") is True


def test_after_a_gap_the_first_readings_say_whether_it_is_where_it_was():
    rng, st = random.Random(4), sw.fresh(4)
    _feed(st, 40, rng)
    assert sw.same_as_before(st, {"a": -63.0, "b": -70.0}, NOISE) is True
    assert sw.same_as_before(st, {"a": -85.0, "b": -55.0}, NOISE) is False
    assert sw.same_as_before(st, {"new": -70.0}, NOISE) is False     # nothing to compare with
    assert sw.same_as_before(None, {"a": -63.0}, NOISE) is False and sw.same_as_before(sw.fresh(4), {"a": -63.0}, NOISE) is False
