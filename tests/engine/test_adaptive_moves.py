# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Adaptive Learning counts moves between rooms again (presence_coordinator._adaptive_move).

Two limits cancelled each other: a move was added only at the poll a room changed, beside an observation, and an
observation wants the device two minutes in its room. No move had been counted since the two minutes came in, and its
"usual moves" ran on the counts from before (2026-12-14).
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from padspan_engine import presence_coordinator as PC
from padspan_engine.const import DATA_ADAPTIVE, DATA_SETTINGS, DOMAIN

POLL = 10.0


class House:
    """A coordinator with just what a move needs, walked room by room on its own clock."""

    def __init__(self, bad=(), empty=()) -> None:
        self.moves: list[tuple[str, str]] = []
        self.bounces: list[tuple[str, str]] = []
        self.saves = self.asked = 0
        self.empty = set(empty)
        c = self.c = object.__new__(PC.PresenceCoordinator)
        store = SimpleNamespace(record_transition=lambda a, b: self.moves.append((a, b)),
                                record_bounce=lambda a, b: self.bounces.append((a, b)))
        c.engine = SimpleNamespace(data={DOMAIN: {DATA_ADAPTIVE: store}})
        c._room_dwell_start, c._adaptive_settled, c._adaptive_look, c._stay_did = {}, {}, {}, []
        c._learned_ok = lambda room: room not in bad
        def sensor(room):
            self.asked += 1
            return False if room in self.empty else None
        c._room_corroborated = sensor
        c._adaptive_saved = lambda ad: setattr(self, "saves", self.saves + 1)
        self.t, self.room = 1000.0, None

    def stay(self, room: str, seconds: float) -> "House":
        if room != self.room:
            if self.room is not None:
                self.c._room_dwell_start["k"] = self.t           # as _smooth_room sets it at a change
            self.room = room
        end = self.t + seconds
        while self.t < end:
            self.c._adaptive_move("k", room, self.t)
            self.t += POLL
        return self

    def gone(self, seconds: float) -> "House":
        self.t += seconds
        return self


def test_a_move_counts_once_when_the_device_has_settled():
    h = House().stay("Kitchen", 600).stay("Office", 110)
    assert h.moves == [], "two minutes are not up yet"
    h.stay("Office", 600)
    assert h.moves == [("Kitchen", "Office")] and h.saves == 1
    h.stay("Kitchen", 300)
    assert h.moves == [("Kitchen", "Office"), ("Office", "Kitchen")]


def test_six_moves_are_six_counts():
    h = House()
    for _ in range(3):
        h.stay("Kitchen", 400).stay("Office", 400)
    assert len(h.moves) == 5 and h.stay("Kitchen", 400).moves.count(("Office", "Kitchen")) == 3


def test_flicker_between_two_rooms_is_never_a_usual_move():
    h = House().stay("Kitchen", 600)
    for _ in range(40):
        h.stay("Office", 30).stay("Kitchen", 30)
    assert h.moves == [] and h.bounces == [("Kitchen", "Office")] * 40, "flicker, counted as that"


def test_an_errand_of_a_minute_or_two_is_neither():
    h = House().stay("Kitchen", 600)
    for s in (60, 90, 110):
        h.stay("Bath", s).stay("Kitchen", 600)
    assert h.moves == [] and h.bounces == []


def test_the_room_passed_through_is_not_where_it_went():
    assert House().stay("Kitchen", 600).stay("Hall", 30).stay("Office", 300).moves == [("Kitchen", "Office")]


def test_away_and_back_elsewhere_is_no_move():
    h = House().stay("Kitchen", 600).gone(3 * 3600).stay("Office", 600)
    assert h.moves == []
    assert h.stay("Kitchen", 300).moves == [("Office", "Kitchen")], "the next real one counts"


def test_rooms_padspan_is_wrong_about_or_that_are_empty_count_nothing():
    assert House(bad={"Office"}).stay("Kitchen", 600).stay("Office", 600).stay("Kitchen", 600).moves == []
    assert House(empty={"Office"}).stay("Kitchen", 600).stay("Office", 600).moves == []


def test_a_motion_sensor_gone_quiet_is_asked_again_not_taken_for_an_answer():
    """Somebody sat down: the sensor has cleared when the two minutes are up, and goes on again later."""
    h = House(empty={"Office"}).stay("Kitchen", 600).stay("Office", 200)
    assert h.moves == [] and 1 < h.asked <= 4, "asked again, at most every half minute"
    h.empty.clear()
    assert h.stay("Office", 60).moves == [("Kitchen", "Office")]
    n = h.asked
    assert h.stay("Office", 1800).moves == [("Kitchen", "Office")] and h.asked == n, "counted once, then left alone"


class Heard:
    """The whole smoothing of one device between two receivers, on a clock of its own. It keeps each move that is
    counted."""

    IN_KITCHEN = {"kitchen_radio": -55.0, "office_radio": -85.0}
    IN_OFFICE = {"kitchen_radio": -85.0, "office_radio": -55.0}

    def __init__(self, votes: tuple[int, int] = (4, 3), every: float = POLL) -> None:
        """`votes` is how many polls vote and how many votes show a room. `every` is the time between two polls."""
        self.moves: list[tuple[str, str]] = []
        store = SimpleNamespace(record_transition=lambda a, b: self.moves.append((a, b)), record_bounce=lambda a, b: None,
                                observe=lambda *_a: None, maturity=lambda: 0.0)
        engine = MagicMock()
        engine.data = {DOMAIN: {DATA_ADAPTIVE: store, DATA_SETTINGS: SimpleNamespace(data={"adaptive_learning_enabled": True})}}
        c = self.c = PC.PresenceCoordinator(engine)
        c._pending_room_changes, c._known_objs = [], {"k": {"identified": True}}
        self.t, self.votes, self.every = 1000.0, votes, every

    def poll(self, readings: dict[str, float]) -> str | None:
        self.t += self.every
        return self.c._smooth_room("k", "k", {"k": dict(readings)}, {"kitchen_radio": "Kitchen", "office_radio": "Office"},
                                   *self.votes, now=self.t)

    def until(self, readings: dict[str, float], room: str) -> None:
        for _ in range(60):
            if self.poll(readings) == room:
                return
        raise AssertionError(f"the device was never shown in {room}")


def test_the_caller_never_counts_a_poll_that_did_not_hear_the_device():
    """One that is away stays listed in its last room with its old votes: those polls are no stay there."""
    h = Heard()
    h.until(h.IN_KITCHEN, "Kitchen")
    for _ in range(60):
        h.poll(h.IN_KITCHEN)
    h.until(h.IN_OFFICE, "Office")
    for _ in range(3):
        h.poll(h.IN_OFFICE)
    for _ in range(60):
        assert h.poll({}) == "Office" and h.c._room_confidence["k"] >= 0.7, "still shown there, by its old votes"
    assert h.moves == [], "ten minutes of silence in the Office are no stay in it"
    h.poll(h.IN_OFFICE)
    assert h.moves == [("Kitchen", "Office")], "heard there again"


def test_the_caller_never_counts_a_poll_whose_room_has_few_votes():
    """With 40 votes and a poll each 30 seconds, a room is shown at about half of the votes. A stay counts from 28
    votes on, also when the two minutes are up before that."""
    h = Heard(votes=(40, 21), every=30.0)
    for _ in range(60):
        h.poll(h.IN_KITCHEN)
    h.until(h.IN_OFFICE, "Office")
    shown, unsure = h.t, 0
    while not h.moves and h.t - shown < 1200:
        h.poll(h.IN_OFFICE)
        if not h.moves and h.t - shown >= PC.ADAPTIVE_DWELL_S:
            assert h.c._room_confidence["k"] < 0.7
            unsure += 1
    assert h.moves == [("Kitchen", "Office")] and h.c._room_confidence["k"] >= 0.7
    assert unsure, "no poll was past the two minutes with few votes, so the case proved nothing"


@pytest.mark.parametrize("known, counted", [({"identified": True}, [("Kitchen", "Office")]), ({}, [])])
def test_the_caller_counts_a_move_of_an_identified_device_and_none_of_an_unknown_one(known, counted):
    """The moves of an unknown phone that passes by teach nothing about the house."""
    h = Heard()
    h.c._known_objs = {"k": known}
    for _ in range(60):
        h.poll(h.IN_KITCHEN)
    h.until(h.IN_OFFICE, "Office")
    for _ in range(60):
        h.poll(h.IN_OFFICE)
    assert h.moves == counted


@pytest.mark.parametrize("limit", [PC.ADAPTIVE_DWELL_S, 45.0])
def test_the_two_limits_are_one_number(monkeypatch, limit):
    """What an observation wants and what a move wants can't drift apart and cancel again."""
    monkeypatch.setattr(PC, "ADAPTIVE_DWELL_S", limit)
    h = House().stay("Kitchen", 600)
    h.c._adaptive_last_vec = {}
    changed = h.c._room_dwell_start["k"] = h.t
    first: dict[str, float] = {}
    for second in range(300):
        if h.c._adaptive_obs_quality_ok("k", "Office", {"office_radio": -55.0}, changed + second):
            first.setdefault("observation", second)
        h.c._adaptive_move("k", "Office", changed + second)
        if h.moves:
            first.setdefault("move", second)
    assert first == {"observation": limit, "move": limit}
