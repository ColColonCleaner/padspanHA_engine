# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Websocket handlers for diagnostics: system critics, location health, propagation health, positioning diagnostics,
HA entity audit.

Split out of websocket.py; registration stays there.

The engine's file of the same name (engine/padspan_engine/ws_diagnostics.py) holds the body of each command of the
engine's side. Each handler here keeps its schema and its access rule, and forwards the command to the engine. The
audit of Home Assistant's entities (`ha_entities_audit`) is a command of the bridge's side, and it stays here whole.
"""

from __future__ import annotations

import voluptuous as vol
from typing import Any
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry, entity_registry
from homeassistant.util import dt as dt_util
from .const import DOMAIN
from .engine_forward import forward
from .quiet_errors import note as _quiet_error


@websocket_api.websocket_command({"type": "padspan_ha/auto_diagnostics"})
@websocket_api.async_response
async def ws_auto_diagnostics(hass: HomeAssistant, connection, msg) -> None:
    """Run quick health checks and return pass/fail with recommendations.

    Checks: coordinator presence, room_tag_map population, last_error state.
    Used by the Manage → Diagnostics panel to show at-a-glance system health.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/positioning_diag"})
@websocket_api.async_response
async def ws_positioning_diag(hass: HomeAssistant, connection, msg) -> None:
    """Return detailed positioning diagnostics for all labelled devices."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/propagation_health"})
@websocket_api.async_response
async def ws_propagation_health(hass: HomeAssistant, connection, msg) -> None:
    """Compute comprehensive propagation model health analysis.

    Combines data from three sources:
      - Adaptive store: room fingerprint stability, observation counts
      - Calibration store: path-loss fits (R-squared), LOO accuracy
      - Floor pairs: cross-floor RSSI delta (sufficient separation for floor detection)

    Returns an overall letter grade (A-F), per-room status, per-scanner
    path-loss quality, and prioritised recommendations.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/location_health", vol.Optional("history", default=False): bool})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_location_health(hass: HomeAssistant, connection, msg) -> None:
    """How often PadSpan was right this week, by things whose spot is known, and at most one thing to do about it."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/system_critics"})
@websocket_api.async_response
async def ws_system_critics(hass: HomeAssistant, connection, msg) -> None:
    """Phase 4: unified system self-diagnosis.

    Collects diagnostics from every data source and emits a flat list of
    critic messages sorted by severity, plus a room-confusion matrix.

    Each critic is written for the person who owns the house (2026-11-21):
    `title` says what they would notice, `message` why, `action` what to do,
    and `detail` keeps the measurements and the engineer's terms (LOO error,
    RSSI variance, agreement, fabric) for anyone who wants them. `go`, where
    the panel has a screen that fixes it, names that screen: {"to": "measure",
    "map_id"}, {"to": "calibrate", "map_id"?}, {"to": "layout", "floor_id"},
    {"to": "receivers", "source"} or {"to": "adaptive_learning"} (health.js
    opens it). Severity follows the house's stage: what a house still being
    set up simply hasn't done yet (no calibration, a plan just uploaded) is
    its next step, "info", never a critical problem.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/ha_entities_audit"})
@websocket_api.async_response
async def ws_ha_entities_audit(hass: HomeAssistant, connection, msg) -> None:
    """Return every PadSpan entity with live state, health, and automation usage."""
    er = entity_registry.async_get(hass)
    now = dt_util.utcnow()
    entities: list[dict[str, Any]] = []

    # Collect automation/script entity_id references via HA helpers (2023.1+)
    _auto_users: dict[str, list[str]] = {}  # padspan_entity_id → [automation.xxx]
    _script_users: dict[str, list[str]] = {}
    _padspan_eids: list[str] = []
    for entry in er.entities.values():
        if entry.platform == DOMAIN:
            _padspan_eids.append(entry.entity_id)

    try:
        from homeassistant.components.automation import automations_with_entity  # noqa: PLC0415
        for eid in _padspan_eids:
            refs = automations_with_entity(hass, eid)
            if refs:
                _auto_users[eid] = list(refs)
    except Exception:
        _quiet_error("ws_diagnostics:audit_automations")
        pass
    try:
        from homeassistant.components.script import scripts_with_entity  # noqa: PLC0415
        for eid in _padspan_eids:
            refs = scripts_with_entity(hass, eid)
            if refs:
                _script_users[eid] = list(refs)
    except Exception:
        _quiet_error("ws_diagnostics:audit_scripts")
        pass

    # Classify entity type from unique_id suffix. These suffixes are set at
    # entity-creation time, not here — "__tracker" (device_tracker.py),
    # "__area" / "__distance" (sensor.py's per-room area and distance
    # sensors), and "__dist__<scanner>" (sensor.py's per-scanner distance
    # sensors — one per scanner, hence its own embedded scanner id).
    def _etype(uid: str) -> str:
        if "__tracker" in uid:
            return "tracker"
        if "__dist__" in uid:
            return "scanner_distance"
        if "__distance" in uid:
            return "distance"
        if "__area" in uid:
            return "area"
        return "unknown"

    # Suggestions per type for entities with no automation usage
    _suggestions: dict[str, str] = {
        "tracker": "Link to a Person entity (Settings → People) for zone-based presence.",
        "area": "Add a confidence-gated automation — trigger on room change with room_confidence > 0.75.",
        "distance": "Create a proximity trigger — e.g. wake a device when distance < 1.5 m.",
        "scanner_distance": "Build micro-zones — trigger per-scanner when distance < 1.2 m for room-within-room control.",
    }

    for entry in er.entities.values():
        if entry.platform != DOMAIN:
            continue

        eid = entry.entity_id
        uid = entry.unique_id or ""
        etype = _etype(uid)

        # Live state from hass.states
        state_obj: State | None = hass.states.get(eid)
        state_val: str | None = None
        last_changed: str | None = None
        last_updated: str | None = None
        attrs: dict[str, Any] = {}
        if state_obj:
            state_val = state_obj.state
            last_changed = state_obj.last_changed.isoformat() if state_obj.last_changed else None
            last_updated = state_obj.last_updated.isoformat() if state_obj.last_updated else None
            attrs = dict(state_obj.attributes)

        # Health classification
        health = "good"
        health_detail = ""
        if entry.disabled_by is not None:
            health = "disabled"
            health_detail = f"Disabled by {entry.disabled_by}"
        elif state_val == "unavailable":
            health = "unavailable"
            health_detail = "Entity is unavailable — integration may need reload."
        elif state_val == "unknown":
            health = "unknown"
            health_detail = "State is unknown — device may not have reported yet."
        elif state_obj and state_obj.last_changed:
            age_h = (now - state_obj.last_changed).total_seconds() / 3600
            if age_h > 24:
                health = "stale"
                health_detail = f"No state change in {int(age_h)}h — device may be away or out of range."

        # Automation / script usage
        autos = _auto_users.get(eid, [])
        scripts = _script_users.get(eid, [])
        used_count = len(autos) + len(scripts)

        # Suggestion hint (only for unused entities)
        suggestion = ""
        if used_count == 0 and health not in ("disabled",):
            suggestion = _suggestions.get(etype, "")

        # Friendly label: try to extract from device name
        dev_label = ""
        if entry.device_id:
            try:
                dr = device_registry.async_get(hass)
                dev = dr.async_get(entry.device_id)
                if dev and dev.name:
                    dev_label = dev.name
            except Exception:
                _quiet_error("ws_diagnostics:audit_device")
                pass

        entities.append({
            "entity_id": eid,
            "unique_id": uid,
            "type": etype,
            "device_label": dev_label,
            "state": state_val,
            "last_changed": last_changed,
            "last_updated": last_updated,
            "disabled_by": str(entry.disabled_by) if entry.disabled_by else None,
            "health": health,
            "health_detail": health_detail,
            "automations": autos,
            "scripts": scripts,
            "used_count": used_count,
            "suggestion": suggestion,
            "room_confidence": attrs.get("room_confidence"),
            "home": attrs.get("home"),
        })

    # Sort: active first, then by type, then entity_id
    _type_order = {"tracker": 0, "area": 1, "distance": 2, "scanner_distance": 3, "unknown": 4}
    entities.sort(key=lambda e: (
        0 if e["health"] == "good" else (1 if e["health"] == "stale" else 2),
        _type_order.get(e["type"], 9),
        e["entity_id"],
    ))

    # Summary stats
    by_health = {}
    by_type = {}
    for e in entities:
        by_health[e["health"]] = by_health.get(e["health"], 0) + 1
        by_type[e["type"]] = by_type.get(e["type"], 0) + 1
    total_used = sum(1 for e in entities if e["used_count"] > 0)

    connection.send_result(msg["id"], {
        "entities": entities,
        "total": len(entities),
        "by_health": by_health,
        "by_type": by_type,
        "total_used_in_automations": total_used,
    })


@websocket_api.websocket_command({"type": "padspan_ha/quiet_errors"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_quiet_errors(hass: HomeAssistant, connection, msg) -> None:
    """Errors PadSpan handled quietly since Home Assistant started (quiet_errors.py):
    each site that fired, its count, and its last error with the time.

    Administrators only, and never part of any report: an error's text can
    name rooms and devices. The opt-in usage report carries the site names
    and counts alone (telemetry.build_payload).
    """
    await forward(hass, connection, msg)
