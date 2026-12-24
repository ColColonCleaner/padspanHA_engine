# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Live Aboard's import (P7): a Sweet Home 3D file's doors, windows and
furniture, as candidates to preview.

Plan: docs/IDEA_ATLAS_3D_HOUSE.md ("P7 Import"). house3d_import_preview takes
an uploaded .sh3d the way the room import takes one (ws_floorplan_import.py:
the same base64 field and 10 MB limit, then sh3d_import.py's caps and
refusals) and answers candidates. It WRITES NOTHING and reads nothing but the
upload: the person picks what comes in (views/live_aboard_import.js), the
Furnish tab drops it into its draft, and only Save (house3d_edit) writes the
3D file.

- Furniture comes in as kind and size only: the words of its name (then of
  its catalogue id) mapped onto PadSpan's own builders (kind_of), anything
  unmatched a box of its size. Nothing is refused. Never a model, a texture,
  an icon or any other file from the .sh3d.
- Doors and windows come in as Live Aboard's own added openings ("door_" /
  "win_" + 8 hex digits, a stretch of wall in fabric metres, sill and head),
  here the stretch the file draws; the preview puts each on the nearest wall
  of the floor it goes to, by the 3D editor's own rules. A RoomPlan scan's
  doors, windows and plain openings come in the same way (preview_roomplan:
  an opening on the floor a doorway, "doorway_"), their sill and head
  measured from the scan's floor.
- Which floor each level of the file goes to is the person's choice in the
  preview, so every candidate's floor_id is None here.

The gate is house3d_edit's: refused while Live Aboard is off, and below Pro
(as if off); inside it, the light-placement gate (any user, no admin), as the
plan has it for making furniture. The room import keeps its own admin gate.

The engine's file of the same name (engine/padspan_engine/ws_house3d_import.py) holds each rule of the preview and the
body of the command. The handler here keeps its schema and its access rule, and forwards the command to the engine.
"""

from __future__ import annotations

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant

from .engine_forward import forward
# The engine's part of this module (the engine package's ws_house3d_import.py). Each name stays importable from here,
# for the bridge's other files.
from .engine.padspan_engine.ws_house3d_import import (  # noqa: F401
    BOX,
    DOOR_TALL_M,
    DOOR_WORDS,
    KIND_PHRASES,
    KIND_WORDS,
    ON_FLOOR_M,
    ROOMPLAN_KINDS,
    SCAN_CELLS_MAX,
    SCAN_CELL_M,
    SCAN_FURNITURE_MAX,
    SCAN_GUESS_HEIGHTS,
    SCAN_GUESS_MAX,
    SCAN_GUESS_WORDS,
    SCAN_NAMES,
    SCAN_NIGHTSTAND,
    SCAN_ON_FLOOR_M,
    STAIR_FLOAT,
    STAIR_L,
    STAIR_OPEN,
    STAIR_ROUND,
    STAIR_U,
    STAIR_WALL,
    WINDOW_WORDS,
    Z_MAX_M,
    _Near,
    _WORD_KIND,
    _corners,
    _gap,
    _in_box,
    _mm,
    _new_id,
    _word_kind,
    guess_scan_furniture,
    kind_of,
    opening_kind,
    preview,
    preview_roomplan,
    roomplan_opening,
    roomplan_piece,
    scan_furniture,
    scan_guess_counts,
    scan_pieces,
    stair_params,
    words_of,
)




















































@websocket_api.websocket_command({
    "type": "padspan_ha/house3d_import_preview",
    "sh3d_base64": str,
    # roomplan: a RoomPlan scan (JSON or USDZ) instead (needs RoomPlan import on).
    vol.Optional("format", default="sh3d"): vol.In(["sh3d", "roomplan"]),
})
@websocket_api.async_response
async def ws_house3d_import_preview(hass: HomeAssistant, connection, msg) -> None:
    """A .sh3d's doors, windows and furniture (or a RoomPlan scan's
    doors, windows, openings, furniture and stairs) as candidates. Writes
    nothing. A .sh3d is the 3D house's own (PadSpan Pro); a RoomPlan scan is
    Advanced map creation's (PadSpan Pro or the maps add-on)."""
    await forward(hass, connection, msg)


WS_COMMANDS = (ws_house3d_import_preview,)
