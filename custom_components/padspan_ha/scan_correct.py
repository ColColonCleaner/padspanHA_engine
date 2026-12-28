# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""A room scan corrects its room and its floor plan's scale (owner, 2026-12-18: "That is the purpose of the lidar";
"Get the lidar data and correct the room").

A room scan (ws_maps.ws_maps_scan_create: a RoomPlan JSON or USDZ, or a DXF; saved as a plan of kind "scan") is in
true metres. A room traced on a floor plan is only as true as the plan's scale, and a plan's scale is often a guess
(the owner's upper floor was given the main floor's size and came out about a third too big). So the scan is matched
to a room traced on a plan of its floor, laid over it, and says how far off the plan is; and, when the owner presses
"Correct the plan from this scan", the plan takes the scale the room says.

What is stored where, and what a correction changes:
  the plan's placement   model store map_transforms[id] (origin, the two scales, turn, lean): the one link between
                         the picture's fractions and the house's metres. Its two scales change, and its origin so the
                         room stays where it is in the house; its turn and lean stay.
  what is drawn on it    maps store, fractions of the picture: room_bounds (the rooms traced on it) never change,
                         but for the one room whose outline the owner takes from the scan.
  what stands on it      metres, the truth every view reads: the rooms' shapes, receivers, lights and sensors, fixed
                         beacons and signal walls (fabric store); calibration points' places (calibration store, their
                         readings never touched); sub-zones; Live Aboard's furniture and drawn doors and windows. Each
                         is moved to where its spot on the picture now is (plan_carry.moves_between: carry-along's
                         own arithmetic and its own writers).
  the scan's own plan    placed on the room (its placement's origin and turn).
What stays: the calibration points the robovac recorded (a run's or a clean's stops, the walker's accepted points). Their
places never came from a click on this picture: each is where the robovac's own map, in its lidar's true metres, said it
stood, carried into the house by its link (vacuum_import: a turn and a shift, no scale; vacuum_use.stop_point stores
them with no plan of their own, map_id ""). Moved with the picture they would shrink with it, no longer agree with the
robovac's map or with every later stop it records through the same link, and no line-up could put that right. Left
where they are, they sit off the corrected rooms by as much as the plan moved under them: little near the scanned room,
which stays where it is, more the further from it. Lining the robovac's map up again (robot_lineup.py) puts the stops it
records from then on on the corrected rooms; it never moves a point already recorded (calibration is never touched
there). The preview counts them (kept.robovac_points) so the card can say so.
Nothing changes until the owner presses. A backup is taken first, and a ledger (model store "scan_corrections", the
last correction of each plan) holds a copy of every record as it was, so one Undo puts each back exactly, unless it has
been changed since; the plan moved or measured again since stops the Undo whole.

The fit, pure (fit_plan): both outlines are read as rectangles from their walls (rect_of: on each side the line the
most wall runs along), so a short stretch of wall the scanner put too far out, or a notch traced on the plan, does not
move a side. The drawn room's rectangle at the plan's present scale against the scan's gives the plan's two new scales:
each direction its own where the room's walls run along the picture's edges (within AXIS_DEG), one for both otherwise
(the room cannot tell the two apart: a second room could). A picture within SQUARE of square pixels, or of the plan's
own proportions, is taken as such: a traced outline is not more exact than that. The scan lies on the drawn room the way
round that leaves a metre closest to the same share of the picture both ways (both_ways where the other is possible
too, and the owner may turn it). A room that is not a rectangle (an L) takes one scale from the two areas. A scan that,
fitted, shares less than MATCH of its area with the traced room, or would bend the plan beyond STRETCH, is refused: it
can't say this room's size (another room, or a rough tracing).

By hand (the section of that name below): where the fit has a question, or the owner doubts it, he lines the scan up
himself, laid over the plan or by tie points, and his line-up goes through the same preview, backup, carry-along and Undo.

Several rooms (the section of that name): one rectangle can't check its own stretch, so where other scanned rooms bear on
the plan (other scans matched to other rooms traced on it, or the other rooms of a scan of several), the plan's two
scales come from all of them together, each room's way round settled by the others where they can, each room's own say
shown beside the rooms' together, one that disagrees named (left out only by the owner's tick). A scan of a room the plan
was not corrected from checks the correction already made (`check`). One correction, one ledger, one Undo.

The opt-in usage report counts each correction by how it was made and how far off the plan was, and each Undo, in words
and bands only (report_words; telemetry.SCAN_CORRECT_EVENTS): never a room, a plan, a size or an id.

Each rule above is in the engine package's scan_correct.py, with the body of each of the four commands. This file keeps
what the bridge needs: each command's schema and its access rule. Each handler forwards its command to the engine.
"""
from __future__ import annotations

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant

from .engine_forward import forward
# The names that the schemas below read, from the engine's part of this module.
from .engine.padspan_engine.scan_correct import OUTLINES, ROOMS_MAX


_LEAVE_OUT = vol.All([vol.All(str, vol.Length(max=200))], vol.Length(max=ROOMS_MAX))


@websocket_api.websocket_command({"type": "padspan_ha/scan_correct_preview", vol.Required("scan_id"): str, vol.Optional("map_id"): str,
                                  vol.Optional("room"): str, vol.Optional("outline"): vol.In(OUTLINES),
                                  vol.Optional("across"): vol.All(str, vol.Length(max=40)), vol.Optional("down"): vol.All(str, vol.Length(max=40)),
                                  vol.Optional("turn"): bool, vol.Optional("hand"): dict, vol.Optional("leave_out"): _LEAVE_OUT})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_scan_correct_preview(hass: HomeAssistant, connection, msg) -> None:
    """What correcting a plan from this room scan would do: the room it is of, how far off the plan is, what moves.
    `hand`: as the owner lines it up ({with, pairs | overlay}, read by _hand_in); `leave_out`: the rooms he unticked,
    where several rooms say the plan's size."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/scan_correct_apply", vol.Required("scan_id"): str, vol.Required("map_id"): str,
                                  vol.Optional("room"): str, vol.Optional("outline"): vol.In(OUTLINES),
                                  vol.Optional("across"): vol.All(str, vol.Length(max=40)), vol.Optional("down"): vol.All(str, vol.Length(max=40)),
                                  vol.Optional("turn"): bool, vol.Optional("hand"): dict, vol.Optional("accept_warning"): bool,
                                  vol.Optional("leave_out"): _LEAVE_OUT})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_scan_correct_apply(hass: HomeAssistant, connection, msg) -> None:
    """Correct the plan from the room scan, after a backup; everything on it stays on its spot of the picture. `turn`:
    which way round, said (needed where the room could lie either way); `accept_warning`: corrected despite a warning;
    `hand`: as the owner lined it up; the room is then the one traced on that plan, if any."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/scan_correct_undo", vol.Required("map_id"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_scan_correct_undo(hass: HomeAssistant, connection, msg) -> None:
    """Put back everything the plan's last correction from a room scan changed."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/scan_correct_hide_note", vol.Required("map_id"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_scan_correct_hide_note(hass: HomeAssistant, connection, msg) -> None:
    """Hide a plan's "This plan's size looks wrong" note for good (on the plan's own record, as Later ends its scale nudge)."""
    await forward(hass, connection, msg)


WS_COMMANDS = (ws_scan_correct_preview, ws_scan_correct_apply, ws_scan_correct_undo, ws_scan_correct_hide_note)
