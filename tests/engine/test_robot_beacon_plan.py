# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The Beacon improvement program's plan (robot_beacon_plan.py, contracts §21.2.1).

- cells and the reached-floor raster;
- where a pause is allowed (the wall proxy, boundaries, the dock, stairs);
- the survey: about one cell per 5 m², at least two a room, deterministic,
  append-only, never next to another record;
- the probe value's six terms;
- the owner's 30 % budget, at its edge and as a property over random cleans;
- the forecast and every rule of the pick;
- the same on the owner's real P10 (skipped unless PADSPAN_P10_DATA is set).
"""

from __future__ import annotations

import builtins
import datetime
import inspect
import io
import os
import random
import time

import pytest

from padspan_engine import robot_beacon_plan as P
from padspan_engine import subzones


def test_a_floor_id_with_a_colon_survives_the_round_trip():
    cid = P.cell_of("house:upper", 1.3, 2.2)
    assert cid == "house:upper:2:4" and P.cell_centre(cid) == ("house:upper", 1.25, 2.25)


def test_the_raster_marks_the_line_between_samples_up_to_1_m_apart_and_not_beyond():
    near = P.raster_add(set(), [(0.125, 0.125), (1.125, 0.125)])
    far = P.raster_add(set(), [(0.125, 0.125), (1.225, 0.125)])
    assert {(i, 0) for i in range(5)} <= near, "1 m apart: driven, every cell between marked"
    assert (2, 0) not in far and (4, 0) in far and (0, 0) in far, "1.1 m apart: only the two ends"


def test_the_raster_is_the_track_widened_by_the_robots_half_width():
    on = P.raster_add(set(), [(0.0, 0.375 - 0.169), (1.0, 0.375 - 0.169)])
    off = P.raster_add(set(), [(0.0, 0.375 - 0.171), (1.0, 0.375 - 0.171)])
    assert (3, 1) in on and (3, 1) not in off, "a raster cell is reached when its centre was under the robot"
    assert (3, 0) in on and (3, 0) in off


def test_raster_add_returns_a_new_set_and_keeps_the_old_cells():
    old = {(40, 40)}
    new = P.raster_add(old, [(0.1, 0.1)])
    assert old == {(40, 40)} and (40, 40) in new and (0, 0) in new


# ── the budget ───────────────────────────────────────────────────────────────

def test_the_first_pause_waits_for_350_s_of_cleaning():
    assert P.budget_ok(0, 350.0) and not P.budget_ok(0, 349.0)
    assert P.budget_ok(105.0, 700.0) and not P.budget_ok(105.1, 700.0)
    assert (P.PAUSE_S, P.RESUME_ALLOW_S, P.BUDGET_SHARE) == (90.0, 15.0, 0.30)


@pytest.mark.parametrize("seed", range(40))
def test_pauses_made_by_the_rule_never_pass_30_percent_of_the_cleaning_time(seed):
    """Random cleans: lengths, Pause taking up to 15 s to show, Resume up to 15 s,
    Skips and early ends. The engine resumes PAUSE_S after Pause was sent, so a
    pause (Pause sent to Cleaning seen) lasts at most PAUSE_S + RESUME_ALLOW_S."""
    rng = random.Random(seed)
    for _clean in range(50):
        length = rng.uniform(60, 5400)
        cleaning = pauses = t = 0.0
        while t < length:
            if P.budget_ok(pauses, cleaning) and rng.random() < 0.2:
                listen = P.PAUSE_S if rng.random() > 0.2 else rng.uniform(0, P.PAUSE_S)       # a Skip
                took = listen + rng.uniform(0, P.RESUME_ALLOW_S)
                if t + took > length and rng.random() < 0.5:                                  # the clean ends
                    took = rng.uniform(0, took)
                pauses += took
                t += took
            else:
                dt = rng.uniform(0.5, 30)
                cleaning += dt
                t += dt
            assert pauses <= P.BUDGET_SHARE * cleaning + 1e-9, (seed, pauses, cleaning)


def test_planned_and_the_forecast():
    assert P.planned(None) == 0
    assert P.planned(1050.0) == 3 and P.planned(10_000.0) == 28
    assert P.planned(349.0) == 0
    assert P.forecast_s([900.0, 1200.0, 600.0, 3000.0], 50.0) == 1200.0, "the median of the last 3"
    assert P.forecast_s([], 30.0) == pytest.approx(1200.0), "30 m² at 1.5 m² a minute"
    assert P.forecast_s([], None) is None and P.forecast_s([], 0) is None


def test_the_30_percent_is_reached_on_a_101_minute_clean():
    """The limits worked together, not each alone: pauses taken whenever the budget allows reach what `planned` says and
    fill the 30 %, to within one pause. (A fixed 3 sat on top of the budget and this clean got 4.5 %.)"""
    made, cleaning = 0, 6060.0
    for minute in range(102):
        while P.budget_ok(made * (P.PAUSE_S + P.RESUME_ALLOW_S), minute * 60.0):
            made += 1
    assert made == P.planned(cleaning) == 17
    assert 0.30 - (P.PAUSE_S + P.RESUME_ALLOW_S) / cleaning <= made * (P.PAUSE_S + P.RESUME_ALLOW_S) / cleaning <= 0.30


def test_every_why_word_is_in_the_closed_list():
    assert set(P.WHY) == {"no_cell", "apart", "spent", "recent", "not_new", "wait_survey", "wait_turn",
                          "low_value"}
    assert P.STREAMS == ("survey", "probe", "revisit", "reference")


# ── stairs, floors and the reference ─────────────────────────────────────────

def test_stairs_to_another_floor_count_and_steps_within_the_floor_do_not():
    pieces = {"a": {"floor_id": "main", "x_m": 1.0, "y_m": 1.0, "rotation": 0,
                    "recipe": {"kind": "stairs", "width_m": 1.0, "depth_m": 2.0, "params": {"to_floor": "upper"}}},
              "b": {"floor_id": "main", "x_m": 5.0, "y_m": 1.0, "rotation": 0,
                    "recipe": {"kind": "stairs", "width_m": 1.0, "depth_m": 0.5, "params": {"to_floor": "main"}}},
              "c": {"floor_id": "upper", "x_m": 1.0, "y_m": 1.0, "recipe": {"kind": "stairs", "params": {}}},
              "d": {"floor_id": "main", "x_m": 1.0, "y_m": 1.0, "recipe": {"kind": "sofa"}}}
    assert P.stairs_of(pieces, "main") == [subzones.piece_footprint(pieces["a"])]
    assert P.stairs_of(list(pieces.values()), "main") == [subzones.piece_footprint(pieces["a"])]


def test_recent_xy_is_the_last_three_outings_pauses():
    outs = [{"pauses": [[float(i), 0.0]]} for i in range(5)]
    assert P.recent_xy(outs) == [[2.0, 0.0], [3.0, 0.0], [4.0, 0.0]]


# ── no clock and no file ─────────────────────────────────────────────────────

def refuse_clocks_and_files(patch) -> None:
    """Makes each clock read of `time` and `datetime` and each open of a file raise, until the patch ends."""
    def _refuse(name):
        def _raise(*_args, **_kw):
            raise AssertionError(f"a call of {name}")
        return _raise

    for name in ("time", "time_ns", "monotonic", "monotonic_ns", "perf_counter", "perf_counter_ns", "process_time",
                 "process_time_ns", "localtime", "gmtime", "ctime", "strftime"):
        patch.setattr(time, name, _refuse(f"time.{name}"))
    for kind, reads in ((datetime.datetime, ("now", "utcnow", "today")), (datetime.date, ("today",))):
        patch.setattr(datetime, kind.__name__, type(kind.__name__, (kind,), {
            read: staticmethod(_refuse(f"datetime.{kind.__name__}.{read}")) for read in reads}))
    for module in (builtins, io, os):
        patch.setattr(module, "open", _refuse(f"{module.__name__}.open"))


def public_functions(module) -> set[str]:
    """Each function that the module defines under a public name."""
    return {name for name, value in vars(module).items()
            if inspect.isfunction(value) and value.__module__ == module.__name__ and not name.startswith("_")}


def _calls() -> dict:
    """One call or more of each public function of the plan, on a made-up house: a den and a hall on the ground floor, a
    loft above the den, a stair in the hall and a floor that the robot reached whole."""
    rooms = {"Den": {"type": "poly", "floor_id": "main", "points_m": [[0, 0], [4, 0], [4, 4], [0, 4]]},
             "Hall": {"type": "poly", "floor_id": "main", "points_m": [[4, 0], [8, 0], [8, 4], [4, 4]]},
             "Loft": {"type": "poly", "floor_id": "upper", "points_m": [[0, 0], [4, 0], [4, 4], [0, 4]]}}
    pieces = {"a": {"floor_id": "main", "x_m": 7.5, "y_m": 3.5, "rotation": 0,
                    "recipe": {"kind": "stairs", "width_m": 1.0, "depth_m": 1.0, "params": {"to_floor": "upper"}}}}
    lanes = [[(x / 2, y / 4) for x in range(17)] for y in range(17)]
    reached, stairs, dock = P.raster_add_tracks(set(), lanes), P.stairs_of(pieces, "main"), (0.2, 0.2)
    cells = P.candidates("main", reached, rooms, dock, stairs)
    survey = P.extend_survey([], cells, [], P.room_areas(reached, rooms, "main"), "first")
    probe = next(c for c in cells if all((c["x_m"] - s["x_m"]) ** 2 + (c["y_m"] - s["y_m"]) ** 2 > 1 for s in survey))
    far = max(cells, key=lambda c: (c["x_m"] - probe["x_m"]) ** 2 + (c["y_m"] - probe["y_m"]) ** 2)
    visits = {survey[0]["id"]: [{"a": 10.0, "ts": 1_790_000_000.0}, {"a": 200.0, "hour": 9}]}
    ctx = {"floor_id": "main", "rooms_flat": rooms, "room_rw": {"Den": [3, 1]}, "overlap": P.overlap(rooms, "main"),
           "stairs": stairs, "records_xy": [[1.0, 1.0]], "visits": visits, "utc_offset_s": 3600.0}
    state = {"scope": "house", "level": "heavy", "now": 1_790_100_000.0, "cleaning_s": 900.0, "forecast_s": 3000.0,
             "pauses": [], "recent": [], "survey": survey, "visits": visits, "reference": {}, "area": cells, "ctx": ctx}
    second = {**state, "pauses": [{"x_m": far["x_m"], "y_m": far["y_m"], "stream": "survey", "new": True}]}
    return {
        "cell_of": lambda: P.cell_of("main", 1.3, 2.2),
        "cell_centre": lambda: P.cell_centre("main:2:4"),
        "raster_add": lambda: P.raster_add(set(), lanes[0]),
        "raster_add_tracks": lambda: P.raster_add_tracks(set(), lanes),
        "eligible": lambda: [P.eligible(cid, reached, rooms, dock, stairs) for cid in (probe["id"], "main:0:0", "main:40:40")],
        "candidates": lambda: P.candidates("main", reached, rooms, dock, stairs),
        "room_areas": lambda: P.room_areas(reached, rooms, "main"),
        "overlap": lambda: P.overlap(rooms, "main"),
        "stairs_of": lambda: P.stairs_of(pieces, "main"),
        "reference_cell": lambda: P.reference_cell(cells, stairs),
        "extend_survey": lambda: P.extend_survey(survey[:1], cells, [(2.0, 2.0)], {"Den": 16.0, "Hall": 16.0}, "second"),
        "value": lambda: [P.value(cell, ctx) for cell in (probe, survey[0])],
        "budget_ok": lambda: P.budget_ok(105.0, 700.0),
        "planned": lambda: P.planned(3000.0),
        "forecast_s": lambda: [P.forecast_s([900.0, 1200.0, 600.0], None), P.forecast_s([], 30.0)],
        "pick": lambda: [P.pick({**survey[1], "a": 90.0}, state), P.pick({**probe, "a": 90.0}, second)],
        "recent_xy": lambda: P.recent_xy([{"pauses": [[1.0, 2.0]]}]),
    }


def test_each_function_of_the_plan_gives_its_result_with_no_clock_and_no_file(monkeypatch):
    """Each time is an argument, so a call with each clock and each file refused gives the result of a plain call."""
    calls = _calls()
    assert set(calls) == public_functions(P)
    plain = {name: call() for name, call in calls.items()}
    assert plain["candidates"] and plain["stairs_of"] and plain["reference_cell"]
    assert [p["stream"] for p in plain["pick"]] == ["survey", "probe"]
    with monkeypatch.context() as patch:
        refuse_clocks_and_files(patch)
        refused = {name: call() for name, call in calls.items()}
    assert refused == plain
