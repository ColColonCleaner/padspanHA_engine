"""A room scan corrects its floor plan's scale (scan_correct.py, 2026-12-18; the owner: "Get the lidar data and correct
the room").

A LiDAR scan is in true metres; a plan's scale is often a guess. The scan is matched to the room traced on a plan of its
floor, says how far off the plan is, and on the owner's press the plan takes the scale the room says while everything
on it stays on its spot of the picture. Held here: the fit reads a room as a rectangle from its walls, so a bay the
scanner put out does not move a side; each direction measured apart when the room's walls run along the picture's
edges, one scale for both otherwise; the preview writes nothing; apply takes a backup first and moves each kind of thing
on the plan to its same picture spot, readings untouched; points the robovac recorded stay where its own map put them;
one Undo puts every record back, and refuses whole once the plan was moved or measured since; a plan with no matching
room says so. After review (2026-12-20): a near-square room keeps its sides the right way round on a plan off by different
amounts across and down; an L-shaped room takes one scale from its area; a poor match or another room is refused; a
receiver in a room only another plan of the floor traces stays; Undo after an edit, a restart, or a failure partway.
A made-up house only: no real house data.
"""
from __future__ import annotations
import math

import pytest
from padspan_engine import scan_correct as S

# The kitchen as it really is: 3.4 m by 2.4 m, with a bay on its long side pushed 0.4 m out along a metre of it.
_TRUE = (3.4, 2.4)
_BAY = [[0, 0], [3.4, 0], [3.4, 2.4], [2.2, 2.4], [2.2, 2.8], [1.2, 2.8], [1.2, 2.4], [0, 2.4]]


# ═══ the fit, pure ════════════════════════════════════════════════════════════

def test_a_short_stretch_pushed_out_does_not_move_a_side():
    r = S.rect_of(_BAY)
    assert (round(r["w"], 3), round(r["h"], 3)) == _TRUE and r["box"][3] == pytest.approx(2.4), "the bay is not the wall"
    assert S.outline_kind(_BAY, r) == {"kind": "stepped", "step_m": 0.4, "along_m": 1.0, "side_m": 3.4}
    slanted = [[0, 0], [3.4, 0], [3.4, 2.4], [2.4, 2.4], [2.1, 2.8], [1.3, 2.8], [1.0, 2.4], [0, 2.4]]    # a bay window
    assert S.outline_kind(slanted, S.rect_of(slanted)) == {"kind": "stepped", "step_m": 0.4, "along_m": 1.4, "side_m": 3.4}
    rect = [[0, 0], [3.4, 0], [3.4, 2.4], [0, 2.4]]
    assert S.outline_kind(rect, S.rect_of(rect)) == {"kind": "rectangle"}
    ell = [[0, 0], [4, 0], [4, 2], [2, 2], [2, 4], [0, 4]]                              # half of it is the "step": a shape
    assert S.outline_kind(ell, S.rect_of(ell))["kind"] == "shaped"


def test_each_direction_its_own_when_the_walls_run_along_the_picture():
    drawn = [[0.1, 0.125], [0.5, 0.125], [0.5, 0.5], [0.1, 0.5]]
    t = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0, "scale_y_m": 8.0, "rotation_rad": 0.0}
    fit = S.fit_plan(drawn, t, (1000, 800), _BAY)
    assert fit["how"] == "measured" and fit["factor"] == [0.85, 0.8]
    assert fit["plan_m"] == {"now": [10.0, 8.0], "new": [8.5, 6.4]} and fit["room_m"] == {"scan": [3.4, 2.4], "plan": [4.0, 3.0]}
    new = fit["transform"]
    assert (new["origin_x_m"], new["origin_y_m"], new["rotation_rad"]) == (0.45, 0.5, 0.0)
    assert [round(v, 4) for v in S._frac(new, (3.0, 2.5))] == [0.3, 0.3125], "the room's middle stays where it is in the house"  # noqa: SLF001
    assert fit["outline"]["kind"] == "stepped" and fit["match"] > 0.9
    # Within SQUARE of square pixels, the picture is taken as square: a traced outline is not more exact than that.
    near = S.fit_plan(drawn, t, (1000, 800), [[0, 0], [3.4, 0], [3.4, 2.6], [0, 2.6]])
    assert near["how"] == "square" and near["factor"][0] == pytest.approx(near["factor"][1])


def test_one_scale_both_ways_when_the_room_is_turned_on_the_picture():
    a = math.radians(30)
    c, s = math.cos(a), math.sin(a)
    # The 4 x 3 m room traced at 30 degrees on a 10 x 10 m square picture.
    drawn = [[(5 + c * x - s * y) / 10, (5 + s * x + c * y) / 10] for x, y in ((-2, -1.5), (2, -1.5), (2, 1.5), (-2, 1.5))]
    t = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0, "scale_y_m": 10.0, "rotation_rad": 0.0}
    fit = S.fit_plan(drawn, t, (1000, 1000), _BAY)
    f = math.sqrt(3.4 * 2.4 / 12)
    assert fit["how"] == "one" and fit["why_one"] == "turned" and fit["factor"] == [round(f, 4), round(f, 4)]
    leaning = S.fit_plan([[0.1, 0.125], [0.5, 0.125], [0.5, 0.5], [0.1, 0.5]], {**t, "shear_rad": 0.05}, (1000, 1000), _BAY)
    assert leaning["how"] == "one" and leaning["why_one"] == "leaning"


def test_not_the_same_room_is_no_fit():
    drawn = [[0.1, 0.125], [0.5, 0.125], [0.5, 0.5], [0.1, 0.5]]
    t = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0, "scale_y_m": 8.0, "rotation_rad": 0.0}
    assert S.fit_plan(drawn, t, (1000, 800), [[0, 0], [40, 0], [40, 30], [0, 30]]) is None, "ten times the room: not it"
    assert S.fit_plan(drawn, t, (1000, 800), [[0, 0], [1, 0]]) is None


def _box(a: float, b: float, at: float = 0.2, plan: tuple[float, float] = (10.0, 10.0)) -> list:
    """A room a x b m as traced on a picture that is `plan` metres across and down: fractions."""
    return [[at, at], [at + a / plan[0], at], [at + a / plan[0], at + b / plan[1]], [at, at + b / plan[1]]]


def _turn(P: list, deg: float) -> list:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [[x * c - y * s, x * s + y * c] for x, y in P]


# A 10 x 10 m plan on a square picture given 11.4 x 13.3 m: 14 % too big across, 33 % too big down (as the owner's was).
_OFF = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 11.4, "scale_y_m": 13.3, "rotation_rad": 0.0}


@pytest.mark.parametrize("scan_turned", [0, 90])
def test_a_near_square_room_keeps_its_sides_on_a_plan_off_by_different_amounts(scan_turned):
    """Review 2026-12-20: 3.4 x 3.0 m traced on that plan is 3.88 x 3.99, its long side the other way; matched long side
    to long side the plan came out about 12 % wrong each way. The way round that leaves a metre the same share of the
    picture both ways is the room's."""
    scan = [[0, 0], [3.4, 0], [3.4, 3.0], [0, 3.0]]
    fit = S.fit_plan(_box(3.4, 3.0), _OFF, (1000, 1000), _turn(scan, scan_turned))
    assert fit["room_m"]["plan"] == pytest.approx([3.876, 3.99], abs=0.001) and fit["room_m"]["scan"] == pytest.approx([3.4, 3.0], abs=0.001)
    assert fit["plan_m"]["new"] == pytest.approx([10.0, 10.0], abs=0.01) and fit["how"] == "square"
    assert fit["factor"] == pytest.approx([1 / 1.14, 1 / 1.33], abs=0.001) and fit["doubt"] is None
    assert fit["both_ways"] is False and fit["turned"] is False, "the other way would stretch the plan 28 %: not offered"
    assert S.fit_plan(_box(3.4, 3.0), _OFF, (1000, 1000), scan, turn=True)["plan_m"]["new"] == fit["plan_m"]["new"], \
        "a turn asked for where the scan can lie only one way changes nothing"


def test_a_long_room_stays_right_on_the_same_plan():
    fit = S.fit_plan(_box(4.5, 3.0), _OFF, (1000, 1000), [[0, 0], [3.0, 0], [3.0, 4.5], [0, 4.5]])
    assert fit["plan_m"]["new"] == pytest.approx([10.0, 10.0], abs=0.01) and fit["room_m"]["scan"] == pytest.approx([4.5, 3.0], abs=0.001)
    assert fit["both_ways"] is False and fit["doubt"] is None


@pytest.mark.parametrize("plan,room", [((10.0, 11.0), (3.8, 4.0)), ((10.0, 12.0), (4.0, 4.4))])
def test_a_plan_measured_right_on_a_stretched_picture_is_left_as_it_is(plan, room):
    """Review 2026-12-20: on a picture whose pixels are themselves stretched, a plan measured right leaves its metre a
    different share of the picture each way; read by that alone, a near-square room came out the other way round and
    a right plan was called 5 to 9 % off. The way round that leaves the plan as it is (or square) is the room's."""
    t = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": plan[0], "scale_y_m": plan[1], "rotation_rad": 0.0}
    scan = [[0, 0], [room[0], 0], [room[0], room[1]], [0, room[1]]]
    for turned in (0, 90):
        fit = S.fit_plan(_box(*room, plan=plan), t, (1000, 1000), _turn(scan, turned))
        assert fit["factor"] == pytest.approx([1.0, 1.0], abs=0.002) and fit["plan_m"]["new"] == pytest.approx(list(plan), abs=0.02)
        assert fit["room_m"]["scan"] == pytest.approx(list(room), abs=0.001) and fit["turned"] is False


def test_a_room_that_could_lie_either_way_says_so_and_turns_on_request():
    """3.2 x 3.1 m: either way round leaves the plan within a few % of a drawing to scale, so the card says so and the
    owner can turn it a quarter."""
    scan = [[0, 0], [3.2, 0], [3.2, 3.1], [0, 3.1]]
    fit = S.fit_plan(_box(3.2, 3.1), _OFF, (1000, 1000), scan)
    assert fit["both_ways"] is True and fit["turned"] is False and fit["plan_m"]["new"] == pytest.approx([10.0, 10.0], abs=0.01)
    other = S.fit_plan(_box(3.2, 3.1), _OFF, (1000, 1000), scan, turn=True)
    assert other["turned"] is True and other["room_m"]["scan"] == pytest.approx([3.1, 3.2], abs=0.001) and other["doubt"] is None
    assert other["plan_m"]["new"] != pytest.approx(fit["plan_m"]["new"], abs=0.05), "turned, the plan takes the other scales"


_ELL = [[0, 0], [4, 0], [4, 2], [2, 2], [2, 4], [0, 4]]                     # 4 x 4 m, a 2 x 2 corner cut out
_ELL_LONG = [[0, 0], [5, 0], [5, 1.5], [3, 1.5], [3, 3], [0, 3]]           # 5 x 3 m, a 2 x 1.5 notch
_RIGHT = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0, "scale_y_m": 10.0, "rotation_rad": 0.0}


@pytest.mark.parametrize("deg", [0, 90, 180, 270])
@pytest.mark.parametrize("ell", [_ELL, _ELL_LONG], ids=["square_L", "long_L"])
def test_an_l_shaped_room_takes_one_scale_from_its_area_however_the_scan_lies(ell, deg):
    """Review 2026-12-20: on an L the notch's wall and the outer wall compete for a side, and read by its longest wall
    line the plan came out 2x or 0.6x on a plan that was right. Read by its area, one scale both ways."""
    drawn = [[0.2 + x / 10, 0.2 + y / 10] for x, y in ell]
    fit = S.fit_plan(drawn, _RIGHT, (1000, 1000), _turn(ell, deg))
    assert fit["outline"]["kind"] == "shaped" and (fit["how"], fit["why_one"]) == ("one", "shaped")
    assert fit["factor"] == pytest.approx([1.0, 1.0], abs=0.01) and fit["match"] >= S.MATCH and fit["doubt"] is None
    big = {**_RIGHT, "scale_x_m": 12.0, "scale_y_m": 12.0}                  # the same plan 20 % too big
    assert S.fit_plan(drawn, big, (1000, 1000), _turn(ell, deg))["factor"] == pytest.approx([1 / 1.2, 1 / 1.2], abs=0.01)


def test_an_l_whose_notch_is_drawn_a_little_off_still_reads_right():
    """The notch 1.52 m deep as traced, 1.48 m as scanned: by its longest wall lines the plan came out 0.6 across."""
    drawn = [[0.2 + x / 10, 0.2 + y / 10] for x, y in [[0, 0], [5, 0], [5, 1.52], [3, 1.52], [3, 3], [0, 3]]]
    fit = S.fit_plan(drawn, _RIGHT, (1000, 1000), [[0, 0], [5, 0], [5, 1.48], [3, 1.48], [3, 3], [0, 3]])
    assert fit["factor"] == pytest.approx([1.0, 1.0], abs=0.01) and fit["doubt"] is None


def test_an_l_scanned_for_a_room_traced_as_a_rectangle_is_a_poor_match():
    fit = S.fit_plan(_box(4, 4), _RIGHT, (1000, 1000), _ELL)
    assert fit["doubt"] == "match" and fit["match"] < S.MATCH


# ═══ by hand (owner, 2026-12-20: "a tool for overlay alignment and maybe tie point to another map") ═══════════════

# The kitchen as it truly is on n1's picture: its 3.4 x 2.4 m from [0.1, 0.125] to [0.5, 0.5], so a spot (x, y) of the
# scan's room is at the plan's fraction (0.1 + x / 8.5, 0.125 + y / 6.4); the scan's own picture is 3.4 x 2.8 m.
_PLAN_AT = lambda x, y: [0.1 + x / 8.5, 0.125 + y / 6.4]  # noqa: E731
_SCAN_AT = lambda x, y: [x / 3.4, y / 2.8]  # noqa: E731
_CORNERS = [(0, 0), (3.4, 0), (3.4, 2.4), (0, 2.4)]
_N1 = {"origin_x_m": 0.0, "origin_y_m": 0.0, "scale_x_m": 10.0, "scale_y_m": 8.0, "rotation_rad": 0.0}


def _tie(*spots, off=None):
    """Tie points at these spots of the room, each the same spot on the scan and on n1 (`off`: {i: [dx, dy]} a tap
    that missed on the plan, in fractions)."""
    return [[_SCAN_AT(x, y), [a + (off or {}).get(i, [0, 0])[0], b + (off or {}).get(i, [0, 0])[1]]]
            for i, (x, y) in enumerate(spots) for a, b in [_PLAN_AT(x, y)]]


def test_two_tie_points_give_one_scale_both_ways_and_no_check_yet():
    rel = S.solve_points(_N1, (3.4, 2.8), _tie((0, 0), (3.4, 2.4)))
    # The scan lies on the plan a quarter turn at a time; one scale both ways, by least squares along the diagonal.
    assert rel["scales"] == "one" and rel["why_one"] == "two_points" and rel["quarter"] == 0 and rel["a"] == 0
    assert rel["k"][0] == rel["k"][1] == pytest.approx((3.4 * 2 + 2.4 * 1.5) / (4 * 2 + 3 * 1.5), abs=1e-6)
    assert rel["misses"] == [None, None], "two pairs: nothing to check one against"


def test_three_tie_points_or_more_spread_across_and_down_give_each_direction_its_own():
    for spots in (_CORNERS[:3], _CORNERS, _CORNERS + [(1.7, 0)]):
        rel = S.solve_points(_N1, (3.4, 2.8), _tie(*spots))
        assert rel["scales"] == "two" and rel["k"] == pytest.approx((0.85, 0.8), abs=1e-6) and rel["a"] == 0, spots
        assert all(m is not None for m in rel["misses"])
    # Four corners: each checked against a fit of the other three, which also give each direction its own.
    assert max(S.solve_points(_N1, (3.4, 2.8), _tie(*_CORNERS))["misses"]) < 1e-6
    # Turned and leaning plans read the same: the points say each direction of the picture.
    lean = {**_N1, "shear_rad": 0.04, "rotation_rad": 0.3}
    f = lambda x, y: [(x + y * math.tan(0.04)) / 8.5, y / (6.4 * math.cos(0.04))]  # noqa: E731
    rel = S.solve_points(lean, (3.4, 2.8), [[_SCAN_AT(x, y), [0.1 + f(x, y)[0], 0.125 + f(x, y)[1]]] for x, y in _CORNERS])
    assert rel["scales"] == "two" and rel["k"] == pytest.approx((0.85, 0.8), abs=1e-6) and max(rel["misses"]) < 1e-6


def test_a_scan_lying_a_quarter_turn_round_is_found_without_a_search():
    """The scan's picture with the room's across down it: of the four quarter turns, the one that leaves nothing."""
    pairs = [[[y / 2.8, (3.4 - x) / 3.4], _PLAN_AT(x, y)] for x, y in _CORNERS]
    rel = S.solve_points(_N1, (2.8, 3.4), pairs)
    assert rel["quarter"] == 1 and rel["a"] == pytest.approx(math.pi / 2) and rel["k"] == pytest.approx((0.85, 0.8), abs=1e-6)
    assert max(rel["misses"]) < 1e-6


def test_points_along_one_wall_give_that_direction_and_say_the_other_is_a_guess():
    line = S.solve_points(_N1, (3.4, 2.8), _tie((0, 0), (1.7, 0), (3.4, 0)))
    assert line["guess"] == "down" and line["k"] == pytest.approx((0.85, 0.85), abs=1e-6), "down takes across's: a guess, said"
    side = S.solve_points(_N1, (3.4, 2.8), _tie((0, 0), (0, 1.2), (0, 2.4)))
    assert side["guess"] == "across" and side["k"] == pytest.approx((0.8, 0.8), abs=1e-6)
    both = S.solve_points(_N1, (3.4, 2.8), _tie(*_CORNERS))
    assert both["guess"] is None and both["why_one"] is None


_SPOTS = [*_CORNERS, (1.7, 2.4), (1.7, 0), (0, 1.2), (3.4, 1.2)]       # the corners and the middle of each wall


@pytest.mark.parametrize("bad", range(len(_SPOTS)))
def test_a_bad_tap_shows_by_its_miss_from_the_others(bad):
    """One tap 43 cm off on the plan, wherever it is: each pair's miss is from a fit made without it, so the bad one
    misses by what it is off and can't spread over the good ones; taken out (its tick off), the rest agree, and it is
    still said how far it is from them. Nothing is left out but by the owner."""
    pairs = _tie(*_SPOTS, off={bad: [0.05, 0.0]})
    rel = S.solve_points(_N1, (3.4, 2.8), pairs)
    miss = [round(e * 100, 1) for e in rel["misses"]]
    worst = max(range(len(miss)), key=lambda i: miss[i])
    assert worst == bad and miss[bad] == pytest.approx(42.5, abs=1.5) and all(miss[bad] > 1.5 * e for i, e in enumerate(miss) if i != bad), miss
    assert rel["used"] == len(_SPOTS), "the bad one is pointed out, not dropped"
    off = S.solve_points(_N1, (3.4, 2.8), [[*pr, i != bad] for i, pr in enumerate(pairs)])
    assert off["used"] == len(_SPOTS) - 1 and off["k"] == pytest.approx((0.85, 0.8), abs=1e-6)
    assert off["misses"][bad] == pytest.approx(0.425, abs=0.005) and max(m for i, m in enumerate(off["misses"]) if i != bad) < 1e-6


def test_points_too_close_on_the_scan_say_nothing():
    assert S.solve_points(_N1, (3.4, 2.8), [[[0.5, 0.5], [0.3, 0.3]], [[0.52, 0.51], [0.4, 0.3]]]) is None
    assert S.solve_points(_N1, (3.4, 2.8), _tie((0, 0))) is None


def test_a_measured_map_turns_and_moves_the_scan_only():
    robo = {"origin_x_m": -0.7, "origin_y_m": 0.4, "scale_x_m": 12.0, "scale_y_m": 9.6, "rotation_rad": 0.2}
    # The kitchen truly from (1.3, 1.3), turned 0.1 rad: where the robovac's map has each corner.
    true = lambda x, y: (1.3 + x * math.cos(0.1) - y * math.sin(0.1), 1.3 + x * math.sin(0.1) + y * math.cos(0.1))  # noqa: E731
    pairs = [[_SCAN_AT(x, y), list(S._frac(robo, true(x, y)))] for x, y in _CORNERS]  # noqa: SLF001
    rig = S.solve_rigid((3.4, 2.8), robo, pairs)
    assert rig["rotation_rad"] == pytest.approx(0.1, abs=1e-6) and rig["origin"] == pytest.approx((1.3, 1.3), abs=1e-6)
    assert max(rig["misses"]) < 1e-6
    assert S.solve_rigid((3.4, 2.8), robo, pairs[:2])["misses"] == [None, None]


def test_tie_points_on_one_spot_of_a_measured_map_say_nothing():
    """Review 2026-12-20: two taps on one spot of the robovac's map gave it a size of 0 ("-100 %") and still placed the
    scan. Points must be apart on both maps."""
    robo = {"origin_x_m": -0.7, "origin_y_m": 0.4, "scale_x_m": 12.0, "scale_y_m": 9.6, "rotation_rad": 0.2}
    assert S.solve_rigid((3.4, 2.8), robo, [[[0.1, 0.1], [0.5, 0.5]], [[0.9, 0.9], [0.5, 0.5]]]) is None


def test_a_check_point_is_left_out_of_the_fit_and_said_by_its_miss():
    pairs = _tie(*_CORNERS, (1.7, 2.4), off={4: [0.0047, 0.0]})                   # the check point 4 cm off
    pairs[4] = [*pairs[4], "check"]
    rel = S.solve_points(_N1, (3.4, 2.8), pairs)
    assert rel["used"] == 4 and rel["k"] == pytest.approx((0.85, 0.8), abs=1e-6), "the check point plays no part in the fit"
    assert rel["misses"][4] == pytest.approx(0.04, abs=0.002) and max(rel["misses"][:4]) < 1e-6
    assert S._hand_in({"with": "n1", "pairs": pairs})["pairs"][4][2] == "check"  # noqa: SLF001
    with pytest.raises(S.Refused):
        S._hand_in({"with": "n1", "pairs": [[*pairs[0][:2], "maybe"], pairs[1]]})  # noqa: SLF001


def test_size_and_stretch_are_said_apart_and_a_stretch_under_three_percent_is_one_scale():
    from padspan_engine.plan_ai_write import SCALE_AXES_AGREE
    said = S.size_said([1 / 1.14, 1 / 1.33])
    assert said["overall"] == pytest.approx(0.812, abs=0.001) and said["stretch"] == pytest.approx(1.1667, abs=0.001)
    assert said["stretched"] is True and said["rooms"] == 1, "drawn 17 % too tall, from one room"
    assert S.size_said([0.85, 0.84])["stretched"] is False and S._axes_agree() == SCALE_AXES_AGREE == 0.03  # noqa: SLF001
    # Tie points that say two scales within 3 % of each other: one scale, the plan's size alone.
    f = lambda x, y: [0.1 + x / 8.5, 0.125 + y / 6.688]  # noqa: E731  (the plan 15 % too big across, 16.4 % down)
    rel = S.solve_points(_N1, (3.4, 2.8), [[_SCAN_AT(x, y), f(x, y)] for x, y in _CORNERS])
    assert rel["scales"] == "one" and rel["why_one"] == "agree" and rel["k"][0] == rel["k"][1]
    assert math.sqrt(0.85 * 0.836) == pytest.approx(rel["k"][0], abs=0.003)
    assert S.solve_points(_N1, (3.4, 2.8), _tie(*_CORNERS))["scales"] == "two", "6 % apart: two"
    # Laid over the plan and stretched 1.2 % more one way than the other: one scale too, as the card says.
    fit = S.hand_fit(_N1, (1000, 800), _BAY, S._overlay_rel(_N1, _BAY, {"factor": (0.85, 0.84), "turn_rad": 0.0, "at": (0.3, 0.3125)}))  # noqa: SLF001
    assert fit["factor"][0] == fit["factor"][1] == pytest.approx(math.sqrt(0.85 * 0.84), abs=1e-4) and fit["hand"]["why_one"] == "agree"
