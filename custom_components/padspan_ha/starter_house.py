# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Start with a rough house from your Home Assistant rooms (the owner's gap pick 1, 2026-11-23).

With no drawing at all: one box room per Home Assistant area, laid out on its floor, so a new house has every room on
the map in under a minute. Asked for with a button only (padspan_ha/maps_starter_house, ws_maps.py); nothing here runs
by itself, and it is free.

What one press makes, for each indoor floor that has no plan and no rooms yet:
  * a blank floor (the "Start from a blank floor" plan, views/rough_plan.js, ws_maps.async_add_blank_floor), sized to
    hold its boxes, to scale by construction, marked as a rough start: `starter` on the plan's record, with the boxes as
    they were made ({room: corners in metres}), which is how the panel tells a box from a room someone has drawn;
  * one square box per area on that floor, on the map of the house (the fabric), through the one room writer as the
    other imports write theirs (FabricStore.async_correct_room, committed_by="external_import": it refuses any room
    that is already there, so nothing existing is ever overwritten), named as the area is, which is the link to it.
An area with no floor in Home Assistant goes on the floor the person picks (by default the first floor being made) and
is said so. Areas that already have an outline (on the house or traced on a plan), areas of the outdoors, and the areas
of a floor that already has a plan or rooms are left out and listed with why. A second press finds every floor taken
and makes nothing.

The boxes are a guess: 3.5 m square, a quarter metre wider for each device past four in the area, at most 6 m; packed in
rows, the biggest first, half a metre apart, a metre in from the floor's edge. Never calibration, never a receiver, a
wall or a light: only the plan and the boxes.

A box is a placeholder. Reshaped in Mapping → Layout, it is the person's room from then on. Traced on any plan (the
rough one, or a real plan uploaded for that floor later) and put on the map with "Put it on the map"
(views/wizard_build.js), the traced outline replaces the box under the same name, so the room keeps its area.
"""
from __future__ import annotations

import logging
import math
import time
from typing import Any

from homeassistant.core import HomeAssistant

from .const import DATA_FABRIC, DATA_MAPS, DATA_MODEL, DEFAULT_FLOOR_ID, DOMAIN
# The engine's part of this module (the engine package's starter_house.py): the floors of the house, which the house
# model's topic reads too. The name stays importable from here.
from .engine.padspan_engine.starter_house import house_floors  # noqa: F401
from .presence_rules import is_outdoor_floor
from .quiet_errors import note as _quiet_error
# The engine's part of this module (the engine package's starter_house.py). Each name stays importable from here,
# for this file's own code and for the bridge's other files.
from .engine.padspan_engine.starter_house import (  # noqa: F401
    BOX_FREE_DEVICES,
    BOX_M,
    BOX_MAX_M,
    BOX_STEP_M,
    EDGE_M,
    GAP_M,
    ROW_SHAPE,
    SKIPPED,
    _devices_per_area,
    async_make,
    box_side_m,
    facts,
    floor_taken,
    pack,
    plan,
)

_LOGGER = logging.getLogger(__name__)
