# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The fingerprint match's neighbour weights (Projects T0389 A195).

Each of the k nearest points weighs knn_weight: its point weight over its RMS distance in dB to the power
KNN_WEIGHT_POWER. A spot that matches clearly best then holds the place, where a weight of 1 / RMS let two
slightly worse neighbours pull the place a metre away. Points that match equally well still give their mean place."""

from __future__ import annotations

import math

from padspan_engine.calibration_store import (
    KNN_K, KNN_WEIGHT_POWER, CalibrationStore, knn_weight,
)

QUERY = {"s1": -60.0, "s2": -70.0, "s3": -80.0, "s4": -65.0}


def _point(pid: str, x: float, y: float, deltas: tuple[float, ...], room: str = "Hall") -> dict:
    return {"id": pid, "x_m": x, "y_m": y, "floor_id": "a", "room": room, "label": "",
            "scanner_readings": [{"source": s, "mean_rssi": QUERY[s] + d} for s, d in zip(QUERY, deltas)]}


class _Store:
    """Enough of a CalibrationStore for knn_locate."""

    def __init__(self, pts):
        self.data = {"points": pts}

    _readings_to_map = staticmethod(CalibrationStore._readings_to_map)

    def excluded_sources(self):
        return frozenset()

    def match_points(self):
        return self.data["points"]


def test_the_weight_falls_with_the_power_of_the_rms_distance() -> None:
    assert KNN_WEIGHT_POWER == 8.0
    assert knn_weight(4.0) == 1.0 / (2.0 ** 8 + 1e-3)
    assert knn_weight(4.0, 2.0) == 2.0 / (2.0 ** 8 + 1e-3)
    assert knn_weight(0.0) == 1.0 / 1e-3


def test_a_spot_that_matches_clearly_best_holds_the_place() -> None:
    """The own spot at (0, 0) is 1dB RMS from the query; two neighbours 3m away are 1.77dB RMS from it. The old weight
    of 1 / RMS put the place 1.13m from the spot. The new weight keeps it within 0.1m."""
    assert KNN_K == 3
    pts = [_point("own", 0.0, 0.0, (1.0, -1.0, 1.0, -1.0)),
           _point("east", 3.0, 0.0, (2.0, -2.0, 1.5, -1.5)),
           _point("north", 0.0, 3.0, (-2.0, 2.0, -1.5, 1.5))]
    got = CalibrationStore.knn_locate(_Store(pts), dict(QUERY))
    assert got is not None and got["floor_id"] == "a"
    assert math.hypot(got["x_m"], got["y_m"]) < 0.1, got
    # The old weight, for the record: the same three points put the place over a metre from the own spot.
    old = [1.0 / (math.sqrt(d) + 1e-3) for d in (1.0, 3.125, 3.125)]
    assert math.hypot(3.0 * old[1] / sum(old), 3.0 * old[2] / sum(old)) > 1.0


def test_points_that_match_equally_well_give_their_mean_place() -> None:
    deltas = (2.0, -2.0, 1.5, -1.5)
    pts = [_point("a", 0.0, 0.0, deltas), _point("b", 3.0, 0.0, deltas), _point("c", 0.0, 3.0, deltas)]
    got = CalibrationStore.knn_locate(_Store(pts), dict(QUERY))
    assert got is not None
    assert abs(got["x_m"] - 1.0) < 2e-3 and abs(got["y_m"] - 1.0) < 2e-3, got
