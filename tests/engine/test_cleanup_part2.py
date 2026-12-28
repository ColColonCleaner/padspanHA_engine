"""The Cleanup card (cleanup.py, vacuum_findings.cleanup_points; the owner, 2026-12-11: "If one calibration the existed
before comes up very bad 4 times add it to a list called cleanup, and add a button that allows a review of suspected bad
points in old fabric", "This needs to be done on a seperate card and very carefully. Put safeguards in place").

A made-up house: five receivers, the owner's points across it, the robot's spots. One point was saved with the readings
of a spot 6 m away: the robot's spots there keep matching it. It is listed after four strikes, with where the robot's
readings say it belongs; a receiver re-powered since the points were taken is named instead of the points it spoils
(radio first). Every change: a backup first, an Undo that puts it back exactly; no backup, no change.
"""

from __future__ import annotations
import math
import random
from padspan_engine import vacuum_findings as vf
from tests.engine.test_radio_check import RX, _point, _positions

BAD_AT, BAD_READS_FROM = (1.5, 1.5), (8.0, 6.0)


def _house(seed=4, weaker=None):
    """The owner's points on a grid (day 2), one saved at BAD_AT with BAD_READS_FROM's readings; the robot's spots
    (day 40) round BAD_READS_FROM and across the house."""
    rng = random.Random(seed)
    mine = []
    for i, (x, y) in enumerate((x, y) for x in (1.0, 3.0, 5.0, 7.0, 9.0) for y in (1.0, 3.5, 6.0)):
        mine.append(_point(i, x, y, "owner", 2, rng=rng))
    bad = _point(99, *BAD_READS_FROM, "owner", 2, rng=rng)
    bad.update(id="owner_bad", x_m=BAD_AT[0], y_m=BAD_AT[1], label="By the door")
    robot = [_point(200 + i, BAD_READS_FROM[0] + dx, BAD_READS_FROM[1] + dy, "robot", 40, extra=weaker, rng=rng)
             for i, (dx, dy) in enumerate(((0, 0), (0, 0.6), (0, -0.6), (0, 1.2), (0, -1.2), (0, 1.8)))]
    robot += [_point(300 + i, x + 0.3, y, "robot", 40, extra=weaker, rng=rng) for i, (x, y) in
              enumerate((x, y) for x in (1.0, 3.0, 5.0, 7.0, 9.0) for y in (1.0, 3.5, 6.0))]
    for p in mine + [bad]:
        p["weight"] = 1.0
    return mine + [bad], robot


def test_a_point_saved_with_another_spots_readings_is_listed_after_four_strikes_with_where_it_belongs():
    cal, robot = _house()
    out = vf.cleanup_points(cal, robot)
    ids = [p["id"] for p in out["points"]]
    assert ids == ["owner_bad"], ids
    (p,) = out["points"]
    assert p["strikes"] >= vf.CLEANUP_STRIKES and p["sender"] == "owner" and p["away_m"] > vf.PULL_M
    assert math.dist((p["to"]["x_m"], p["to"]["y_m"]), BAD_READS_FROM) < 1.0
    # Kept by the owner at its strikes: off the list until CLEANUP_STRIKES more.
    assert vf.cleanup_points(cal, robot, dismissed={"owner_bad": p["strikes"]})["points"] == []
    assert vf.cleanup_points(cal, robot, dismissed={"owner_bad": p["strikes"] - vf.CLEANUP_STRIKES})["points"]


def test_a_robot_spot_twice_at_one_place_is_one_strike():
    cal, robot = _house()
    twice = robot + [dict(s, id=s["id"] + "b") for s in robot]
    assert vf.cleanup_points(cal, twice)["points"][0]["strikes"] == vf.cleanup_points(cal, robot)["points"][0]["strikes"]


def test_radio_first_points_spoiled_by_a_re_powered_receiver_are_not_blamed():
    # "c" reads 25 dB weaker in every robot reading since: old points near it no longer match. Named as a suspect,
    # the strikes are the receiver's, not the points'.
    cal, robot = _house(seed=8, weaker={"c": -25.0})
    cal = [p for p in cal if p["id"] != "owner_bad"]
    raw = sum(len(v) for v in vf._pulls([p for p in cal], robot).values())
    fair = vf.cleanup_points(cal, robot, suspects={"c"})
    assert raw > 0 and fair["points"] == [] and fair["by_radio"]["c"] >= 2        # the receiver's strikes, not theirs
    # And a point that is bad for itself stays listed whatever receiver is suspected.
    cal2, robot2 = _house()
    assert [p["id"] for p in vf.cleanup_points(cal2, robot2, suspects={"c"})["points"]] == ["owner_bad"]


def test_a_spot_with_no_point_near_it_blames_none():
    cal, robot = _house()
    near_bad = [p for p in cal if math.dist((p["x_m"], p["y_m"]), BAD_READS_FROM) > 2 * vf.BEATEN_M]
    assert vf.cleanup_points(near_bad, robot[:6])["points"] == []
