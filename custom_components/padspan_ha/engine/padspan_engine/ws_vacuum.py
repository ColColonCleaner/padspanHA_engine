# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The rule of an empty floor: the engine's part of the legacy module `ws_vacuum.py`.

The legacy module holds the commands of the robot vacuum, and they stay in the integration's file until their phase.
The starter house (starter_house.py) reads one rule of it: a floor with no plan and no room. This file holds no
command. The legacy file imports the name from here, so both sides read one definition.
"""
from __future__ import annotations

from .const import DEFAULT_FLOOR_ID


def _floor_is_empty(ms, fab, floor_id: str) -> bool:
    """No map and no room on this floor yet. The import places the robot's
    map at the world origin, unrotated, in the robot's own frame: on an empty
    floor that frame IS the floor's, on one that already has plans the rooms
    and the robot's spots would land metres from where they are."""
    for m in (ms.data.get("maps") or []):
        if isinstance(m, dict) and (m.get("floor_id") or DEFAULT_FLOOR_ID) == floor_id:
            return False
    floor = ((getattr(fab, "data", None) or {}).get("floors") or {}).get(floor_id) or {}
    return not (floor.get("rooms") or {})
