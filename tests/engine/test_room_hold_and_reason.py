# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""hold_last_room_s and room_reason_attribute: both OFF by default.

hold_last_room_s keeps showing the room a device had before a short signal
gap, in the snapshot only (the vote, smoothing, gate and re-entry reset are
unchanged). room_reason_attribute adds a "why this room" attribute to each
area sensor. With both at their defaults the snapshot and the entity must be
exactly what they were.
"""

from __future__ import annotations
from padspan_engine.settings_store import DEFAULT_SETTINGS


def test_defaults_are_off():
    assert DEFAULT_SETTINGS["hold_last_room_s"] == 0.0
    assert DEFAULT_SETTINGS["room_reason_attribute"] is False
