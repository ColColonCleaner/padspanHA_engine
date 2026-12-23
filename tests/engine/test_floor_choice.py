# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The floor by more than the loudest receivers (floor_choice.py, positioning_floor_choice): only where a house's own
test finds it clearly better, on spots it had not seen."""

from __future__ import annotations

import pytest
from padspan_engine.calibration_store import CalibrationStore


def test_the_match_measure_is_the_fingerprint_matchs_own():
    q, fp = {"a": -60.0, "b": -70.0, "c": -80.0}, {"a": -65.0, "b": -70.0, "d": -90.0}
    far, shared = CalibrationStore.match_distance(q, fp)
    assert shared == 2 and far == pytest.approx((2 * 2.5 ** 2 + 2 * 12.0 ** 2) / 4)
    assert CalibrationStore.match_distance(q, {"z": -60.0}) is None
