"""The robot calibration slider and the fell-off alarm (the owner, 2026-12-11).

"Add a weight slider on card to have it, 1 major, 2 med, 3 minimal. This will determine how much the calibration is
tuned on each run. Have an emergency sensing routing to detect if the beacon has fallen off, and a flashing beacon fell
off on last run", then "don't change calibration points, add new ones where needed!", "heavy, med, light", "First
option for lite setting", and by form: a spot visited again by slider position (Heavy and Medium share the level's
weight, Light and Off add nothing there), room runs and cleaning pauses alike; the phone and the Atlas's robot button
told when the tag falls off; Apply to earlier runs kept.

vacuum_use.place_weight / decide_stop / LiveWatch (pure), and the Beacon program's points, Undo and alarm on the rig.
"""

from __future__ import annotations

import math
from padspan_engine import vacuum_use as vu


def _stop(x, y, room="Kitchen", floor="main", map_id="m1"):
    return {"x_m": x, "y_m": y, "room": room, "floor_id": floor, "map_id": map_id}


def _pt(pid, x, y, label="By the sink", room="Kitchen", floor="main", **kw):
    return {"id": pid, "label": label, "room": room, "floor_id": floor, "x_m": x, "y_m": y, **kw}


# ── the levels (vacuum_use.place_weight) ─────────────────────────────────────

def test_off_or_no_level_adds_nothing_anywhere():
    for level in (None, "off", "bogus"):
        assert vu.place_weight(level, _stop(5, 5), []) is None
        assert vu.decide_stop(level, _stop(5, 5), [], {}, [], {"id": "rr_a"}) is None


def test_light_only_a_gap_in_a_thin_room_or_where_padspan_is_off():
    thin = [_pt("a", 9, 9), _pt("b", 9, 8)]                                 # two points in the Kitchen
    full = thin + [_pt("c", 8, 9)]                                          # three: not thin
    assert vu.place_weight("light", _stop(2, 2), thin) == vu.LIGHT_W        # a gap in a thin room
    assert vu.place_weight("light", _stop(2, 2), full) is None              # a gap, but the room has 3
    assert vu.place_weight("light", _stop(2, 2), full, off_m=1.5) == vu.LIGHT_W   # ...unless PadSpan is off there
    assert vu.place_weight("light", _stop(9.5, 9), thin) is None            # covered: a point within 1 m
    assert vu.place_weight("light", _stop(9.5, 9), thin, off_m=3.0) is None   # covered stays covered on Light


def test_medium_any_gap_or_a_fresh_point_where_padspan_is_off():
    pts = [_pt("a", 1, 1), _pt("b", 9, 9), _pt("c", 8, 9), _pt("d", 9, 8)]
    assert vu.place_weight("medium", _stop(5, 5), pts) == vu.MEDIUM_W       # a gap, whatever the room holds
    assert vu.place_weight("medium", _stop(1.5, 1), pts) is None            # covered and PadSpan right
    assert vu.place_weight("medium", _stop(1.5, 1), pts, off_m=1.2) == vu.MEDIUM_W   # covered, PadSpan off
    assert vu.place_weight("medium", _stop(1.5, 1), pts, off_m=math.inf) == vu.MEDIUM_W   # another floor
    assert vu.place_weight("medium", _stop(1.5, 1), pts, off_m=0.9) is None


def test_heavy_wherever_no_robot_point_is_near_and_where_padspan_is_off():
    own = [_pt("a", 1, 1)]
    robot = [_pt("r", 1, 1, label="[robot] rr_a Kitchen (tag 0.1 m above the floor)")]
    assert vu.place_weight("heavy", _stop(1.3, 1), own) == vu.HEAVY_W       # beside the owner's point: still adds
    assert vu.place_weight("heavy", _stop(1.3, 1), robot) is None           # a robot point within 0.5 m
    assert vu.place_weight("heavy", _stop(1.6, 1), robot) == vu.HEAVY_W     # 0.6 m: a new spot
    assert vu.place_weight("heavy", _stop(1.3, 1), robot, off_m=2.0) == vu.HEAVY_W


def test_a_point_on_another_floor_never_covers_a_spot_and_one_with_no_floor_always_does():
    upstairs = [_pt("u", 5, 5, floor="upper")]
    nowhere = [_pt("n", 5, 5, floor="")]
    assert vu.place_weight("medium", _stop(5, 5), upstairs) == vu.MEDIUM_W
    assert vu.place_weight("medium", _stop(5, 5), nowhere) is None          # fewer added, never more


def test_the_levels_before_the_slider_read_as_its_steps_and_only_the_slider_turns_the_program_on():
    class VS:
        def __init__(self, robot):
            self.data = {"robot": robot}
    assert [vu.level_of(VS({"use": u})) for u in ("full", "fill", "none")] == ["heavy", "medium", "off"]
    assert vu.level_of(VS({})) is None and vu.level_picked(VS({"use": "full"})) is None
    assert vu.level_of(VS({"use": "full", "level": "light"})) == "light" == vu.level_picked(VS({"level": "light"}))
    assert vu.run_level({"use": "fill"}) == "medium" and vu.run_level({"level": "heavy", "use": "none"}) == "heavy"


# ── a spot visited again (vacuum_use.decide_stop) ───────────────────────────

def test_a_revisit_shares_the_spot_on_heavy_and_medium_and_adds_nothing_on_light():
    runs = [{"id": "rr_one", "undone": False}, {"id": "bo_clean", "undone": False, "beacon": True}]
    for owner in ("rr_one", "bo_clean"):                                    # a room run's or a clean's visit alike
        pts = [_pt("p1", 2.0, 2.0, label=f"[robot] {owner} Kitchen (tag 0.1 m above the floor)",
                   robot_spot="m1#aaaa", robot_weight=1.0, weight=1.0)]
        me = {"id": "rr_two"}
        assert vu.decide_stop("heavy", _stop(2.2, 2.0), pts, {}, runs, me) == vu.HEAVY_W
        assert vu.decide_stop("medium", _stop(2.2, 2.0), pts, {}, runs, me) == vu.MEDIUM_W
        assert vu.decide_stop("light", _stop(2.2, 2.0), pts, {}, runs, me) is None
        assert vu.decide_stop("off", _stop(2.2, 2.0), pts, {}, runs, me) is None
        # Another room, another map, its own earlier visit, or an undone owner: no group, the level's rule alone.
        assert vu.decide_stop("medium", _stop(2.2, 2.0, room="Hall"), pts, {}, runs, me) is None   # covered
        assert vu.decide_stop("heavy", _stop(2.2, 2.0, map_id="m2"), pts, {}, runs, me) is None    # robot near
    gone = [{"id": "rr_one", "undone": True}]
    pts = [_pt("p1", 2.0, 2.0, label="[robot] rr_one Kitchen (tag 0.1 m above the floor)", robot_spot="m1#aaaa")]
    assert vu.decide_stop("medium", _stop(2.2, 2.0), pts, {}, gone, {"id": "rr_two"}) is None


def test_a_clean_joins_a_spot_only_up_to_three_visits_a_room_run_always():
    stop = vu.stop_record(1.0, 1.0, "main", "Kitchen", "", "", [{"source": "a", "rssi_samples": [-60.0]}], map_id="m1")
    for visits, want in ((1, vu.HEAVY_W), (vu.SPOT_VISITS - 1, vu.HEAVY_W), (vu.SPOT_VISITS, None), (9, None)):
        pts = [{**vu.stop_point(f"bo_{i}", stop, 1.0, "", 0.1, 90.0), "robot_spot": "m1#1"} for i in range(visits)]
        runs = [{"id": f"bo_{i}", "undone": False, "beacon": True} for i in range(visits)]
        me = {"id": "bo_me", "undone": False, "beacon": True}
        assert vu.decide_stop("heavy", stop, pts, {}, [*runs, me], me) == want, visits
        run = {"id": "vr_me", "undone": False}
        assert vu.decide_stop("heavy", stop, pts, {}, [*runs, run], run) == vu.HEAVY_W
