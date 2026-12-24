# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Websocket handlers for RSSI vector capture sessions.

Split out of websocket.py; registration stays there.

The engine's file of the same name (engine/padspan_engine/ws_capture.py) holds the body of each command of the
engine's side. Each handler here keeps its schema and its access rule, and forwards the command to the engine. The two
reads that the topic `capture` replaces, and the actions, stay here.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant
from .const import DOMAIN
from .engine.padspan_engine.ws_capture import CaptureError, _capture_store, async_start_capture
from .engine_forward import forward
from .ws_common import _get_settings


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/capture_start",
        vol.Optional("minutes", default=5): vol.All(vol.Coerce(int), vol.Range(min=1, max=60)),
        vol.Optional("label", default=""): str,
        vol.Optional("keys", default=[]): list,
        vol.Optional("ground_truth", default=""): str,
        vol.Optional("include_calibration", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_capture_start(hass: HomeAssistant, connection, msg) -> None:
    """Open a recording session against the live coordinator state."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/capture_stop"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_capture_stop(hass: HomeAssistant, connection, msg) -> None:
    """Close the running session.  Idle is an answer, not an error."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/capture_status"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_capture_status(hass: HomeAssistant, connection, msg) -> None:
    """Live session state; polled by the Health tab while recording."""
    cap = _capture_store(hass)
    out = cap.status() if cap else {"recording": False, "session_id": "", "frames": 0,
                                    "objects": 0, "bytes": 0, "sources": 0,
                                    "gt_room": "", "truncated": 0,
                                    "started_ts": 0, "ends_ts": 0}
    out["enabled"] = _get_settings(hass).get("rssi_capture_enabled") is True
    connection.send_result(msg["id"], out)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/capture_mark",
        vol.Required("room"): str,
        vol.Optional("keys", default=[]): list,
        vol.Optional("x_m"): vol.Coerce(float),
        vol.Optional("y_m"): vol.Coerce(float),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_capture_mark(hass: HomeAssistant, connection, msg) -> None:
    """Stamp ground truth: the operator asserting where a device really is.

    x_m/y_m are optional (gap #13, best-in-class roadmap) — a precise
    position alongside the room, so a later replay can score metre error and
    not just room accuracy.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/capture_list"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_capture_list(hass: HomeAssistant, connection, msg) -> None:
    """Recorded sessions, newest first.  Prunes first, so a disabled install
    still honours retention the next time anyone opens the tab."""
    cap = _capture_store(hass)
    connection.send_result(msg["id"], {"sessions": cap.list_sessions() if cap else []})


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/capture_get",
        vol.Required("session_id"): str,
        # A line of a session file: never past its size cap (25 MB), and a
        # number past 64 bits could not be sent back in the answer.
        vol.Optional("offset", default=0): vol.All(vol.Coerce(int), vol.Range(min=0, max=25 * 1024 * 1024)),
        vol.Optional("limit", default=2000): vol.All(vol.Coerce(int), vol.Range(min=1, max=5000)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_capture_get(hass: HomeAssistant, connection, msg) -> None:
    """One page of a session file — the export transport.

    Byte-capped as well as line-capped, so one response stays ~1.5 MB whatever
    `limit` asks for.  The 19.5 MB live_snapshot that took a browser down is
    why every bulk read in this file carries a hard response cap.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/capture_delete",
        vol.Required("session_id"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_capture_delete(hass: HomeAssistant, connection, msg) -> None:
    """Remove one recorded session file by id. Silently reports removed=False
    for an unknown id rather than erroring — the UI list can go stale by one
    entry (another tab deleted it first) without that being a real failure."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/capture_replay",
        vol.Required("session_id"): str,
        vol.Optional("settings"): dict,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_capture_replay(hass: HomeAssistant, connection, msg) -> None:
    """Replay a finished capture through the room-smoothing pipeline and
    score it (gap #13, best-in-class roadmap: "ground-truth capture walks
    with accuracy scoring and settings A/B replay").

    Runs against an ISOLATED PresenceCoordinator built fresh from the
    capture's own recorded header (capture_replay.build_coordinator) —
    never the live coordinator — so triggering this from the UI can never
    disturb a running install's own filter/vote state.

    An optional `settings` dict overlays the recorded header's own settings
    for a SECOND replay pass ("variant"), returned alongside the untouched
    "baseline" — the A/B. Only settings _smooth_room itself reads (kalman_q/
    r, room_change_delay_s, ...) move the variant's room accuracy; metre
    accuracy is unaffected by either pass — see capture_replay's module
    docstring for why position is not re-solved here.
    """
    await forward(hass, connection, msg)


# ── Actions ──────────────────────────────────────────────────────────────────
# padspan_ha.capture_start, capture_stop and capture_mark (T0389): what the panel's Record, Stop and Mark do, for an
# automation, a script or another tool. An admin user, or Home Assistant itself (an automation's call has no user),
# may call them, as only an admin may use the websocket commands.

CAPTURE_START_FIELDS = {
    vol.Optional("minutes", default=60): vol.All(vol.Coerce(int), vol.Range(min=1, max=60)),
    vol.Optional("label", default=""): vol.Coerce(str),
    vol.Optional("include_calibration", default=False): bool,
}
CAPTURE_MARK_FIELDS = {
    vol.Required("room"): vol.All(vol.Coerce(str), vol.Length(min=1)),
    vol.Optional("x_m"): vol.Coerce(float),
    vol.Optional("y_m"): vol.Coerce(float),
    vol.Optional("keys", default=[]): vol.All(lambda v: v if isinstance(v, list) else [v], [vol.Coerce(str)]),
}


async def _require_admin(hass: HomeAssistant, call) -> None:
    from homeassistant.exceptions import Unauthorized  # noqa: PLC0415
    user_id = getattr(getattr(call, "context", None), "user_id", None)
    if not user_id:
        return
    user = await hass.auth.async_get_user(user_id)
    if user is None or not user.is_admin:
        raise Unauthorized()


def register_services(hass: HomeAssistant) -> None:
    """padspan_ha.capture_start, capture_stop and capture_mark, each with a response."""
    from homeassistant.exceptions import HomeAssistantError  # noqa: PLC0415

    async def _start(call) -> dict[str, Any]:
        await _require_admin(hass, call)
        try:
            return await async_start_capture(
                hass, minutes=call.data.get("minutes", 60), label=call.data.get("label", ""),
                include_calibration=bool(call.data.get("include_calibration")))
        except CaptureError as err:
            raise HomeAssistantError(str(err)) from err

    async def _stop(call) -> dict[str, Any]:
        await _require_admin(hass, call)
        cap = _capture_store(hass)
        if not cap or not cap.recording:
            return {"ok": False, "error": "Not recording"}
        sess = await cap.async_stop("manual")
        return {"ok": True, "session_id": sess.get("id"), "frames": sess.get("frames"),
                "bytes": sess.get("bytes"), "stop_reason": sess.get("stop_reason")}

    async def _mark(call) -> dict[str, Any]:
        await _require_admin(hass, call)
        cap = _capture_store(hass)
        if not cap or not cap.recording:
            raise HomeAssistantError("No capture session is recording")
        cap.mark_ground_truth(str(call.data["room"]), list(call.data.get("keys") or []),
                              x_m=call.data.get("x_m"), y_m=call.data.get("y_m"))
        return {"ok": True, "room": str(call.data["room"])}

    try:
        from homeassistant.core import SupportsResponse  # noqa: PLC0415
        kw: dict[str, Any] = {"supports_response": SupportsResponse.OPTIONAL}
    except ImportError:
        kw = {}
    hass.services.async_register(DOMAIN, "capture_start", _start, schema=vol.Schema(CAPTURE_START_FIELDS), **kw)
    hass.services.async_register(DOMAIN, "capture_stop", _stop, schema=vol.Schema({}), **kw)
    hass.services.async_register(DOMAIN, "capture_mark", _mark, schema=vol.Schema(CAPTURE_MARK_FIELDS), **kw)
