# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How a device's spot was found, said honestly (views/placed.js, presence_coordinator._placed).

Until 2026-12-14 every screen said "Calibrated 94%" whatever had placed the device: mostly the receivers' own solve's
confidence, which read 94 to 100 % for a parked car drawn on the wrong floor. A percentage now shows only for a match with
the owner's calibration points, and a disagreement about the floor is said first.
"""

from __future__ import annotations


def test_the_floors_with_points_follow_the_points():
    from padspan_engine.calibration_store import CalibrationStore
    c = object.__new__(CalibrationStore)
    c.data = {"points": [{"floor_id": "main"}, {"floor_id": "main"}, {"floor_id": ""}]}
    assert c.point_floors() == {"main"}
    c.data["points"].append({"floor_id": "upper"})
    assert c.point_floors() == {"main", "upper"}
