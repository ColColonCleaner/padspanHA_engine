# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The floor by more than the loudest receivers (floor_choice.py, positioning_floor_choice): only where a house's own
test finds it clearly better, on spots it had not seen."""

from __future__ import annotations

import pytest
from padspan_engine import floor_choice as fc


def test_the_weights_lean_on_the_loudest_two_until_spots_say_otherwise():
    assert fc.learn([]) == tuple(round(v, 4) for v in fc.START)
    one = [({"main": (-11.0, -1.0, -2.0), "upper": (-12.0, -1.0, -2.0)}, "main")]
    assert fc.learn(one)[0] == pytest.approx(fc.START[0], abs=0.15)
    # Nothing but the fingerprints tells these floors apart: they get the weight, and never a negative one for the rest.
    rows = [({"main": (-11.0, -1.0, -a), "upper": (-11.0, -1.0, -b)}, "main" if a < b else "upper")
            for a, b in ((1.0, 4.0), (5.0, 2.0)) for _ in range(40)]
    w = fc.learn(rows)
    assert w[2] > 1.0 and min(w) >= 0.0
