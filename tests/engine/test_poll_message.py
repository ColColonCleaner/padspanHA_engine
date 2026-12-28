# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The POLL message: each field from the solver's values after one poll (poll_message.py, contract/messages.py).

Each case is new. The legacy entities and the features at a poll's end read the solver in Home Assistant's process.
In the engine the bridge reads the same values from this message. A stand-in solver holds made-up values, so each
case holds one field against the value that it came from.
"""
from __future__ import annotations

import copy
import json
from datetime import timedelta
from functools import partial
from types import SimpleNamespace

import pytest

from padspan_engine import codec, poll_message
from padspan_engine import quiet_errors as Q
from padspan_engine.contract import messages

BLUE = "ble:02:00:00:5A:5A:11"
GREEN = "ble:02:00:00:5A:5A:12"
STRANGER = "ble:02:00:00:5A:5A:13"
NO_LABEL = "ble:02:00:00:5A:5A:14"


class Solver:
    """The values and the two methods of the solver that the message reads, with made-up content."""

    def __init__(self, ok: bool = True) -> None:
        self.last_update_success = ok
        self.update_interval = timedelta(seconds=2.5)
        self.data = {
            BLUE: {"user_label": "Blue Tag", "room": "Den", "room_scores": {"Den": 0.9, "Hall": 0.1}},
            GREEN: {"user_label": "Green Tag", "room": ""},
            STRANGER: {"room": "Hall"},
            NO_LABEL: {"user_label": "", "room": ""},
            "__scanner_health__": {"02:00:00:5A:5A:F1": {"ok": True}},
        }
        self.poll_end = {
            "present": [BLUE, STRANGER],
            "candidates": {BLUE: {"candidate": "Den", "source": "rssi"}, GREEN: {"candidate": None, "source": None},
                           STRANGER: {"candidate": "", "source": "rssi"}, NO_LABEL: {"candidate": 3},
                           "ble:02:00:00:5A:5A:15": "Hall"},
            "receiver_rooms": ["Den", "Hall"],
        }
        self.last_object_counts = {"ble": 3, "ibeacon": 0}
        self.radio_names = {"02:00:00:5A:5A:F1": "Den receiver"}
        self.held: dict[str, str] = {GREEN: "Hall"}
        self.asked: list[tuple[str, float]] = []

    def room_reason(self, key: str) -> dict:
        return {"votes_won": 2, "votes_needed": 3, "for": key}

    def held_room(self, key: str, hold_s: float) -> str:
        self.asked.append((key, hold_s))
        return self.held.get(key, "")


def _feed(*addresses: str) -> SimpleNamespace:
    return SimpleNamespace(unfollowed=list(addresses))


def test_a_poll_that_is_ok_gives_each_field_from_the_solver() -> None:
    solver = Solver()
    message = poll_message.build(solver, _feed("02:00:00:5A:5A:21"), {"hold_last_room_s": 30}, 7)
    assert (message.number, message.ok, message.interval_s) == (7, True, 2.5)
    assert message.result is solver.data, "the result is the solver's data whole"
    assert message.present == [BLUE, STRANGER] and message.receiver_rooms == ["Den", "Hall"]
    assert message.candidates == {BLUE: "Den"}
    assert message.counts == {"ble": 3, "ibeacon": 0} and message.radio_names == {"02:00:00:5A:5A:F1": "Den receiver"}
    assert message.reasons == {BLUE: {"votes_won": 2, "votes_needed": 3, "for": BLUE, "room_held": False},
                               GREEN: {"votes_won": 2, "votes_needed": 3, "for": GREEN, "room_held": True}}
    assert message.unfollowed == ["02:00:00:5A:5A:21"]


def test_the_message_reads_the_solver_and_changes_nothing_of_it() -> None:
    solver = Solver()
    before = copy.deepcopy({name: value for name, value in vars(solver).items() if name != "asked"})
    message = poll_message.build(solver, None, {"hold_last_room_s": 30}, 1)
    after = {name: value for name, value in vars(solver).items() if name != "asked"}
    assert after == before
    # The copies of the values are the message's own: a later change of the solver's values leaves them.
    solver.poll_end["present"].append(GREEN)
    solver.last_object_counts["ble"] = 9
    solver.radio_names.clear()
    assert message.present == [BLUE, STRANGER] and message.counts["ble"] == 3 and message.radio_names


def test_a_poll_that_is_not_ok_gives_the_number_the_interval_the_names_and_the_addresses_alone() -> None:
    """The bridge keeps the result before. The legacy features at a poll's end did not run for a poll that failed."""
    solver = Solver(ok=False)
    feed = _feed("02:00:00:5A:5A:22")
    message = poll_message.build(solver, feed, {"hold_last_room_s": 30}, 3)
    assert message == messages.Poll(number=3, ok=False, interval_s=2.5, radio_names={"02:00:00:5A:5A:F1": "Den receiver"},
                                    unfollowed=["02:00:00:5A:5A:22"])
    assert message.result is None and solver.asked == [] and feed.unfollowed == []


def test_an_interval_that_the_solver_does_not_hold_is_five_seconds() -> None:
    solver = Solver()
    solver.update_interval = None
    assert poll_message.build(solver, None, {}, 1).interval_s == 5.0


def test_the_reasons_name_each_object_with_a_label_alone() -> None:
    """Only an object with a `user_label` has an entity, so only such an object has a reason."""
    solver = Solver()
    solver.data[STRANGER]["user_label"] = None
    solver.data["__scanner_health__"]["user_label"] = ""
    solver.data["ble:02:00:00:5A:5A:16"] = "no object"
    assert sorted(poll_message.build(solver, None, {}, 1).reasons) == [BLUE, GREEN]


def test_room_held_is_false_while_the_hold_is_off() -> None:
    for settings in (None, {}, {"hold_last_room_s": 0}, {"hold_last_room_s": 0.0}, {"hold_last_room_s": "no number"}):
        solver = Solver()
        reasons = poll_message.build(solver, None, settings, 1).reasons
        assert reasons[GREEN]["room_held"] is False and solver.asked == [], settings


def test_room_held_is_false_for_an_object_with_a_room() -> None:
    solver = Solver()
    solver.held[BLUE] = "Hall"
    reasons = poll_message.build(solver, None, {"hold_last_room_s": 30}, 1).reasons
    assert reasons[BLUE]["room_held"] is False and (BLUE, 30.0) not in solver.asked


def test_room_held_is_the_solvers_held_room_for_an_object_with_no_room() -> None:
    solver = Solver()
    reasons = poll_message.build(solver, None, {"hold_last_room_s": 45}, 1).reasons
    assert reasons[GREEN]["room_held"] is True and solver.asked == [(GREEN, 45.0)]
    solver = Solver()
    solver.held.clear()
    reasons = poll_message.build(solver, None, {"hold_last_room_s": 45}, 1).reasons
    assert reasons[GREEN]["room_held"] is False and solver.asked == [(GREEN, 45.0)]


def test_a_candidate_entry_with_no_room_is_left_out() -> None:
    """A room that is null, empty or no text, and an entry that is no object, give no candidate."""
    solver = Solver()
    candidates = poll_message.build(solver, None, {}, 1).candidates
    assert candidates == {BLUE: "Den"}
    solver.poll_end["candidates"][GREEN] = {"candidate": "Hall"}
    assert poll_message.build(solver, None, {}, 1).candidates == {BLUE: "Den", GREEN: "Hall"}


def test_a_solver_with_no_poll_end_yet_gives_empty_lists() -> None:
    solver = Solver()
    del solver.poll_end
    message = poll_message.build(solver, None, {}, 1)
    assert (message.present, message.candidates, message.receiver_rooms) == ([], {}, [])


def test_the_list_unfollowed_is_given_once_and_then_empty() -> None:
    """The list empties in place: a subscription record of the feed appends to that list object."""
    feed = _feed("02:00:00:5A:5A:23", "02:00:00:5A:5A:24")
    held = feed.unfollowed
    ends = partial(held.append, "02:00:00:5A:5A:25")
    first = poll_message.build(Solver(), feed, {}, 1)
    assert first.unfollowed == ["02:00:00:5A:5A:23", "02:00:00:5A:5A:24"] and feed.unfollowed == [] and feed.unfollowed is held
    assert poll_message.build(Solver(), feed, {}, 2).unfollowed == []
    ends()
    assert poll_message.build(Solver(ok=False), feed, {}, 3).unfollowed == ["02:00:00:5A:5A:25"] and held == []


def test_a_fault_in_the_build_leaves_each_address_in_the_list() -> None:
    solver = Solver()
    solver.last_object_counts = 5           # no table of counts, so the build stops
    feed = _feed("02:00:00:5A:5A:26")
    with pytest.raises(TypeError):
        poll_message.build(solver, feed, {}, 1)
    assert feed.unfollowed == ["02:00:00:5A:5A:26"]


def test_a_fault_for_one_object_costs_that_objects_value_alone() -> None:
    """The legacy entity caught a fault of `room_reason` and a fault of `held_room` for its own object, and counted
    each one. The message does the same for each object, so the other objects keep their reasons."""
    solver = Solver()
    real_reason, real_held = solver.room_reason, solver.held_room

    def reason_fails_for_blue(key: str) -> dict:
        if key == BLUE:
            raise RuntimeError("made-up fault")
        return real_reason(key)

    def held_fails_for_green(key: str, hold_s: float) -> str:
        if key == GREEN:
            raise RuntimeError("made-up fault")
        return real_held(key, hold_s)
    solver.room_reason, solver.held_room = reason_fails_for_blue, held_fails_for_green
    message = poll_message.build(solver, None, {"hold_last_room_s": 30}, 1)
    assert message.reasons == {BLUE: {"room_held": False},
                               GREEN: {"votes_won": 2, "votes_needed": 3, "for": GREEN, "room_held": False}}
    assert (Q.COUNTS["poll_message:room_reason"], Q.COUNTS["poll_message:room_held"]) == (1, 1)
    assert message.result is solver.data and message.present == [BLUE, STRANGER]


def test_the_message_crosses_the_pipe_and_a_reader_makes_it_again() -> None:
    message = poll_message.build(Solver(), _feed("02:00:00:5A:5A:27"), {"hold_last_room_s": 30}, 4)
    payload = codec.loads(codec.dumps(messages.to_dict(message)))
    assert payload == json.loads(json.dumps(messages.to_dict(message)))
    again = messages.from_dict(messages.Poll, payload)
    assert again == message
    # An older reader fills each field that it does not get from the default.
    assert messages.from_dict(messages.Poll, {"number": 1, "ok": False}) == messages.Poll(number=1, ok=False)
    assert messages.Poll in messages.MESSAGES
