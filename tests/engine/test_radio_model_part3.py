"""The radio model (radio_model.py), the one test (fabric_judge.py) and the one place that makes the model again
(fabric_refresh.py): the owner, 2026-12-11: "Make sure we are not patching everywhere, and that we have a cohesive
strategy around enhancing the location fabric", "You keep not using beacons that are portable properly", "in general
all beacons are portable, except the tv of course".

A made-up house of four rooms and six receivers; beacons of different strengths carried through it. One line per
receiver through all of them cannot say how far a reading is; the stays, each once and with its sender's own strength,
can. The same test judges every change, and the model is made again by itself when the points, a receiver or a wall
changed, and only then.
"""

from __future__ import annotations
import math
import random

from padspan_engine import fabric_judge as fj
from padspan_engine.heldout import SpatialSite, evaluate

RX = {"a": (0.5, 0.5), "b": (11.5, 0.5), "c": (0.5, 8.5), "d": (11.5, 8.5), "e": (6.0, 4.5), "f": (6.0, 0.5)}
OFF = {"a": 0.0, "b": -6.0, "c": 4.0, "d": 0.0, "e": -3.0, "f": 2.0}
STRENGTH = {"keys": -50.0, "bag": -68.0, "phone": -59.0, "robot": -56.0}
ROOMS = {n: {"type": "poly", "floor_id": "main", "points_m": [[x, y], [x + 6, y], [x + 6, y + 4.5], [x, y + 4.5]]}
         for n, (x, y) in {"Kitchen": (0, 0), "Hall": (6, 0), "Office": (0, 4.5), "Bedroom": (6, 4.5)}.items()}


def _site(**moved):
    pos = {s: (*xy, "main") for s, xy in RX.items()}
    pos.update({s: (*xy, "main") for s, xy in moved.items()})
    return SpatialSite(positions=pos, fit_sources=set(pos), ref=-59.0, n_exp=2.5, stack_idx={"main": 0},
                       abs_z={s: 2.0 for s in pos}, floor_bases={"main": 0.0}, dev_h=1.0, max_range_m=40.0)


def _pt(i, who, x, y, rng, label=None, n=2.2, **kw):
    reads = []
    for s, (rx, ry) in RX.items():
        d = math.sqrt((x - rx) ** 2 + (y - ry) ** 2 + 1.0)
        v = STRENGTH.get(who, -59.0) + OFF[s] - 10 * n * math.log10(d) + rng.gauss(0, 1.2)
        if v > -93:
            reads.append({"source": s, "name": s, "mean_rssi": round(v, 1), "rssi_samples": [v] * 3, "sample_count": 3})
    return {"id": f"{who}{i}", "device_id": who, "label": label or who, "x_m": x, "y_m": y, "floor_id": "main", "room": "",
            "weight": 1.0, "collected_at": f"2026-11-{1 + i % 28:02d}T00:00:00+00:00", "scanner_readings": reads, **kw}


def _walked(seed=3, n=14):
    """Three portable beacons of their own strengths, each carried to spots of its own part of the house."""
    rng = random.Random(seed)
    part = {"keys": (0.6, 5.5), "bag": (6.5, 11.4), "phone": (0.6, 11.4)}
    return [_pt(i, who, rng.uniform(lo, hi), rng.uniform(0.6, 8.4), rng) for who, (lo, hi) in part.items() for i in range(n)]


def _robot(seed=5, n=40):
    rng = random.Random(seed)
    return [_pt(i, "robot", rng.uniform(0.6, 11.4), rng.uniform(0.6, 8.4), rng, label="[robot] bo_1 x") for i in range(n)]


# ── the one test ─────────────────────────────────────────────────────────────

def test_the_test_prefers_the_stays_model_where_beacons_differ_and_says_so_on_both_sets():
    res = fj.judge(_walked(), _site(), fj.rooms(ROOMS), readings=_robot())
    own, rob = res["own"], res["robot"]
    assert own["visits"]["loss"] < own["lines"]["loss"] - fj.MARGIN and own["visits"]["loss"] < own["default"]["loss"]
    assert rob["visits"]["rooms_right"] >= rob["lines"]["rooms_right"] and rob["visits"]["spots"] >= 35
    assert fj.choose(res, "lines") == ("visits", "better") and fj.choose(res, "visits") == ("visits", "kept")


def _s(loss, n=50):
    return {"loss": loss, "spots": n, "room_spots": n, "rooms_right": int(n * (1 - loss)), "median_m": 3.0}


def test_the_kind_in_use_stays_unless_another_is_clearly_better_and_worse_for_nobody():
    r = lambda own, rob, n=50, m=50: {"own": {k: _s(v, n) for k, v in own.items()}, "robot": {k: _s(v, m) for k, v in rob.items()}}  # noqa: E731
    assert fj.choose(r({"lines": .50, "visits": .49}, {"lines": .5, "visits": .4}), "lines") == ("lines", "kept")
    assert fj.choose(r({"lines": .50, "visits": .40}, {"lines": .5, "visits": .6}), "lines") == ("lines", "kept")
    # The best is worse on the other set, the next best is not.
    assert fj.choose(r({"lines": .50, "visits_robot": .38, "visits": .40}, {"lines": .5, "visits_robot": .6, "visits": .5}),
                     "lines") == ("visits", "better")
    # Too few of the owner's spots: the robot's decide; too few of both: as it was.
    assert fj.choose(r({"lines": .5, "visits": .6}, {"lines": .5, "visits": .4}, n=3), "lines") == ("visits", "better")
    assert fj.choose(r({"lines": .5, "visits": .1}, {"lines": .5, "visits": .1}, n=3, m=3), "lines") == ("lines", "too_few")


def test_a_change_is_judged_on_the_same_spots_before_and_after():
    pts, site, at = _walked(), _site(), fj.rooms(ROOMS)
    gone = {pts[0]["id"]}
    before = fj.judge(pts, site, at, readings=_robot(), kinds=("visits",), leave=gone)
    after = fj.judge(pts[1:], site, at, readings=_robot(), kinds=("visits",), leave=gone)
    got = fj.compared(before, after, "visits")
    assert got["n"] == sum(before[k]["visits"]["room_spots"] for k in before) and got["worse"] is False
    # A receiver moved to the wrong end of the house is worse, and says so.
    wrong = fj.moved_receivers(site, {"e": {"x_m": 0.6, "y_m": 8.4, "floor_id": "main"}, "a": {"x_m": 11, "y_m": 8}})
    bad = fj.compared(before, fj.judge(pts, wrong, at, readings=_robot(), kinds=("visits",), leave=gone), "visits")
    assert bad["worse"] is True and bad["after"] < bad["before"]
    assert site.positions["e"] == (6.0, 4.5, "main")                            # tried, never stored


def test_the_calibration_pages_test_scores_the_model_in_use():
    pts, site = _walked(), _site()
    at = fj.rooms(ROOMS)
    lines = evaluate(pts, room_at=at, site=site)["spatial"]
    site.kind = "visits"
    mine = evaluate(pts, room_at=at, site=site)["spatial"]
    assert mine["median_error_m"] < lines["median_error_m"]
