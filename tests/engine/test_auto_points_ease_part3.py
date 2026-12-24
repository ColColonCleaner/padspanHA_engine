# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Easing out the calibration points PadSpan takes by itself from pinned beacons (the owner, 2026-12-12: "see if you can
ease your way out of this, and fix it in the future", "Don't screw up peoples houses!").

A new house never starts taking them. A house that has them keeps every one, keeps taking them as before, and its owner
is told once, with a button to stop. Off means off, whatever else is on. A switch nobody pressed is never reported as
somebody's choice.
"""

from __future__ import annotations
AUTO = {"id": "a1", "label": "[auto] Bag", "device_id": "bag"}
MINE = {"id": "m1", "label": "By the sofa", "device_id": "bag"}
ROBOVAC = {"id": "r1", "label": "[robot] rr_1 Kitchen (tag 0.1 m above the floor)", "device_id": "rt"}


# ── told once ────────────────────────────────────────────────────────────────

async def test_calibration_says_how_many_there_are(monkeypatch):
    from padspan_engine import ws_calibration as wc
    from padspan_engine.calibration_store import CalibrationStore
    cal = CalibrationStore.__new__(CalibrationStore)
    cal.data = {"points": [MINE, ROBOVAC, AUTO, dict(AUTO, id="a2"), dict(AUTO, id="a3", device_id="tag")]}
    assert wc._auto_points(cal) == {"beacons": 2, "points": 3}
    cal.data = {"points": [MINE]}
    assert wc._auto_points(cal) == {"beacons": 0, "points": 0}
