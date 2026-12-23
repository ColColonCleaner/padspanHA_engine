# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The match in numpy gives the answers of the old per-point loop (T0389).

calibration_store.fp_distances scores every point at once over a FingerprintMatrix, which knn_locate keeps until the
points change. The old loop is copied here word for word as the reference: the same distances, the same order, the
same answer from knn_locate, on random houses with receivers missing on either side."""

from __future__ import annotations

import math
import random

from padspan_engine.calibration_store import (
    KNN_K, KNN_WEIGHT_POWER, MISSING_SCANNER_PENALTY_DB, CalibrationStore, fingerprint_matrix, fp_distances,
)


def _w(d: float) -> float:
    """A neighbour's weight, written out: 1 over its RMS distance to the power KNN_WEIGHT_POWER."""
    return 1.0 / (math.sqrt(d) ** KNN_WEIGHT_POWER + 1e-3)


def _old_dist(query: dict[str, float], fp: dict[str, float], symmetric: bool = True) -> float | None:
    shared = set(query) & set(fp)
    if not shared:
        return None
    q_mean = sum(query[s] for s in shared) / len(shared)
    p_mean = sum(fp[s] for s in shared) / len(shared)
    sq_sum = sum(((query[s] - q_mean) - (fp[s] - p_mean)) ** 2 for s in shared)
    missing = max(0, len(query) - len(shared)) + (max(0, len(fp) - len(shared)) if symmetric else 0)
    return (sq_sum + missing * MISSING_SCANNER_PENALTY_DB ** 2) / (len(shared) + missing)


def _house(seed: int, n: int = 80) -> tuple[list[dict], list[dict[str, float]]]:
    rng = random.Random(seed)
    srcs = [f"s{i}" for i in range(9)]
    pts = []
    for i in range(n):
        heard = rng.sample(srcs, rng.randint(1, len(srcs)))
        pts.append({"id": str(i), "x_m": rng.uniform(0, 12), "y_m": rng.uniform(0, 9), "floor_id": rng.choice("ab"),
                    "room": rng.choice(["Hall", "Den", "Kitchen"]), "label": "",
                    "scanner_readings": [{"source": s, "mean_rssi": round(rng.uniform(-95, -45), 1)} for s in heard]})
    queries = [{s: round(rng.uniform(-95, -45), 1) for s in rng.sample(srcs + ["new"], rng.randint(1, 6))}
               for _ in range(40)]
    return pts, queries


def test_the_distances_equal_the_old_loop() -> None:
    for seed in (1, 2, 3):
        pts, queries = _house(seed)
        fps = [CalibrationStore._readings_to_map(p, frozenset()) for p in pts]
        fpm = fingerprint_matrix(fps)
        for sym in (True, False):
            for q in queries:
                dist, n_shared = fp_distances(fpm, q, symmetric=sym)
                for i, fp in enumerate(fps):
                    old = _old_dist(q, fp, sym)
                    if old is None:
                        assert math.isinf(dist[i]) and n_shared[i] == 0
                    else:
                        assert abs(dist[i] - old) < 1e-9, (seed, i, dist[i], old)


class _Store:
    """Enough of a CalibrationStore for knn_locate, with the old scoring beside it."""

    def __init__(self, pts):
        self.data = {"points": pts}

    _readings_to_map = staticmethod(CalibrationStore._readings_to_map)

    def excluded_sources(self):
        return frozenset()

    def match_points(self):
        return self.data["points"]


def test_knn_locate_gives_the_old_top_k() -> None:
    for seed in (4, 5):
        pts, queries = _house(seed)
        store = _Store(pts)
        fps = [CalibrationStore._readings_to_map(p, frozenset()) for p in pts]
        for q in queries:
            got = CalibrationStore.knn_locate(store, q)
            old = sorted(((d, i) for i, fp in enumerate(fps) if (d := _old_dist(q, fp)) is not None),
                         key=lambda t: t[0])[:KNN_K]
            if not old:
                assert got is None
                continue
            # The same k points: their weighted centroid over every floor is what knn_locate returns (one 3D space,
            # Projects T0389 A199). With no house model every floor sits at 0, so the heaviest floor holds the place.
            fl_w: dict[str, float] = {}
            for d, i in old:
                fl_w[pts[i]["floor_id"]] = fl_w.get(pts[i]["floor_id"], 0.0) + _w(d)
            best = max(fl_w, key=fl_w.get)
            w = [(_w(d), i) for d, i in old]
            x = sum(ww * pts[i]["x_m"] for ww, i in w) / sum(ww for ww, _ in w)
            assert got is not None and got["floor_id"] == best
            assert abs(got["x_m"] - round(x, 3)) < 2e-3, (seed, q, got, x)


def test_fewer_points_share_a_receiver_than_k() -> None:
    """Only 2 of 20 points share a receiver with the query: the match takes those 2, in distance order, and none of
    the points it cannot score (an infinite distance sorts after them; T0389 A188)."""
    assert KNN_K > 2
    pts = [{"id": str(i), "x_m": float(i), "y_m": 1.0, "floor_id": "a", "room": "Hall", "label": "",
            "scanner_readings": [{"source": "far", "mean_rssi": -70.0}]} for i in range(18)]
    pts += [{"id": "near1", "x_m": 2.0, "y_m": 8.0, "floor_id": "a", "room": "Den", "label": "",
             "scanner_readings": [{"source": "s1", "mean_rssi": -60.0}, {"source": "s2", "mean_rssi": -70.0}]},
            {"id": "near2", "x_m": 4.0, "y_m": 8.0, "floor_id": "a", "room": "Den", "label": "",
             "scanner_readings": [{"source": "s1", "mean_rssi": -61.0}, {"source": "s2", "mean_rssi": -75.0}]}]
    got = CalibrationStore.knn_locate(_Store(pts), {"s1": -60.0, "s2": -70.0})
    fps = [CalibrationStore._readings_to_map(p, frozenset()) for p in pts[-2:]]
    d = [_old_dist({"s1": -60.0, "s2": -70.0}, fp) for fp in fps]
    w = [_w(x) for x in d]
    assert got is not None and got["nearest_room"] == "Den", got
    assert abs(got["y_m"] - 8.0) < 2e-3 and abs(got["x_m"] - round((w[0] * 2.0 + w[1] * 4.0) / sum(w), 3)) < 2e-3, got
    assert CalibrationStore.knn_locate(_Store(pts[:18]), {"s1": -60.0}) is None


def test_the_matrix_is_kept_until_the_view_changes() -> None:
    pts, queries = _house(6, 30)
    store = _Store(pts)
    CalibrationStore.knn_locate(store, queries[0])
    first = store._fpm_kept[2]
    CalibrationStore.knn_locate(store, queries[1])
    assert store._fpm_kept[2] is first
    store.data["points"] = list(pts)                     # a new view: the points changed
    CalibrationStore.knn_locate(store, queries[2])
    assert store._fpm_kept[2] is not first
