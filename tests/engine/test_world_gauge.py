# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The world gauge is STORED, written once, and nothing else may set it.

`find_metre_anchor` divided a measured map's `scale_x_m` by its world
footprint, and `legacy_world_footprint` reads the stack. R3 derives the stack from
the metric record, so measuring the record's units off that stack would be
this project's own bug class relocated — a quantity defined in terms of the
thing defined in terms of it. The gauge had to stop being measured before R3
could be built, or R3 would be built on a loop.

What that costs is one stored field and one rule: WRITE ONCE. A gauge that
re-measured on every write would be the per-render measurement again with a
delay on it, and the failure would be worse for being sticky — the house's
metre scale moving whenever a map was added, re-measured or re-ordered,
silently rescaling every room and every scanner that had not moved.
"""

from __future__ import annotations

import pytest

from padspan_engine import fabric_truth


def test_the_metre_conversion_refuses_a_gaugeless_gauge_rather_than_defaulting() -> None:
    """The deleted 20 m fallback must not come back through the back door.

    `_gauge_scale` is the one function every metre conversion goes through,
    and every caller reaches it via `metre_gauge`, which has already refused an
    unusable gauge — so this is unreachable today. "Unreachable today" is
    exactly the argument that kept the fabricated 20 m house alive for a
    release. A default here would be that fallback rebuilt in the worst
    possible place, and silent: a house drawn at a scale nobody measured.
    """
    assert fabric_truth._gauge_scale({"m_per_unit": 20.0}) == 20.0
    for bad in ({}, {"m_per_unit": None}, {"m_per_unit": 0},
                {"m_per_unit": -1}, {"m_per_unit": float("nan")}):
        with pytest.raises((KeyError, TypeError, ValueError)):
            fabric_truth._gauge_scale(bad)
