# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The owner's four graphics pieces and the robot's floors (2026-12-13): tests/js/gfx_four.mjs for the views, and the
server's part here (the floor read's answers, the robot's floor types, photos and carpets, the 3D file's floor colour,
the report's words)."""

from __future__ import annotations

import pytest

from padspan_engine import house3d_store as HS


def test_the_3d_file_keeps_a_floor_colour() -> None:
    owned, out, _ = HS._room_finish_entry("Den", {"floor": "tile", "floor_colour": "#AABBCC"})
    assert out == {"floor": "tile", "floor_colour": "#aabbcc"} and "floor_colour" in owned
    with pytest.raises(HS.EditError):
        HS._room_finish_entry("Den", {"floor_colour": "beige"})
