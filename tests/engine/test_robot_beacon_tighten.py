# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Tightening's rules (robot_beacon_tighten.py, pure): the room's floor decided on its own, and the robot's room
corrections with their minimum data, cap, fade, held-out check and closed counter words.

2026-11-29, the owner: the robot's readings feed corrections into positioning: the floor decided separately from
the room, plus per-room corrections from the robot's stops; off by default, with undo; calibration untouched.

The records are robot_beacon_world's (the shape robot_beacon.py writes, every gate passing) in its small house:
Kitchen (0-4 x 0-3), Hall (4-8 x 0-3) and Office (0-5 x 3-6) on "main".
"""

from __future__ import annotations

import pytest
from padspan_engine import robot_beacon_tighten as T


# ── 1. the room's floor ───────────────────────────────────────────────────────

def _run(steps, state=None):
    out = []
    for base, top1 in steps:
        fl, state = T.room_floor_step(state, base, top1)
        out.append(fl)
    return out, state


def test_the_first_answer_is_the_solves_floor():
    fl, st = T.room_floor_step(None, "upper", {"upper": -70.0, "main": -80.0})
    assert fl == "upper" and st == {"floor": "upper", "prior": None, "n": 0}


def test_the_stairwell_case_stays_on_its_floor():
    """The owner's Entry: the solve went upstairs on two stairwell receivers about 3.4 dB louder than the Entry's
    own floor's best (deep dig §2.1: -75.1 against -78.5). The room's floor stays on the floor it was on."""
    steps = [("main", {"main": -78.5, "upper": -79.0})] + [("upper", {"upper": -75.1, "main": -78.5})] * 20
    out, st = _run(steps)
    assert out == ["main"] * 21 and st["prior"] is None


def test_a_floor_takes_it_only_on_8_db_held_for_2_polls_with_the_solve_there_too():
    start = [("main", {"main": -70.0, "upper": -85.0})]
    # 7.9 dB is not enough, however long.
    out, _ = _run(start + [("upper", {"upper": -70.0, "main": -77.9})] * 6)
    assert set(out) == {"main"}
    # 8 dB for one poll is not enough; the second poll takes it.
    out, st = _run(start + [("upper", {"upper": -70.0, "main": -78.0})] * 2)
    assert out == ["main", "main", "upper"] and st == {"floor": "upper", "prior": "main", "n": 0}
    # A lead the solve does not share (its floor still main) never moves it.
    out, _ = _run(start + [("main", {"upper": -60.0, "main": -78.0})] * 4)
    assert set(out) == {"main"}
    # A broken run starts again.
    out, _ = _run(start + [("upper", {"upper": -70.0, "main": -78.0}), ("upper", {"upper": -70.0, "main": -75.0}),
                           ("upper", {"upper": -70.0, "main": -78.0})])
    assert set(out) == {"main"}


def test_a_taken_floor_is_given_back_below_4_db_for_2_polls_or_when_the_solve_leaves():
    up = [("main", {"main": -70.0, "upper": -85.0})] + [("upper", {"upper": -68.0, "main": -80.0})] * 2
    _, st = _run(up)
    assert st["floor"] == "upper"
    # A real visit upstairs keeps it on 4.5 dB.
    out, st2 = _run([("upper", {"upper": -70.0, "main": -74.5})] * 8, st)
    assert set(out) == {"upper"} and st2["prior"] == "main"
    # Below 4 dB: one poll holds, the second gives it back.
    out, st3 = _run([("upper", {"upper": -70.0, "main": -73.9})] * 2, st)
    assert out == ["upper", "main"] and st3 == {"floor": "main", "prior": None, "n": 0}
    # The solve's floor back on main, however loud upstairs: given back after 2 polls.
    out, _ = _run([("main", {"upper": -60.0, "main": -80.0})] * 2, st)
    assert out == ["upper", "main"]
    # Main unheard: held upstairs.
    out, _ = _run([("upper", {"upper": -70.0})] * 4, st)
    assert set(out) == {"upper"}


def test_a_likely_real_office_visit_goes_upstairs():
    """The owner's one likely-real visit upstairs led by +10.5 dB on the strongest receiver (deep dig §2.1)."""
    out, _ = _run([("main", {"main": -72.0, "upper": -80.0})] + [("upper", {"upper": -66.0, "main": -76.5})] * 5)
    assert out[2:] == ["upper"] * 4


def test_an_outdoor_floor_follows_the_solve_as_before():
    out = lambda f: f == "__outside__"  # noqa: E731
    fl, st = T.room_floor_step({"floor": "main", "prior": None, "n": 0}, "__outside__", {"main": -60.0}, out)
    assert fl == "__outside__" and st["prior"] is None
    fl, _ = T.room_floor_step(st, "main", {"main": -60.0}, out)
    assert fl == "main"


@pytest.mark.parametrize("gain, word", [(-0.3, "worse"), (-0.2, "same"), (0.2, "same"), (0.25, "closer"),
                                        (0.99, "closer"), (1.0, "closer_1m")])
def test_the_counter_buckets(gain, word):
    assert T.bucket({"all": {"n": 3, "gain_m": gain}}) == word
    assert T.bucket({"all": {"n": 2, "gain_m": gain}}) is None
    assert T.bucket({"all": None}) is None
