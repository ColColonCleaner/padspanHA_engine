"""Room location runs with the robot vacuum (vacuum_run.py, ws_vacuum.py's robot and run commands).

2026-11-24, the owner: the robot as an optional room-location tool, its points
"Added, with undo". What matters most here: calibration is backed up before a
run moves the robot, a run's points are exactly the ones undo takes away (the
owner's own points never), nothing is added where the tag was heard too
little, and the robot is sent home whatever way the run ends.

The robot is a fake Valetudo: vacuum_run.robot_call stubbed by a small class
that answers the four REST paths the way Valetudo 2026.10.0 does (and, for
robot_call itself, a real aiohttp server on this machine).
"""

from __future__ import annotations
import math


# ── Find mistakes (vacuum_findings.py) ─────────────────────────────────────

def _robot_points(rx, *, floor="main", n_side=4, step=1.5, noise=None, label="[robot] rr_t Kitchen (tag 0.1 m above the floor)"):
    """Robot spots on a grid, each with the receivers' RSSI from the true spots in rx
    ({source: (x, y, floor)}): -45 - 25 log10(d), plus a small fixed wobble."""
    import itertools
    pts = []
    wob = noise or [0.0, 1.2, -0.8, 0.5, -1.4, 0.9, -0.3, 1.5, -1.1]
    for k, (i, j) in enumerate(itertools.product(range(n_side), range(n_side))):
        x, y = 1.0 + i * step, 1.0 + j * step
        reads = []
        for src, (tx, ty, tf) in rx.items():
            d = math.sqrt((x - tx) ** 2 + (y - ty) ** 2 + 0.9 ** 2) if tf == floor else math.sqrt((x - tx) ** 2 + (y - ty) ** 2 + 3.0 ** 2)
            v = -45 - 25 * math.log10(d) + wob[k % len(wob)] - (12 if tf != floor else 0)
            reads.append({"source": src, "name": src.title(), "mean_rssi": round(v, 1)})
        pts.append({"id": f"p{k}", "label": label, "x_m": x, "y_m": y, "floor_id": floor, "scanner_readings": reads})
    return pts


ROOMS = {"Kitchen": {"type": "poly", "floor_id": "main", "points_m": [[0, 0], [4, 0], [4, 7], [0, 7]]},
         "Hall": {"type": "poly", "floor_id": "main", "points_m": [[4, 0], [8, 0], [8, 7], [4, 7]]}}


def test_a_receiver_placed_right_is_not_flagged_and_one_moved_4_m_is_found():
    from padspan_engine import vacuum_findings as vf
    true = {"right": (2.0, 2.0, "main"), "moved": (6.5, 5.0, "main")}
    pts = _robot_points(true, n_side=6, step=1.2)                                       # spots over both rooms
    placed = {"right": {"x_m": 2.0, "y_m": 2.0, "z_m": 1.0, "floor_id": "main"},
              "moved": {"x_m": 2.5, "y_m": 5.0, "z_m": 1.0, "floor_id": "main"}}        # 4 m from where it is
    out = vf.find_mistakes(pts + [{"id": "own", "label": "Kitchen table", "x_m": 9, "y_m": 9, "floor_id": "main",
                                   "scanner_readings": [{"source": "moved", "mean_rssi": -30}]}], placed, ROOMS)
    assert [f["source"] for f in out["findings"]] == ["moved"] and [f["source"] for f in out["fine"]] == ["right"]
    f = out["findings"][0]
    assert f["kind"] == "moved" and f["placed"]["room"] == "Kitchen" and f["found"]["room"] == "Hall"
    assert math.dist((f["found"]["x_m"], f["found"]["y_m"]), (6.5, 5.0)) < 1.0          # near its true spot
    assert f["found"]["distance_m"] > 2.5 and f["rms_after"] <= 0.65 * f["rms_before"] and f["spots"] == 36
    assert out["points"] == 36                                                          # only the robot's points


def test_too_few_spots_are_not_judged():
    from padspan_engine import vacuum_findings as vf
    pts = _robot_points({"far": (2.0, 2.0, "main")}, n_side=2)                          # 4 spots
    out = vf.find_mistakes(pts, {"far": {"x_m": 7.0, "y_m": 6.0, "floor_id": "main"}}, ROOMS)
    assert out["findings"] == [] and out["thin"] == [{"source": "far", "name": "Far", "spots": 4, "why": "few"}]


def test_a_receiver_on_another_floor_that_hears_the_robot_strongly():
    from padspan_engine import vacuum_findings as vf
    pts = _robot_points({"upstairs": (3.0, 3.0, "main"), "attic": (3.0, 3.0, "upper"), "kitchen": (2.0, 2.0, "main")})
    placed = {"upstairs": {"x_m": 3.0, "y_m": 3.0, "floor_id": "upper"},               # truly here, placed upstairs
              "attic": {"x_m": 3.0, "y_m": 3.0, "floor_id": "upper"},                  # truly upstairs: faint here
              "kitchen": {"x_m": 2.0, "y_m": 2.0, "z_m": 1.0, "floor_id": "main"}}     # the floor's own: the yardstick
    out = vf.find_mistakes(pts, placed, ROOMS)
    assert [f["source"] for f in out["findings"]] == ["upstairs"]
    f = out["findings"][0]
    assert f["kind"] == "other_floor" and f["found"]["floor_id"] == "main" and f["strong"] >= 3
    assert math.dist((f["found"]["x_m"], f["found"]["y_m"]), (3.0, 3.0)) < 1.0


def test_spots_all_on_one_side_judge_nothing():
    """Review: 8 spots in one room flagged correctly placed receivers elsewhere."""
    from padspan_engine import vacuum_findings as vf
    rx = {"a": (6.5, 2.0, "main"), "b": (7.0, 6.0, "main")}
    pts = _robot_points(rx, n_side=3, step=1.4)                           # spots in the Kitchen only (x 1..3.8)
    placed = {k: {"x_m": v[0], "y_m": v[1], "floor_id": "main"} for k, v in rx.items()}
    out = vf.find_mistakes(pts, placed, ROOMS)
    assert out["findings"] == [] and {t["why"] for t in out["thin"]} == {"around"}


def test_an_empty_floor_id_is_unknown_not_another_floor():
    from padspan_engine import vacuum_findings as vf
    pts = _robot_points({"x": (3.0, 3.0, "main")})
    out = vf.find_mistakes(pts, {"x": {"x_m": 3.0, "y_m": 3.0, "floor_id": ""}}, ROOMS)
    assert out["findings"] == [] and [f["source"] for f in out["fine"]] == ["x"]


def test_a_big_house_is_searched_coarse_then_fine():
    import time as _t
    from padspan_engine import vacuum_findings as vf
    rooms = {"All": {"type": "poly", "floor_id": "main", "points_m": [[0, 0], [20, 0], [20, 15], [0, 15]]}}
    rx = {f"r{i}": (1.0 + (i % 5) * 4.0, 1.0 + (i // 5) * 3.0, "main") for i in range(25)}
    pts = _robot_points(rx, n_side=20, step=0.75)                        # 400 spots, 25 receivers
    placed = {k: {"x_m": v[0], "y_m": v[1], "floor_id": "main"} for k, v in rx.items()}
    # This process's CPU time, not the wall clock: a machine busy with the rest of the suite (-n auto) took
    # over 10 s of wall clock for a few seconds of work.
    t0 = _t.process_time()
    out = vf.find_mistakes(pts, placed, rooms)
    assert _t.process_time() - t0 < 10 and out["findings"] == []
import itertools  # noqa: E402
