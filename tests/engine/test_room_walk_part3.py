"""Walk a room (room_walk.py, setting calibration_room_walk, on by default since 2026-11-22).

The walk only ever adds points the user confirmed, marked source="room_walk";
replacing a walk touches only that room's room_walk points; every other
calibration point stays exactly as it was. Off, nothing changes anywhere.
"""

from __future__ import annotations

import pytest

from padspan_engine import room_walk as RW
from padspan_engine.settings_store import DEFAULT_SETTINGS


# ── On by default (2026-11-22), once for an install from before ─────────────

def test_on_by_default():
    assert DEFAULT_SETTINGS["calibration_room_walk"] is True
    assert DEFAULT_SETTINGS["room_walk_default_v1_applied"] is False


_WALK_PT = {"source": RW.SOURCE, "room": "Lounge"}


@pytest.mark.parametrize("stored, points, want", [
    (False, [], True),                                  # off only because it was the default
    (False, [{"source": "manual", "room": "Lounge"}], True),
    (False, [_WALK_PT], False),                         # a walk saved: it was on, someone turned it off
    (True, [_WALK_PT], True),
    (True, [], True),
])
def test_the_one_time_default_keeps_a_chosen_off(stored, points, want):
    from padspan_engine.settings_store import room_walk_default_stamp
    data = {**DEFAULT_SETTINGS, "calibration_room_walk": stored}
    assert room_walk_default_stamp(data, points) is True
    assert data["calibration_room_walk"] is want and data["room_walk_default_v1_applied"] is True
    # Once: an off chosen after it stays off, walks or not.
    data["calibration_room_walk"] = False
    assert room_walk_default_stamp(data, []) is False and data["calibration_room_walk"] is False
