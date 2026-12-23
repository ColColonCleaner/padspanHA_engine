# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How a device's spot was found, said honestly (views/placed.js, presence_coordinator._placed).

Until 2026-12-14 every screen said "Calibrated 94%" whatever had placed the device: mostly the receivers' own solve's
confidence, which read 94 to 100 % for a parked car drawn on the wrong floor. A percentage now shows only for a match with
the owner's calibration points, and a disagreement about the floor is said first.
"""

from __future__ import annotations
from types import SimpleNamespace

from padspan_engine.const import DATA_CALIBRATION, DOMAIN
from padspan_engine.presence_coordinator import PresenceCoordinator as Coordinator


def _placed(knn, spatial, used, floors=("main", "upper"), lead=None):
    c = object.__new__(Coordinator)
    c._floor_house, c._floor_lead = (None, {}) if lead is None else (object(), {"k": lead})
    c.engine = SimpleNamespace(data={DOMAIN: {DATA_CALIBRATION: SimpleNamespace(point_floors=lambda: frozenset(floors))}})
    c._knn_position, c._spatial_position = ({"k": knn} if knn else {}), ({"k": spatial} if spatial else {})
    return c._placed("k", knn if used == "knn" else spatial)


def test_the_server_says_what_placed_it_and_when_the_two_disagree_on_the_floor():
    knn, up, down = {"floor_id": "main", "confidence": 0.5}, {"floor_id": "upper"}, {"floor_id": "main"}
    assert _placed(knn, None, "knn") == {"placed_by": "points"}
    assert _placed(None, up, "spatial") == {"placed_by": "receivers"}
    assert _placed(knn, down, "spatial") == {"placed_by": "receivers"}
    assert _placed(knn, up, "spatial") == {"placed_by": "receivers", "floor_split": True}
    assert _placed(knn, up, "knn") == {"placed_by": "points", "floor_split": True}
    # A match worth little says nothing about the floor, and neither does one where the solve's floor has no points:
    # every match is then on another floor.
    assert "floor_split" not in _placed({"floor_id": "main", "confidence": 0.2}, up, "spatial")
    assert "floor_split" not in _placed(knn, up, "spatial", floors=("main",))


def test_where_the_points_have_had_their_say_in_the_floor_only_a_close_call_is_unsure():
    """positioning_floor_choice in use (floor_choice.py): 6 dB is the lead a floor change needs, odds of three to one."""
    knn, up = {"floor_id": "main", "confidence": 0.5}, {"floor_id": "upper"}
    assert "floor_split" not in _placed(knn, up, "spatial", lead=9.0)
    assert _placed(knn, up, "spatial", lead=2.0)["floor_split"] is True
    assert _placed(knn, up, "spatial", lead=-1.0)["floor_split"] is True         # held on the floor it was on
    assert "floor_split" not in _placed({"floor_id": "upper", "confidence": 0.5}, up, "spatial", lead=2.0)
