"""Walk a room (room_walk.py, setting calibration_room_walk, on by default since 2026-11-22).

The walk only ever adds points the user confirmed, marked source="room_walk";
replacing a walk touches only that room's room_walk points; every other
calibration point stays exactly as it was. Off, nothing changes anywhere.
"""

from __future__ import annotations
import random

from padspan_engine import room_walk as RW


def _pt(pid, room, readings, **extra):
    return {"id": pid, "map_id": "m", "x_frac": 0.2, "y_frac": 0.3, "x_m": 2.0, "y_m": 3.0,
            "floor_id": "ground", "room": room, "label": "", "device_id": "phone",
            "scanner_readings": [{"source": s, "name": s, "rssi_samples": [v] * 5, "mean_rssi": v,
                                  "std_rssi": 0.0, "sample_count": 5} for s, v in readings.items()],
            **extra}


EXISTING = [
    _pt("cp_kitchen", "Kitchen", {"a": -50.0, "b": -80.0}),
    _pt("cp_auto", "Office", {"a": -85.0, "b": -55.0}, label="[auto] tag"),
    _pt("cp_walk_office", "Office", {"a": -84.0, "b": -56.0}, source="room_walk", walk_id="rw_old"),
]


def _polls(base, n=90, seed=1):
    rnd = random.Random(seed)
    return [{s: v + rnd.uniform(-3, 3) for s, v in base.items()} for _ in range(n)]


# ── The pure part, on synthetic walks ───────────────────────────────────────

def test_polls_are_cleaned_and_masked():
    polls = RW.clean_polls([{"a": -60, "b": "x", "c": True, "d": 5.0, "gone": -70}, "junk", {}],
                           excluded=frozenset({"gone"}))
    assert polls == [{"a": -60.0}, {}]


def test_summary_counts_and_says_how_distinct_the_room_is():
    walk = _polls({"a": -52.0, "b": -79.0})
    s = RW.summarize(walk, "Lounge", EXISTING)
    assert s["polls"] == 90 and s["samples"] == 180 and s["scanners"] == 2 and s["enough"]
    assert s["nearest_room"] == "Kitchen" and s["looks"] == "similar"   # it reads like the kitchen
    far = RW.summarize(_polls({"a": -70.0, "b": -70.0, "c": -60.0}), "Hall", EXISTING)
    assert far["looks"] == "distinct" and far["gap_db"] >= RW.DISTINCT_DB
    assert RW.summarize(walk, "Office", EXISTING)["previous_walk_points"] == 1
    assert not RW.summarize(walk[:5], "Lounge", EXISTING)["enough"]
    assert RW.summarize(walk, "Lounge", [])["looks"] == "unknown"


def test_the_walk_is_cut_into_consecutive_slices():
    walk = _polls({"a": -60.0}, n=60)
    sl = RW.slice_readings(walk)
    assert len(sl) == RW.WALK_SLICES
    assert sum(len(r[0]["rssi_samples"]) for r in sl) == 60
    assert sl[0][0]["rssi_samples"] == [p["a"] for p in walk[:10]]


def test_room_centre():
    assert RW.room_centre_m({"points_m": [[0, 0], [4, 0], [4, 2], [0, 2], [0, 0]]}) == (2.0, 1.0)
    assert RW.room_centre_m({"cx_m": 1, "cy_m": 2}) == (1.0, 2.0)
    assert RW.room_centre_m({"points_m": [[0, 0]]}) is None and RW.room_centre_m(None) is None


# ── Field signal ─────────────────────────────────────────────────────────────

def test_report_buckets_only_when_on_and_walked():
    on = {"calibration_room_walk": True}
    assert RW.report_buckets({}, EXISTING, "up") is None
    assert RW.report_buckets(on, EXISTING[:2], "up") is None
    assert RW.report_buckets(on, EXISTING, "up") == {"walks": "1", "change": "up"}
    assert RW.report_buckets(on, EXISTING, None) == {"walks": "1"}
    assert RW.change_word({"knn": {"rooms_right_pc": 80}}, {"knn": {"rooms_right_pc": 81}}) == "same"
    assert RW.change_word(None, {"knn": {"rooms_right_pc": 81}}) is None
