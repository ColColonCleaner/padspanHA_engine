# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""What the robot found (vacuum_findings.found, ws_vacuum.ws_vacuum_found_act; 2026-11-29).

An invented house: Kitchen and Hall side by side, a Den beside the Kitchen a wall apart, a strip of floor no room
covers. The Beacon program's records are shaped like the real ones (robot_beacon.py _write_pause / _write_outing):
each reading's truth and per-second bins, each clean's track. Receivers, rooms and points are invented.
"""

from __future__ import annotations
import math
from padspan_engine import vacuum_findings as vf

ROOMS = {
    "Kitchen": {"type": "poly", "floor_id": "main", "points_m": [[0, 0], [5, 0], [5, 4], [0, 4]]},
    "Hall": {"type": "poly", "floor_id": "main", "points_m": [[5, 0], [9, 0], [9, 4], [5, 4]]},
    "Den": {"type": "poly", "floor_id": "main", "points_m": [[0, 4.3], [5, 4.3], [5, 8], [0, 8]]},
}
RX = {"AA:00:00:00:00:01": (1.0, 1.0), "AA:00:00:00:00:02": (4.5, 3.5), "AA:00:00:00:00:03": (7.5, 1.0),
      "AA:00:00:00:00:04": (8.5, 3.5), "AA:00:00:00:00:05": (2.5, 6.0)}
PLACED = {k: {"x_m": v[0], "y_m": v[1], "z_m": 2.2, "floor_id": "main"} for k, v in RX.items()}
SPOTS = [(x + 0.5, y + 0.5) for x in range(0, 9, 2) for y in range(0, 4, 1)]       # 20 spots over Kitchen and Hall


def _rssi(src, x, y, off=0.0):
    rx, ry = RX[src]
    d = math.sqrt((x - rx) ** 2 + (y - ry) ** 2 + 2.1 ** 2)
    return round(-59.0 - 25.0 * math.log10(d) + off, 1)


def _pause(i, x, y, offsets=None, packets=None, outing="bo_1", sampler="every", skip=()):
    rx = {}
    for src in RX:
        if src in skip:
            continue
        v = _rssi(src, x, y, (offsets or {}).get(src, 0.0) if not callable(offsets) else offsets(src, x, y))
        n = (packets or {}).get(src, 60)
        rx[src] = [[0, n // 2, v, round(v) - 2, round(v) + 2], [59, n - n // 2, v, round(v) - 2, round(v) + 2]]
    return {"v": 1, "kind": "pause", "id": f"bp_{i}", "ts": 1800000000.0 + i, "outing": outing,
            "truth": {"x_m": x, "y_m": y, "floor_id": "main", "room": ""}, "readings": {"sampler": sampler, "rx": rx}}


def _outing(oid="bo_1", track=(), proven=(), came_off=False, frame="ok"):
    return {"v": 1, "kind": "outing", "id": oid, "ts": 1800000500.0, "floor_id": "main", "frame": frame,
            "came_off": came_off, "tag": {p: "proven" for p in proven},
            "track": [[i * 2.0, x, y, 0.0] for i, (x, y) in enumerate(track)]}


def _records(offsets=None, packets=None, skip=(), spots=SPOTS):
    ps = [_pause(i, x, y, offsets, packets, skip=skip) for i, (x, y) in enumerate(spots)]
    return ps + [_outing(proven=[p["id"] for p in ps])]


def _line(a, b, step=0.25):
    n = max(1, int(math.dist(a, b) / step))
    return [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n + 1)]


def _kinds(out):
    return [(f["kind"], f.get("source") or tuple(f.get("rooms") or ())) for f in out["found"]]


# ── the readings ──────────────────────────────────────────────────────────────────────────────────────────────────

def test_beacon_points_take_every_reading_but_those_after_the_tag_came_off():
    recs = [_pause(1, 1.5, 1.5), _pause(2, 2.5, 1.5), _pause(3, 3.5, 1.5, outing="bo_2"),
            {**_pause(4, 4.5, 1.5), "kind": "still", "readings": {"sampler": "buffer", "rx": {}}},
            {**_pause(5, 6.5, 1.5), "kind": "dock"},
            _outing("bo_1", proven=["bp_1"]), _outing("bo_2", proven=["bp_3"], came_off=True)]
    recs[6]["tag"]["bp_3"] = "left_out"
    pts = vf.beacon_points(recs)
    assert [p["id"] for p in pts] == ["beacon:bp_1", "beacon:bp_2", "beacon:bp_5"]       # 3 read after its tag came off, 4 heard none
    p = pts[0]
    assert p["label"].startswith("[robot]") and p["span_s"] == 60.0 and len(p["scanner_readings"]) == len(RX)
    r = next(x for x in p["scanner_readings"] if x["source"] == "AA:00:00:00:00:01")
    assert r["packets"] == 60 and r["mean_rssi"] == _rssi("AA:00:00:00:00:01", 1.5, 1.5)
    assert pts[2]["span_s"] == 60.0


def test_a_clean_whose_frame_moved_gives_no_track():
    recs = [_outing("a", track=[(1, 1), (2, 1)]), _outing("b", track=[(1, 1), (2, 1)], frame="moved")]
    assert [t[0] for t in vf.tracks(recs)] == ["a"]


# ── operation ─────────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_receiver_far_weaker_everywhere_is_said_once_and_the_others_are_not():
    out = vf.found([], PLACED, ROOMS, _records(offsets={"AA:00:00:00:00:03": -18.0}), [], [])
    weak = [f for f in out["found"] if f["kind"] == "weak"]
    assert [f["source"] for f in weak] == ["AA:00:00:00:00:03"]
    assert weak[0]["group"] == "operation" and weak[0]["confidence"] == "high" and weak[0]["evidence"]["weaker_db"] >= 12


def test_weak_on_one_side_names_the_rooms_there():
    def off(src, x, y):
        return -16.0 if src == "AA:00:00:00:00:02" and x > 5 else 0.0
    out = vf.found([], PLACED, ROOMS, _records(offsets=off), [], [])
    side = [f for f in out["found"] if f["kind"] == "weak_side"]
    assert [f["source"] for f in side] == ["AA:00:00:00:00:02"] and side[0]["evidence"]["rooms"] == ["Hall"]


def test_a_receiver_never_heard_near_its_spot_is_silent():
    placed = {**PLACED, "AA:00:00:00:00:09": {"x_m": 2.0, "y_m": 2.0, "z_m": 2.2, "floor_id": "main"}}
    out = vf.found([], placed, ROOMS, _records(), [], [])
    assert ("silent", "AA:00:00:00:00:09") in _kinds(out)


def test_one_catching_few_packets_is_said_where_it_hears_well():
    out = vf.found([], PLACED, ROOMS, _records(packets={"AA:00:00:00:00:01": 4}), [], [])
    few = [f for f in out["found"] if f["kind"] == "few_packets"]
    assert [f["source"] for f in few] == ["AA:00:00:00:00:01"] and few[0]["evidence"]["per_min"] == 4.0


def test_a_few_readings_say_nothing():
    recs = _records(offsets={"AA:00:00:00:00:03": -18.0}, packets={"AA:00:00:00:00:01": 4}, spots=SPOTS[:2])
    out = vf.found([], PLACED, ROOMS, recs, [], [])
    assert [f for f in out["found"] if f["group"] == "operation"] == []


def test_a_correct_house_finds_nothing():
    out = vf.found([], PLACED, ROOMS, _records(), [], [])
    assert out["found"] == [] and out["spots"] == len(SPOTS)


# ── mapping ───────────────────────────────────────────────────────────────────────────────────────────────────────

def test_floor_no_room_covers_is_found_after_two_cleans_and_a_strip_is_one_rooms_edge():
    gap = _line((9.6, 0.5), (11.5, 0.5)) + _line((11.5, 1.5), (9.6, 1.5)) + _line((9.6, 2.5), (11.5, 2.5))
    strip = _line((0.5, -0.4), (3.5, -0.4))
    recs = [_outing("a", track=gap + strip), _outing("b", track=gap + strip)]
    out = vf.found([], PLACED, ROOMS, recs, [], [])
    m = {f["kind"]: f for f in out["found"] if f["group"] == "mapping"}
    assert set(m) == {"no_room", "edge_out"}
    assert m["edge_out"]["rooms"] == ["Kitchen"] and m["edge_out"]["evidence"]["past_m"] <= 1.0
    assert m["no_room"]["rooms"] == ["Hall"] and m["no_room"]["evidence"]["area_m2"] >= 1.0
    one = vf.found([], PLACED, ROOMS, [_outing("a", track=gap)], [], [])
    assert [f for f in one["found"] if f["group"] == "mapping"] == []                  # one short clean: nothing yet


# ── doors and openings ────────────────────────────────────────────────────────────────────────────────────────────

def _cross(times, y=2.0, a=(4.0,), b=(6.0,)):
    out = []
    for i in range(times):
        out += _line((a[0], y), (b[0], y)) if i % 2 == 0 else _line((b[0], y), (a[0], y))
    return out


def test_three_crossings_ask_about_a_door_and_two_do_not():
    out = vf.found([], PLACED, ROOMS, [_outing("a", track=_cross(3))], [], [])
    door = [f for f in out["found"] if f["group"] == "doors"]
    assert [(f["kind"], f["rooms"]) for f in door] == [("opening", ["Hall", "Kitchen"])]
    f = door[0]
    assert abs(f["at"]["x_m"] - 5.0) < 0.2 and vf.DOOR_W[0] <= f["width_m"] <= vf.DOOR_W[1]
    assert abs(f["seg"][0][0] - 5.0) < 0.2 and abs(f["seg"][1][0] - 5.0) < 0.2           # along the boundary
    two = vf.found([], PLACED, ROOMS, [_outing("a", track=_cross(2))], [], [])
    assert [f for f in two["found"] if f["group"] == "doors"] == []


def test_crossing_freely_along_a_long_boundary_is_an_open_space():
    track = []
    for y in (0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5):
        track += _cross(1, y=y)
    out = vf.found([], PLACED, ROOMS, [_outing("a", track=track)], [], [])
    door = [f for f in out["found"] if f["group"] == "doors"]
    assert [f["kind"] for f in door] == ["open_space"] and door[0]["evidence"]["span_m"] >= vf.OPEN_SPACE_M


def test_crossing_a_wall_padspan_has_asks_about_a_missing_door():
    wall = {"id": "bar_x", "name": "Wall K-H", "material": "custom", "attenuation_dbm": 6, "floor_id": "main",
            "points_m": [[5.0, 0.0], [5.0, 4.0]]}
    out = vf.found([], PLACED, ROOMS, [_outing("a", track=_cross(4))], [wall], [])
    door = [f for f in out["found"] if f["group"] == "doors"]
    assert [f["kind"] for f in door] == ["door_missing"] and door[0]["barrier"]["id"] == "bar_x"


def test_a_door_never_used_between_two_rooms_cleaned_often_is_asked_about():
    door = {"id": "bar_d", "name": "Door K-D", "material": "custom", "attenuation_dbm": 6, "floor_id": "main",
            "points_m": [[2.0, 4.15], [3.0, 4.15]], "linked_entity_id": "binary_sensor.k_d"}
    trk = _line((1, 1), (4, 3)) + _line((4, 5), (1, 7))                                    # both rooms, never through
    recs = [_outing(f"o{i}", track=trk) for i in range(3)]
    out = vf.found([], PLACED, ROOMS, recs, [door], [])
    asked = [f for f in out["found"] if f["kind"] == "door_unused"]
    assert len(asked) == 1 and asked[0]["rooms"] == ["Den", "Kitchen"] and asked[0]["barrier"]["id"] == "bar_d"
    two = vf.found([], PLACED, ROOMS, recs[:2], [door], [])
    assert not [f for f in two["found"] if f["kind"] == "door_unused"]


# ── calibration (listed, never changed) ───────────────────────────────────────────────────────────────────────────

def _cal(pid, x, y, room, fp, floor="main"):
    return {"id": pid, "x_m": x, "y_m": y, "floor_id": floor, "room": room, "label": "Phone",
            "scanner_readings": [{"source": s, "mean_rssi": v} for s, v in fp.items()]}


def test_a_point_named_for_another_room_is_listed_and_bad_points_are_the_cleanup_cards():
    recs = _records()
    here = {s: _rssi(s, 1.5, 1.5) for s in RX}
    cal = [_cal("cp_label1", 1.4, 1.6, "Den", {s: v - 9 for s, v in here.items()}),
           _cal("cp_far1", 2.5, 7.5, "Den", here), _cal("cp_far2", 2.5, 7.5, "Den", here)]
    # Stale points where the robot stood: their shape no longer matches what the receivers hear there.
    for i, (x, y) in enumerate(SPOTS):
        cal.append(_cal(f"cp_old{i}", x, y, "", {s: _rssi(s, x, y) + (12 if k % 2 else -12) for k, s in enumerate(RX)}))
    out = vf.found(cal, PLACED, ROOMS, recs, [], cal)
    by = {f["kind"]: f for f in out["found"] if f["group"] == "calibration"}
    assert by["cal_label"]["points"] == ["cp_label1"] and by["cal_label"]["drawn_room"] == "Kitchen"
    assert set(by) == {"cal_label"}                          # the two far ones: Cleanup's list, one check for every card
    assert {i for p in vf.cleanup_points(cal, vf.beacon_points(recs))["points"] for i in p["ids"]} == {"cp_far1", "cp_far2"}


# ── ranking, ids, and nothing changed ─────────────────────────────────────────────────────────────────────────────

def test_findings_are_ranked_by_how_sure_then_group_and_their_ids_stay():
    recs = _records(offsets={"AA:00:00:00:00:03": -18.0}) + [_outing("c", track=_cross(3))]
    a = vf.found([], PLACED, ROOMS, recs, [], [])
    b = vf.found([], PLACED, ROOMS, list(reversed(recs)), [], [])
    assert [f["id"] for f in a["found"]] == [f["id"] for f in b["found"]]
    order = [(vf.SURE[f["confidence"]], vf.GROUPS.index(f["group"])) for f in a["found"]]
    assert order == sorted(order) and len({f["id"] for f in a["found"]}) == len(a["found"])


# ── answers ───────────────────────────────────────────────────────────────────────────────────────────────────────

WALL = {"id": "bar_w", "name": "Wall", "material": "custom", "attenuation_dbm": 6, "floor_id": "main",
        "points_m": [[5.0, 0.0], [5.0, 4.0]]}
DOOR_Q = {"kind": "opening", "group": "doors", "floor_id": "main", "rooms": ["Hall", "Kitchen"],
          "seg": [[5.0, 1.5], [5.0, 2.5]]}


def test_door_open_cuts_the_opening_out_of_the_wall_and_keeps_its_id():
    plan = vf.plan_answer(DOOR_Q, "door_open", [WALL], ROOMS)
    assert plan["remove"] == [] and plan["before"] == [WALL]
    first, second = plan["set"]
    assert first["id"] == "bar_w" and first["points_m"] == [[5.0, 0.0], [5.0, 1.5]]
    assert "id" not in second and second["points_m"] == [[5.0, 2.5], [5.0, 4.0]] and second["material"] == "custom"
    whole = vf.plan_answer({**DOOR_Q, "seg": [[5.0, 0.0], [5.0, 4.0]]}, "door_open", [WALL], ROOMS)
    assert whole["remove"] == ["bar_w"] and whole["set"] == []


def test_door_closed_adds_a_door_only_where_there_is_no_wall():
    plan = vf.plan_answer(DOOR_Q, "door_closed", [], ROOMS)
    assert plan["remove"] == [] and plan["before"] == [] and len(plan["set"]) == 1
    d = plan["set"][0]
    assert "id" not in d and d["points_m"] == [[5.0, 1.5], [5.0, 2.5]] and d["attenuation_dbm"] > 0
    assert vf.plan_answer(DOOR_Q, "door_closed", [WALL], ROOMS)["set"] == []


def test_open_space_opens_the_walls_between_the_two_rooms_only():
    other = {**WALL, "id": "bar_o", "points_m": [[0.0, 0.0], [0.0, 4.0]]}
    plan = vf.plan_answer({**DOOR_Q, "kind": "open_space"}, "open_space", [WALL, other], ROOMS)
    assert [b["id"] for b in plan["set"]] == ["bar_w"] and plan["set"][0]["material"] == "open"
    assert plan["set"][0]["attenuation_dbm"] == 0.0 and plan["before"] == [WALL]


def test_wall_merge_and_later_change_nothing():
    for ans in ("wall", "merge", "later"):
        assert vf.plan_answer(DOOR_Q, ans, [WALL], ROOMS) == {"set": [], "remove": [], "before": []}
