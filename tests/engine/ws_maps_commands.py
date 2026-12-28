# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The house and the helpers of the ported legacy cases of the commands of the floor plans (ws_maps.py in the engine
package). This module holds no test.

A legacy case gave a stand-in for Home Assistant a maps store, often a stand-in with a dict of maps, and a model store
built by hand, called the websocket handler with a connection, and read the stores. A ported case makes an engine on
its own database in `tmp_path` with each store that the engine's start makes (ws_fabric_commands.py), puts the
legacy case's maps into the real maps store with `put_map`, puts the legacy case's placements into the real model
store with `place`, runs the command through `commands.run`, and reads the same stores.
"""
from __future__ import annotations

import copy
from typing import Any

from padspan_engine.context import Engine

from tests.engine.ws_fabric_commands import (P, calibration, call, counting, fabric, house, make_house, maps,  # noqa: F401
                                             model, opened, saves, tier)

UPLOAD = P + "maps_upload"
SCALE_MEASURE = P + "maps_scale_measure"
BLANK_CREATE = P + "maps_blank_create"
STARTER_HOUSE = P + "maps_starter_house"
NUDGE_END = P + "maps_scale_nudge_end"
UPDATE = P + "maps_update"
REPLACE = P + "maps_replace_image"
DELETE = P + "maps_delete"
MIGRATE = P + "maps_delete_migrate"
REVERT = P + "maps_revert_extend"
FIT = P + "maps_fit_suggest"
SCAN_CREATE = P + "maps_scan_create"
# The commands that the engine serves, in the legacy file's order.
SERVED = (UPLOAD, SCALE_MEASURE, BLANK_CREATE, STARTER_HOUSE, NUDGE_END, UPDATE, REPLACE, DELETE, MIGRATE, REVERT, FIT,
          SCAN_CREATE)
IMAGE_URLS = P + "maps_image_urls"
# The read that the topic `maps` replaces. Its legacy handler keeps its own body, and the engine serves no such command.
STAYING = (P + "maps_list",)
# The command that the engine serves with its own part: the legacy handler keeps its body, which signs the links.
IN_PART = (IMAGE_URLS,)

# A PNG of one pixel, as base64: the legacy cases' picture of an upload.
PNG_1PX = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="


def put_map(engine: Engine, record: dict[str, Any]) -> dict[str, Any]:
    """Puts a copy of a legacy case's map into the engine's maps store, with the fields that the store's load adds
    to each map, and gives the stored record."""
    m = copy.deepcopy(record)
    for key, value in (("receivers", []), ("beacons", []), ("room_bounds", {}), ("notes", ""),
                       ("calibration", {"mode": "none"}), ("floor_id", "main"),
                       ("stack", {"z_level": 0, "ceiling_height_m": 2.4})):
        m.setdefault(key, copy.deepcopy(value))
    maps(engine).data.setdefault("maps", []).append(m)
    return m


def place(engine: Engine, map_id: str, transform: dict[str, Any]) -> None:
    """A legacy case's placement of a map, in the engine's model store."""
    model(engine).data.setdefault("map_transforms", {})[map_id] = copy.deepcopy(transform)


def map_ids(engine: Engine) -> list[str]:
    return [m["id"] for m in maps(engine).data.get("maps", [])]
