# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Each device's own strength, solved beside its place (tx_scale.py, radio model kind "scale", T0389).

The owner, 2026-12-16: "a loud beacon in the same location as a quiet beacon should get the exact same location if the
model has learned enough", and "The ones I have use differing power levels." ESPresense Companion solves a distance
scale beside the place (NelderMeadMultilateralizer.cs); kind "scale" does the same, chosen by the house's own test.
Run through the real live solver (presence_coordinator._smooth_room) on tests/test_honest_accuracy.py's house.
"""

from __future__ import annotations
from padspan_engine import tx_scale as ts


def test_the_search_keeps_the_least_error_and_falls_back_to_one():
    # A place whose geometric distances are half the measured ones: k = 2 fits them, and Companion's penalty
    # 25 (1 - k)^2 weighs against it. The least of (k - 2)^2 * 14 / 3 + 25 (1 - k)^2 is at k = 1.157, on the grid 1.15.
    pairs = [(1.0, 2.0), (2.0, 4.0), (3.0, 6.0)]
    xy, k = ts.best(lambda k: ((0.0, 0.0), pairs))
    assert k == 1.15 and xy == (0.0, 0.0)
    assert ts.best(lambda k: ((1.0, 1.0), pairs[:2]))[1] == 1.0          # two receivers score nothing
    assert ts.near(1.0) == (0.95, 1.0, 1.05) and ts.near(0.5) == (0.5, 0.55) and ts.near(1.5) == (1.45, 1.5)
    assert abs(ts.offset_db(0.5, 2.5) - 7.53) < 0.01
