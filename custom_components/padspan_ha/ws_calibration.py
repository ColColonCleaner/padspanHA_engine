# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Websocket handlers for calibration points and the models trained on them.

Split out of websocket.py; registration stays there.

The engine's file of the same name (engine/padspan_engine/ws_calibration.py) holds the body of each command of this
file but `calibration_get`. Each of their handlers here keeps its schema and its access rule, and forwards the command
to the engine. The read `calibration_get`, which a topic replaces, stays here.
"""

from __future__ import annotations

import voluptuous as vol
from typing import Any
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant
from .ws_common import admin_if_enhanced_security
from .const import DOMAIN
from . import fabric_refresh
from .engine.padspan_engine.ws_calibration import (  # noqa: F401  (_note_points_seen: ws_maps.py imports it from here)
    _get_cal_store,
    _note_points_seen,
    _unpinned,
)
from .engine_forward import forward
from .quiet_errors import note as _quiet_error
from .shared_beacons import async_shared_beacons


@websocket_api.websocket_command({"type": "padspan_ha/calibration_health_check"})
@websocket_api.async_response
async def ws_calibration_health_check(hass: HomeAssistant, connection, msg) -> None:
    """Analyse calibration data quality for the Health Reminder notification.

    Checks:
      - Staleness: how many days since the last calibration capture
      - Scanner anomalies: scanners whose mean RSSI deviates >12 dBm from fleet avg
      - Sparse coverage: grid cells below 0.8 coverage score per map (top 3 worst)

    Returns has_issues=True if any check fails, enabling the UI health badge.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/calibration_get"})
@websocket_api.async_response
async def ws_calibration_get(hass: HomeAssistant, connection, msg) -> None:
    """Return all calibration points and the cached model stats."""
    cal = await _get_cal_store(hass)
    await async_shared_beacons(hass)       # whose points are whose: unpinned_auto reads it
    connection.send_result(msg["id"], {
        "points": cal.list_points(),
        "model": cal.data.get("model") or {},
        # Beside the score above, never instead of it: the same estimators
        # tested on spots they have not seen (heldout.py). Read-only.
        "heldout": _heldout(hass),
        # The radio model positions use, and what the house's own test said (fabric_refresh.py).
        "radio": fabric_refresh.summary(hass),
        # Automatic points of beacons that are no longer pinned (CalibrationStore.unpinned_auto): the Model tab offers
        # to remove them.
        "unpinned_auto": _unpinned(cal, hass),
        # Every point PadSpan took by itself from a pinned beacon: Calibration tells their owner once what they are.
        "auto_points": _auto_points(cal),
    })


def _auto_points(cal) -> dict[str, int]:
    got = cal.unpinned_auto(None)          # no pins named: every beacon's
    return {"beacons": len(got), "points": sum(got.values())}


@websocket_api.websocket_command({"type": "padspan_ha/calibration_unpinned_auto_remove"})
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_calibration_unpinned_auto_remove(hass: HomeAssistant, connection, msg) -> None:
    """Remove the automatic points of every beacon that is no longer pinned, after a calibration backup (none: nothing
    is removed). Never a point collected by hand, never the robot's, never a pinned beacon's."""
    await forward(hass, connection, msg)


def _heldout(hass: HomeAssistant) -> dict[str, Any] | None:
    """The cached result; a stale one is recomputed in the background, so
    opening the tab never waits on the held-out run."""
    coord = hass.data.get(DOMAIN, {}).get("presence_coordinator")
    if coord is None or not hasattr(coord, "heldout_cached"):
        return None
    try:
        return coord.heldout_cached()
    except Exception:
        _quiet_error("ws_calibration:heldout")
        return None


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/calibration_save_point",
        vol.Required("point"): dict,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_calibration_save_point(hass: HomeAssistant, connection, msg) -> None:
    """Save one calibration point (position + per-scanner RSSI readings)."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/calibration_room_walk_preview",
        vol.Required("room"): str,
        vol.Required("polls"): list,
    }
)
@websocket_api.async_response
async def ws_calibration_room_walk_preview(hass: HomeAssistant, connection, msg) -> None:
    """Walk a room: the summary shown before Save (room_walk.py). Read-only."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/calibration_room_walk_save",
        vol.Required("room"): str,
        vol.Optional("map_id", default=""): str,
        vol.Optional("device_id", default=""): str,
        vol.Optional("duration_s", default=90): vol.Coerce(int),
        vol.Required("polls"): list,
        vol.Optional("replace", default=False): bool,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_calibration_room_walk_save(hass: HomeAssistant, connection, msg) -> None:
    """Save a walk the user confirmed, as room_walk points at the room's
    centre. replace=True swaps out only this room's earlier walk."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/calibration_room_walk_remove",
        vol.Required("room"): str,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_calibration_room_walk_remove(hass: HomeAssistant, connection, msg) -> None:
    """Remove one room's walk (its room_walk points only)."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/calibration_delete_point",
        "point_id": str,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_calibration_delete_point(hass: HomeAssistant, connection, msg) -> None:
    """Delete a single calibration point by ID."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/calibration_clear"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_calibration_clear(hass: HomeAssistant, connection, msg) -> None:
    """Delete all calibration points and reset the model.

    The automatic safety backup is taken first; if it can't be made, nothing
    is removed. Nothing to clear: no backup (an empty one would only take a
    place among the automatic backups).
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/calibration_clear_map",
        "map_id": str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_calibration_clear_map(hass: HomeAssistant, connection, msg) -> None:
    """Delete all calibration points collected on a specific map."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/object_evict",
        "key": str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_object_evict(hass: HomeAssistant, connection, msg) -> None:
    """Evict a single object from the coordinator's smoothed state cache.

    WHY: After physically moving a beacon, the Kalman filter / EMA smoother
    still remembers the old position.  Evicting forces immediate k-NN
    recalculation on the next poll instead of slowly drifting to the new spot.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/calibration_compute_model"})
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_calibration_compute_model(hass: HomeAssistant, connection, msg) -> None:
    """Trigger full calibration model recomputation.

    Computes: coverage grids (heatmaps), per-scanner path-loss regression
    fits (if scanner positions are placed on maps), and Leave-One-Out (LOO)
    cross-validation accuracy.  Results are persisted and returned to the UI.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/calibration_retrain_rf"})
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_calibration_retrain_rf(hass: HomeAssistant, connection, msg) -> None:
    """Force retrain the Random Forest model (picks up metre-space data)."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/calibration_swap_radio",
        vol.Required("old_source"): str,
        vol.Required("new_source"): str,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_calibration_swap_radio(hass: HomeAssistant, connection, msg) -> None:
    """Replace every occurrence of old_source with new_source in calibration data.

    Useful when a physical scanner is replaced — all fingerprint readings recorded
    under the old source ID are re-attributed to the new source ID.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/calibration_relearn_radio",
        vol.Required("source"): str,
        vol.Required("gain_db"): vol.Coerce(float),
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_calibration_relearn_radio(hass: HomeAssistant, connection, msg) -> None:
    """Shift stored RSSI readings for a scanner after an antenna upgrade/downgrade.

    When hardware changes (e.g. new antenna), the RSSI values in calibration
    data become invalid.  Instead of recollecting every point, the user provides
    the dB gain difference and we adjust all stored samples:
      new_rssi = old_rssi + gain_db   (positive = upgrade, negative = downgrade)
    Then recompute mean/std per reading and rebuild the model.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/calibration_beacon_profiles"})
@websocket_api.async_response
async def ws_calibration_beacon_profiles(hass: HomeAssistant, connection, msg) -> None:
    """Compute per-beacon signal profiles grouped by model.

    Cross-references calibration points with the live snapshot to derive model
    keys (iBeacon UUID prefix, company+device_type, BLE name prefix, etc.).
    Returns per-beacon stats and model-level defaults.
    """
    await forward(hass, connection, msg)
