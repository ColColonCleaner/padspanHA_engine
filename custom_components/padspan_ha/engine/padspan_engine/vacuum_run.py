# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The robot's calibration run: the engine's part of the legacy module `vacuum_run.py`.

The legacy file plans a run of the robot vacuum over the rooms, drives the
robot through Home Assistant and its vendor's addresses, and writes the
calibration points of each stop. It splits later. Until then this file holds
what an engine module reads of it, each value as the legacy file had it, and
the legacy file takes the value from here.

    WALL_CLEAR_M    robot_beacon_plan.py plans a stand with the same distance from a wall as a run's spot has
    HELD_DAYS       location_truth_store.py scores again each day in which a held stop can still count
"""
from __future__ import annotations

WALL_CLEAR_M = 0.4           # a spot this far from any wall, on floor the robot mapped
HELD_DAYS = 7                # held stops of a run from before 2026-12-16, not added this long, are left out
