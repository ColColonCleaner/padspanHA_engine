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
import random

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


def test_the_plan_reads_no_clock_and_does_no_io():
    import ast
    import inspect
    tree = ast.parse(inspect.getsource(P))
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {
        n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not names & {"time", "monotonic", "now", "open", "hass", "async_add_executor_job", "datetime"}
    mods = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | {
        n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert mods <= {"__future__", "math", "statistics", "typing", "subzones", "vacuum_run", "vacuum_use"}
