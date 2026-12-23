"""Walk a room (room_walk.py, setting calibration_room_walk, on by default since 2026-11-22).

The walk only ever adds points the user confirmed, marked source="room_walk";
replacing a walk touches only that room's room_walk points; every other
calibration point stays exactly as it was. Off, nothing changes anywhere.
"""

from __future__ import annotations

import asyncio
import copy
import random
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from padspan_engine import room_walk as RW
from padspan_engine.calibration_store import CalibrationStore


class _Model:
    def map_frac_to_metres(self, x, y, map_id):
        return (x * 10.0, y * 10.0)

    def metres_to_map_frac(self, x, y, map_id):
        return (x / 10.0, y / 10.0)

    def room_geometry_m(self):
        return {"Lounge": {"type": "poly", "floor_id": "ground",
                           "points_m": [[0, 0], [4, 0], [4, 2], [0, 2], [0, 0]]},
                "Office": {"type": "circle", "floor_id": "ground", "cx_m": 7.0, "cy_m": 1.0, "r_m": 1.0}}

    def room_meta(self):
        return {}

    def floor_base_elevations_m(self):
        return {"ground": 0.0}


def _store(points):
    s = CalibrationStore.__new__(CalibrationStore)
    s.engine = SimpleNamespace(data={})
    s.store = AsyncMock()
    s.data = {"points": copy.deepcopy(points), "model": {"k": 1}}
    s._model = _Model()
    s._async_train_rf = AsyncMock()
    return s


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


def _run(coro):
    return asyncio.run(coro)


# ── Saving: only room_walk points, only after confirm, nothing else touched ──

def _walk_pts(n=90):
    return [{"map_id": "m", "x_frac": 0.5, "y_frac": 0.5, "floor_id": "ground", "device_id": "phone",
             "duration_s": 15, "scanner_readings": r}
            for r in RW.slice_readings(_polls({"a": -60.0, "b": -65.0}, n=n))]


def test_save_adds_only_room_walk_points_and_leaves_the_rest_untouched():
    s = _store(EXISTING)
    res = _run(s.async_add_room_walk("Lounge", _walk_pts()))
    assert res["added"] == RW.WALK_SLICES and res["replaced"] == 0
    assert s.data["points"][:3] == EXISTING           # byte-for-byte as they were
    new = s.data["points"][3:]
    assert all(p["source"] == "room_walk" and p["room"] == "Lounge" and p["walk_id"] == res["walk_id"]
               and p["label"] == "[walk] Lounge" for p in new)
    assert s.data["model"] == {"k": 1}


def test_a_room_with_a_walk_is_refused_without_confirm():
    s = _store(EXISTING)
    try:
        _run(s.async_add_room_walk("Office", _walk_pts()))
        raise AssertionError("should refuse")
    except ValueError as e:
        assert "already has a walk" in str(e)
    assert s.data["points"] == EXISTING
    s.store.async_save.assert_not_called()


def test_replace_touches_only_that_rooms_walk_points():
    s = _store(EXISTING + [_pt("cp_walk_kitchen", "Kitchen", {"a": -49.0}, source="room_walk")])
    res = _run(s.async_add_room_walk("Office", _walk_pts(), replace=True))
    ids = [p["id"] for p in s.data["points"]]
    assert res["replaced"] == 1 and "cp_walk_office" not in ids
    assert ids[:3] == ["cp_kitchen", "cp_auto", "cp_walk_kitchen"]   # the Office [auto] point stays
    assert s.data["points"][0] == EXISTING[0] and s.data["points"][1] == EXISTING[1]


def test_remove_takes_only_that_rooms_walk():
    s = _store(EXISTING)
    assert _run(s.async_remove_room_walk("Kitchen")) == 0
    assert _run(s.async_remove_room_walk("Office")) == 1
    assert s.data["points"] == EXISTING[:2]


def test_an_ordinary_point_save_is_unchanged():
    s = _store([])
    p = _run(s.async_add_point({"map_id": "m", "x_frac": 0.5, "y_frac": 0.5, "room": "Den", "source": "room_walk",
                                "scanner_readings": [{"source": "a", "rssi_samples": [-60, -61, -62]}]}))
    assert "source" not in p and "walk_id" not in p


# ── Walk points train k-NN only, never the path-loss fits ─────────────────────

class _ScannerModel(_Model):
    def scanner_positions_m(self):
        return {"a": {"x_m": 0.0, "y_m": 0.0}}

    def scanner_absolute_z_m(self):
        return {}


def _surveyed():
    # Real spots along a line from scanner a, RSSI on a clean -59 - 25*log10(d).
    import math
    return [_pt(f"cp{i}", "Kitchen", {"a": -59.0 - 25.0 * math.log10(d)}, x_m=d, y_m=0.0)
            for i, d in enumerate((1.0, 2.0, 3.0, 5.0, 8.0))]


def _walked():
    # A walk sits at the room's middle but was heard all over it: its RSSI
    # says nothing about the distance from the middle to the scanner.
    return [_pt(f"rw{i}", "Office", {"a": -95.0 + i}, x_m=1.5, y_m=0.0, source="room_walk", walk_id="rw_x")
            for i in range(6)]


def test_walk_points_never_feed_the_path_loss_fit():
    from padspan_engine.heldout import SpatialSite
    plain, walked = _store(_surveyed()), _store(_surveyed() + _walked())
    plain._model = walked._model = _ScannerModel()
    assert plain.fit_path_loss("a") is not None
    assert walked.fit_path_loss("a") == plain.fit_path_loss("a")
    site = SpatialSite(positions={"a": (0.0, 0.0, "ground")}, fit_sources={"a"}, ref=-59.0, n_exp=2.5)
    pts = _surveyed() + _walked()
    per, sums = site.fit_terms(pts, frozenset())["a"]
    assert set(per) == set(range(5)) and sums == site.fit_terms(_surveyed(), frozenset())["a"][1]


def test_walk_points_still_train_knn():
    from padspan_engine.heldout import _HeldIn
    pts = [_pt(f"cp{i}", "Kitchen", {"a": -50.0 - i, "b": -80.0}) for i in range(4)] +         [_pt(f"rw{i}", "Office", {"a": -82.0 - i, "b": -52.0}, x_m=7.0, y_m=1.0, source="room_walk")
         for i in range(6)]
    hit = CalibrationStore.knn_locate(_HeldIn(pts, frozenset()), {"a": -83.0, "b": -53.0}, k=3)
    assert hit and hit["nearest_room"] == "Office"


def test_before_and_after_a_walk_are_scored_on_the_same_spots():
    from padspan_engine import heldout as H
    base = [_pt(f"cp{i}", "Kitchen" if i % 2 else "Office",
                {"a": -50.0 - 4 * i, "b": -80.0 + 4 * i}, x_m=2.0 * i, y_m=0.0) for i in range(8)]
    before = H.evaluate(base)
    after = H.evaluate(base + _walked())
    assert before and after and after["knn"]["spots"] == before["knn"]["spots"] == 8
    assert after["knn"]["room_spots"] == before["knn"]["room_spots"]


def test_remove_finds_a_long_room_name_the_way_save_stored_it():
    long = "R" * 150
    s = _store(EXISTING)
    _run(s.async_add_room_walk(long, _walk_pts()))
    assert s.data["points"][-1]["room"] == long[:120]
    assert _run(s.async_remove_room_walk(long)) == RW.WALK_SLICES
    assert s.data["points"] == EXISTING
