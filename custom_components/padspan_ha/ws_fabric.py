# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Websocket handlers that write the metric fabric: scanners, beacons, lights, rooms, walls, floors, map transforms.

Split out of websocket.py; registration stays there.
"""

from __future__ import annotations

import logging
import voluptuous as vol
from typing import Any
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant
from .const import (
    DOMAIN,
    DATA_SETTINGS,
    DATA_MAPS,
    DATA_MODEL,
    DATA_FABRIC,
    DATA_OBJECTS,
    DATA_CALIBRATION,
    DATA_ADAPTIVE,
    DATA_ALERTS,
    DATA_MOVEMENT,
    DATA_TRACEBACK,
    DATA_DEVICE_REGISTRY,
)
from .fabric_truth import cluster_count as _cluster_count, geom_bbox_m as _geom_bbox_m
from .ws_common import admin_if_enhanced_security, finite_float, id_text, metres, name_text, shallow
from .telemetry import OPEN_EDGE_ACTIONS
from .quiet_errors import note as _quiet_error
from .engine_forward import forward
# The engine's part of this module (the engine package's ws_fabric.py). Each name stays importable from here,
# for this file's own code and for the bridge's other files.
from .engine.padspan_engine.ws_fabric import (  # noqa: F401
    HELPER_SCALE_SOURCES,
    _HEIGHTS_MAX,
    _HEIGHT_MSG,
    _PRO_REQUIRED_MSG,
    _RECEIVER_LOCKED,
    _height_ok,
    _heights_of,
    _receiver_locked,
    _redraw_plan_pins,
    _same_spot,
    async_write_measured_transform,
    plan_rooms_m,
    receivers_to_rooms,
)

_LOGGER = logging.getLogger(__name__)


# A device's height above its floor (Live Aboard), on its placement record:
# metres, or null to clear it. Kept 0 to MAX_HEIGHT_M, to the centimetre, as
# a scanner's is (fabric_store.device_height); NaN or infinity is refused.
_HEIGHT = vol.Any(None, vol.Coerce(float))
# Walls one save may set (a real home has a few dozen), and an angle in
# radians: a few turns either way is any plan's turn or lean.
BARRIERS_MAX = 1000
ANGLE_MAX_RAD = 100.0
_ANGLE = vol.All(vol.Coerce(float), finite_float, vol.Range(min=-ANGLE_MAX_RAD, max=ANGLE_MAX_RAD))


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_scanner_remove",
        "source": str,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_scanner_remove(hass: HomeAssistant, connection, msg) -> None:
    """Remove a scanner from the positioning fabric."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_light_position_set",
        "entity_id": id_text,
        vol.Required("x_m"): metres,
        vol.Required("y_m"): metres,
        vol.Optional("floor_id"): id_text,
        vol.Optional("color"): name_text,
        vol.Optional("shape"): name_text,
        vol.Optional("rotation"): finite_float,
        vol.Optional("width_cm"): finite_float,
        vol.Optional("height_cm"): finite_float,
        vol.Optional("margin_cm"): finite_float,
        vol.Optional("label"): name_text,
        # Its height above its floor, for Live Aboard: left out, the stored
        # height stays (a drag never wipes it); null clears it.
        vol.Optional("z_m"): _HEIGHT,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_light_position_set(hass: HomeAssistant, connection, msg) -> None:
    """Place a light in real-world metres. No photo involved.

    PadSpan Pro editing. The gate used to sit on the per-photo light list in
    maps_update, which the UI stopped writing when lights moved to metres —
    so the licence guarded a path nothing used while the live one was open.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_light_height_set",
        vol.Optional("entity_id"): str,
        vol.Optional("z_m"): _HEIGHT,
        # Several at once, in one write: {entity_id: z_m or null}.
        vol.Optional("heights"): {str: _HEIGHT},
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_light_height_set(hass: HomeAssistant, connection, msg) -> None:
    """Set only the height of a placed device (any placement record: a
    light, a fan, a sensor, a lock), x/y untouched: {entity_id, z_m} or
    {heights: {entity_id: z_m}}, a z_m of null clearing it (back to the
    default for its kind). The same gate as placing a light, and the same
    fabric write path, so the history sees it like a placement. All or
    nothing: a device with no placement record refuses the lot."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_light_remove",
        "entity_id": str,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_light_remove(hass: HomeAssistant, connection, msg) -> None:
    """Un-place a light (it returns to automatic room clustering). Bright-tier editing."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_beacon_position_set",
        "key": id_text,
        vol.Required("x_m"): metres,
        vol.Required("y_m"): metres,
        vol.Optional("floor_id"): id_text,
        vol.Optional("room"): name_text,
        vol.Optional("kind"): name_text,
        vol.Optional("label"): name_text,
        # As a light's: left out, the stored height stays; null clears it.
        vol.Optional("z_m"): _HEIGHT,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_beacon_position_set(hass: HomeAssistant, connection, msg) -> None:
    """Pin a beacon in real-world metres. No photo involved."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_beacon_height_set",
        vol.Optional("key"): str,
        vol.Optional("z_m"): _HEIGHT,
        vol.Optional("heights"): {str: _HEIGHT},
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_beacon_height_set(hass: HomeAssistant, connection, msg) -> None:
    """fabric_light_height_set for a fixed beacon (by its key), on the same
    gate as pinning one: only its height; x, y and room stay."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_beacon_remove",
        "key": str,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_beacon_remove(hass: HomeAssistant, connection, msg) -> None:
    """Un-pin a beacon from the positioning fabric.

    The deletion counterpart to a manual beacon placement: a batch save only
    writes the entries it carries, so dropping a pin from an editor's draft
    has to be an explicit removal or the fabric keeps it (and re-injects it
    into the map on the next re-derive).

    Its automatic calibration points go with the pin, after a backup ("auto_removed": how many): they are PadSpan's
    own readings of the spot it was pinned at, and with the pin gone nothing says the beacon was ever there. Left in,
    they stayed for good (tests/test_unpin_auto_points.py has the house that showed it). No backup, none removed: the
    pin still goes.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_room_add",
        "room": name_text,
        vol.Optional("floor_id"): id_text,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_room_add(hass: HomeAssistant, connection, msg) -> None:
    """Add a PadSpan-native room (no HA area needed)."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_room_remove",
        "room": str,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_room_remove(hass: HomeAssistant, connection, msg) -> None:
    """Remove a room from the fabric: geometry, metadata, adjacency, scanners.

    This used to edit mdl.data directly — room_meta, adjacency and the scanner
    map — and never touched room_geometry_m, which had since moved to the
    FabricStore. The room's SHAPE therefore survived every delete, so it kept
    drawing on the map and kept being a room the positioning pipeline could
    choose. The store owns the write now, in one call, so there is no longer a
    place for a fourth copy to be forgotten.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_sync_mode_set",
        "mode": str,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_sync_mode_set(hass: HomeAssistant, connection, msg) -> None:
    """Switch fabric sync mode: 'auto' (sync from HA) or 'manual' (standalone)."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_scanner_position_set",
        "source": id_text,
        # Coerce, not float: the browser sends 2.0 back as the integer 2, and
        # a plain float check refused it — so a scanner at a whole-metre
        # height or position could never be saved again ("Saved N, failed 1").
        vol.Required("x_m"): metres,
        vol.Required("y_m"): metres,
        vol.Optional("z_m"): metres,
        vol.Optional("floor_id"): id_text,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_scanner_position_set(hass: HomeAssistant, connection, msg) -> None:
    """Set a scanner's real-world position in metres."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({
    "type": "padspan_ha/receivers_to_rooms",
    vol.Optional("undo"): bool,
    vol.Optional("dry_run"): bool,
})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_receivers_to_rooms(hass: HomeAssistant, connection, msg) -> None:
    """Every live receiver with a room that has an outline, and no position yet, put inside its room: one backup of the
    fabric, then one write through the one spatial writer (fabric.async_spatial_update, as each receiver's own save).
    What it placed is kept (settings.ai_map_wizard.receivers_placed, the smallest record the stores allow), so its Undo
    survives a reload: `undo` takes a backup, then takes back in one write only those still exactly where it put them
    (one moved, raised or refiled since is left). Counted (setup_receivers_rooms:pressed|undone, setup_receivers_placed:<band>)."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_scanner_z_set",
        "source": str,
        vol.Required("z_m"): finite_float,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_scanner_z_set(hass: HomeAssistant, connection, msg) -> None:
    """Set only a scanner's mounting height (z stays through map syncs)."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_floor_elevations_set",
        "floors": list,  # [{id, level?, floor_to_floor_m?, base_elevation_m?}]
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_floor_elevations_set(hass: HomeAssistant, connection, msg) -> None:
    """Upsert per-floor elevation data (floor-to-floor height / base elevation).

    Merge-only: unlisted floors are untouched; ids unknown to the ModelStore
    (HA-registry floor ids appear here the first time elevation data is
    written for them) are created.  Null clears a field.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_correct_room",
        "floor_id": str,
        "room": str,
        "geometry": dict,
        vol.Optional("source_map_id"): str,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_correct_room(hass: HomeAssistant, connection, msg) -> None:
    """Directly correct one room's real-world shape in the FabricStore.

    Always allowed — a committed floor blocks bulk re-commits, never
    corrections. This is the room editor's save path.

    `source_map_id` is the client asserting "this geometry is, unedited, what
    that map's placement implies right now" — the Rooms tab sends it only
    when committing an untouched Map-placements candidate room. The stamp's
    transform is read HERE, from the model store, never from the client: the
    claim is about the server's current placement, so the server records what
    that placement actually is. No readable placement, no stamp — the write
    still happens, it just carries no claim.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_rooms_merge",
        "floor_id": str,
        "keep": str,
        "rooms": [str],
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_rooms_merge(hass: HomeAssistant, connection, msg) -> None:
    """Merge rooms into one (the Rooms tab, 2026-11-10): `keep`'s outline
    becomes one clean polygon round it and `rooms` (plan_geom.merge_outline,
    the same pure function Rooms from plans merges with: one code path),
    saved through the room editor's own correction; then each of `rooms` is
    deleted as the editor's Delete does (shape, meta, adjacency, scanner
    assignments). A safety backup first (fabric and model), refused without
    one. Polygons only; every room on this floor. Calibration labels are
    never changed."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_truth_candidates",
        "floor_id": str,
    }
)
@websocket_api.async_response
async def ws_fabric_truth_candidates(hass: HomeAssistant, connection, msg) -> None:
    """Read-only preview of every form of truth a floor's layout can come
    from, so the user can compare and pick the most accurate one BEFORE
    anything is committed to the base fabric.

    Returns {fabric, transforms} — each {rooms, stats} — plus the per-map
    placement table.

    THERE USED TO BE THREE. The third, `stack`, composed the hand-tuned
    alignment and anchored it to metres, and it was a genuine second opinion
    while the alignment was stored separately. It is derived from the same
    record `transforms` reads, so the two agree to 0.0 m by construction —
    measured over 20 maps, exactly zero. A truth selector offering two
    candidates that cannot differ is not a comparison, and an owner picking
    between them is being asked a question with one answer.

    `agrees` and the two repair buttons went with it, for the same reason: a
    map cannot disagree with itself. Every one of the four historical states
    they were built to catch — a trim, a 50 m displacement, a half-turn, a
    mirror — reports nothing here now, because the picture moves with the
    record. See `map_geometry_faults` for the faults that are still possible.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_rooms_reconcile",
        "floor_id": str,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_rooms_reconcile(hass: HomeAssistant, connection, msg) -> None:
    """Re-derive this floor's provenance-clean rooms from their maps' current
    placements. The ONE sanctioned map→fabric write, and only as this
    explicit command — never a side effect of another save.

    Eligibility is decided HERE, at execution time, by
    `fabric_truth.reconcilable_rooms` — a client cannot widen the set by
    sending room names, because it does not send any. A room a person has
    hand-corrected carries no provenance stamp and is structurally out of
    reach. Every skip and every failure is reported by name; nothing is
    swallowed. (Its silent, unconditional ancestor is the f3466fc incident —
    see the FabricStore header for why this one is shaped the way it is.)
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_rf_barrier_set",
        "barrier": vol.All(dict, shallow),
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_rf_barrier_set(hass: HomeAssistant, connection, msg) -> None:
    """Add or update an RF barrier in real-world metres, by id.

    A barrier without an id is new; the reply carries the stored entry with
    the id it was given, and that id is how it is addressed from then on.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_rf_barrier_remove",
        "barrier_id": str,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_rf_barrier_remove(hass: HomeAssistant, connection, msg) -> None:
    """Remove an RF barrier by id."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_rf_barrier_rails_stamp",
        vol.Required("rails"): {str: vol.In(("glass", "none"))},
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_rf_barrier_rails_stamp(hass: HomeAssistant, connection, msg) -> None:
    """Open edges from before 2026-11-02 get the railing they showed as their
    own word (live_aboard.js stampEdgeRails, after a Save of the person's own).
    Only the `rail` key changes, on the record as stored, where it stands
    (FabricStore.async_stamp_barrier_rails).
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_open_edges_apply",
        vol.Required("action"): vol.In(OPEN_EDGE_ACTIONS),
        vol.Optional("set_barriers", default=list): vol.All([vol.All(dict, shallow)], vol.Length(max=BARRIERS_MAX)),
        vol.Optional("remove_barrier_ids", default=list): [str],
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_open_edges_apply(hass: HomeAssistant, connection, msg) -> None:
    """The Open edges tool's one write (Mapping → Edit → Signal walls): the open
    edges, what is left of a wall one replaces and the walls it removes, in one
    save, all or nothing, so a dropped connection can't leave half a wall. Each
    use counts once, as open_edge:<action>, never as walls placed.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_map_transform_set",
        "map_id": id_text,
        "transform": vol.All(dict, shallow),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_fabric_map_transform_set(hass: HomeAssistant, connection, msg) -> None:
    """Set the affine transform for a map (frac ↔ metres).

    Admin-gated with its three siblings. It rewrites where a map sits in the
    house, which every position, every room and the world frame itself are
    read through — the same write `fabric_map_reanchor` has always required an
    admin for. Without the decorator any authenticated HA user could move any
    map.
    """
    await forward(hass, connection, msg)






@websocket_api.websocket_command(
    {
        "type": "padspan_ha/fabric_map_reanchor",
        "map_id": id_text,
        vol.Optional("origin_x_m"): metres,
        vol.Optional("origin_y_m"): metres,
        vol.Optional("rotation_rad"): _ANGLE,
        vol.Optional("scale_x_m"): metres,
        vol.Optional("scale_y_m"): metres,
        vol.Optional("shear_rad"): _ANGLE,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_fabric_map_reanchor(hass: HomeAssistant, connection, msg) -> None:
    """Explicitly redefine a map's placement. All six fields.

    THE ALIGN EDITOR'S COMMIT. Dragging a plan over another one is a
    placement now, not a separate "stack" the metre record could not see, so
    the whole placement comes through here — scales and lean included — and
    through the one guard that can refuse it. Metres are the truth: the map's
    fracs re-derive through the new placement. Refuses (writing nothing) when
    it would strand the calibration pins off the map, and says so, which is
    why it is a Save button and not a mouseup.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/fabric_health"})
@websocket_api.async_response
async def ws_fabric_health(hass: HomeAssistant, connection, msg) -> None:
    """Run diagnostic checks on the positioning fabric (Phase 1-3)."""
    checks: list[dict[str, Any]] = []
    mdl = hass.data.get(DOMAIN, {}).get(DATA_MODEL)
    cal = hass.data.get(DOMAIN, {}).get(DATA_CALIBRATION)
    ms = hass.data.get(DOMAIN, {}).get(DATA_MAPS)
    pc = hass.data.get(DOMAIN, {}).get("presence_coordinator")

    # ── Phase 1: Fabric sync ────────────────────────────────────────────────
    if mdl:
        scanners = mdl.data.get("scanners", {})
        sync_mode = mdl.sync_mode()
        ha_sync_count = sum(1 for s in scanners.values() if isinstance(s, dict) and s.get("source_type") == "ha_sync")
        manual_count = sum(1 for s in scanners.values() if isinstance(s, dict) and s.get("source_type") == "manual")
        adj = mdl.adjacency()
        adj_room_count = len(adj)
        adj_edge_count = sum(len(v) for v in adj.values()) // 2

        checks.append({
            "group": "fabric_sync", "name": "Sync Mode",
            "ok": True, "value": sync_mode,
            "detail": f"Mode: {sync_mode}",
        })
        checks.append({
            "group": "fabric_sync", "name": "Scanners in Fabric",
            "ok": len(scanners) > 0, "value": len(scanners),
            "detail": f"{len(scanners)} total ({ha_sync_count} ha_sync, {manual_count} manual)",
        })
        # List scanner→room mappings
        scanner_list = []
        for src, info in sorted(scanners.items()):
            if isinstance(info, dict):
                scanner_list.append({
                    "source": src, "room": info.get("room", "?"),
                    "floor_id": info.get("floor_id", "?"),
                    "source_type": info.get("source_type", "?"),
                })
        # Adjacency: pass if we have adjacency data OR centroid-based adjacency is active
        _has_centroids = bool(mdl.room_centroids_m()) or bool(mdl.room_geometry_m())
        checks.append({
            "group": "fabric_sync", "name": "Adjacency",
            "ok": adj_room_count > 0 or _has_centroids or len(scanners) <= 1,
            "value": f"{adj_room_count} rooms, {adj_edge_count} edges" + (" (centroids active)" if _has_centroids and adj_room_count == 0 else ""),
            "detail": f"{adj_room_count} rooms with neighbors, {adj_edge_count} bidirectional edges" +
                      (". Centroid-based adjacency prior active from room geometry." if _has_centroids and adj_room_count == 0 else ""),
        })
    else:
        checks.append({
            "group": "fabric_sync", "name": "ModelStore",
            "ok": False, "value": "not loaded",
            "detail": "ModelStore is not initialized — fabric is offline",
        })
        scanner_list = []

    # ── Phase 2: Spatial model ───────────────────────────────────────────────
    if mdl:
        positions = mdl.scanner_positions_m()
        geometry = mdl.room_geometry_m()
        barriers = mdl.rf_barriers_m()
        transforms = mdl.data.get("map_transforms", {})

        checks.append({
            "group": "spatial", "name": "Scanner Positions (metres)",
            "ok": len(positions) > 0, "value": len(positions),
            "detail": f"{len(positions)} scanners have real-world metre positions",
        })
        checks.append({
            "group": "spatial", "name": "Room Geometry (metres)",
            "ok": len(geometry) > 0, "value": len(geometry),
            "detail": f"{len(geometry)} rooms have real-world geometry (poly/circle)",
        })
        checks.append({
            "group": "spatial", "name": "RF Barriers (metres)",
            "ok": True, "value": len(barriers),
            "detail": f"{len(barriers)} barriers in real-world metre space",
        })
        # Build transform detail with scale and measurement info
        _tx_details = []
        for _mid, _tx in transforms.items():
            sx = _tx.get("scale_x_m", 0)
            sy = _tx.get("scale_y_m", 0)
            _refs = _tx.get("reference_measurements") or []
            _ref_str = f", {len(_refs)} ref measurement(s)" if _refs else ""
            _map_name = ""
            if ms:
                _m = ms.get_map(_mid)
                if _m:
                    _map_name = _m.get("name", _mid)
            _tx_details.append(f"{_map_name or _mid}: {sx:.1f}m × {sy:.1f}m{_ref_str}")
        checks.append({
            "group": "spatial", "name": "Map Transforms",
            "ok": len(transforms) > 0 or (ms and not ms.list_maps()),
            "value": len(transforms),
            "detail": "; ".join(_tx_details) if _tx_details else "No transforms",
        })
        # Reference measurements check
        _total_refs = sum(len(t.get("reference_measurements") or []) for t in transforms.values() if isinstance(t, dict))
        _has_refs = _total_refs > 0
        checks.append({
            "group": "spatial", "name": "Scale Calibration",
            "ok": _has_refs,
            "value": f"{_total_refs} measurement(s)" if _has_refs else "not calibrated",
            "detail": f"{_total_refs} reference distance measurement(s) from the Measure tool" if _has_refs else "Use the Measure tool in Mapping \u2192 Edit to set real-world scale from known distances",
        })

        # Check if coordinator is using metre model
        use_metres = getattr(pc, "_use_metres", False) if pc else False
        checks.append({
            "group": "spatial", "name": "Coordinator Mode",
            "ok": True, "value": "metres" if use_metres else "map fractions",
            "detail": "Presence coordinator is using " + ("real-world metre model" if use_metres else "legacy map-fraction model"),
        })

        # Scanner positions detail list
        position_list = []
        for src, pos in sorted(positions.items()):
            if isinstance(pos, dict):
                position_list.append({
                    "source": src,
                    "x_m": pos.get("x_m"), "y_m": pos.get("y_m"), "z_m": pos.get("z_m"),
                    "floor_id": pos.get("floor_id", "?"),
                    "map_id": pos.get("map_id"),
                })

        # Room geometry detail list
        geometry_list = []
        centroids = mdl.room_centroids_m()
        for room, geo in sorted(geometry.items()):
            if isinstance(geo, dict):
                c = centroids.get(room)
                geometry_list.append({
                    "room": room, "type": geo.get("type", "?"),
                    "floor_id": geo.get("floor_id", "?"),
                    "origin": geo.get("committed_by") or geo.get("origin", "?"),
                    "centroid_m": [round(c[0], 2), round(c[1], 2)] if c else None,
                })

        # ── Fabric floor status + disconnected-cluster diagnostic ─────────
        # A floor whose room shapes form more than one spatially disconnected
        # group is the signature of the fabricated-transform corruption —
        # surface it proactively instead of waiting for positioning to lie.
        _fab = hass.data.get(DOMAIN, {}).get(DATA_FABRIC)
        fabric_floors = _fab.floors_status() if _fab else {}
        _by_floor: dict[str, list] = {}
        for _room, _geo in geometry.items():
            if isinstance(_geo, dict):
                _bb = _geom_bbox_m(_geo)
                if _bb:
                    _by_floor.setdefault(str(_geo.get("floor_id", "?")), []).append(_bb)
        for _fl, _bbs in _by_floor.items():
            _clusters = _cluster_count(_bbs)
            _entry = fabric_floors.setdefault(_fl, {"rooms": len(_bbs)})
            _entry["clusters"] = _clusters
            _entry["bbox_w_m"] = round(max(b[2] for b in _bbs) - min(b[0] for b in _bbs), 1)
            _entry["bbox_h_m"] = round(max(b[3] for b in _bbs) - min(b[1] for b in _bbs), 1)
            checks.append({
                "group": "spatial", "name": f"Floor '{_fl}' coherence",
                "ok": _clusters <= 1,
                "value": f"{_clusters} cluster" + ("s" if _clusters != 1 else ""),
                "detail": (
                    f"{len(_bbs)} rooms form one connected floor plan"
                    if _clusters <= 1 else
                    f"{len(_bbs)} rooms fall into {_clusters} disconnected groups — "
                    "open Mapping → Layout and drag the stray group into place"
                ),
            })
    else:
        position_list = []
        geometry_list = []
        fabric_floors = {}

    # ── Phase 3: Calibration metres ──────────────────────────────────────────
    if cal:
        pts = cal.data.get("points", [])
        total_pts = len(pts)
        pts_with_m = sum(1 for p in pts if p.get("x_m") is not None)
        pts_without_m = total_pts - pts_with_m

        checks.append({
            "group": "calibration", "name": "Calibration Points",
            "ok": total_pts > 0, "value": total_pts,
            "detail": f"{total_pts} total calibration fingerprint points",
        })
        checks.append({
            "group": "calibration", "name": "Points with Metres",
            "ok": pts_without_m == 0 or total_pts == 0,
            "value": f"{pts_with_m}/{total_pts}",
            "detail": f"{pts_with_m} of {total_pts} points have x_m/y_m coordinates" +
                      (f" ({pts_without_m} with no real-world position — record them again where you are standing)" if pts_without_m > 0 else " — all anchored"),
        })

        # ModelStore wired?
        has_model_ref = cal._model is not None
        checks.append({
            "group": "calibration", "name": "ModelStore Wired",
            "ok": has_model_ref, "value": "yes" if has_model_ref else "no",
            "detail": "CalibrationStore " + ("has" if has_model_ref else "MISSING") + " reference to ModelStore for metre conversions",
        })

        # RF trained in metres? Only the Random Forest setting uses it: with
        # k-NN it is not trained at all, which is not a fault.
        rf_trained = cal.rf_trained
        rf_state = cal.rf_state
        rf_metres = getattr(cal._rf, "_use_metres", False) if rf_trained else False
        if rf_state == "not_used":
            rf_ok, rf_value = True, "not used"
            rf_detail = "Only the Learned model setting uses it; positioning matches calibration points (k-NN)"
        elif rf_trained:
            rf_ok, rf_value = True, "metres" if rf_metres else "fractions"
            rf_detail = "Random Forest trained in " + ("metre" if rf_metres else "fraction") + " space" + (
                "; training again with the new points" if rf_state == "training" else "")
        elif rf_state == "training":
            rf_ok, rf_value = True, "training"
            rf_detail = "Random Forest training; positioning matches calibration points until it is ready"
        else:
            rf_ok, rf_value, rf_detail = False, "not trained", "RF not trained (need ≥4 points)"
        checks.append({
            "group": "calibration", "name": "RF Model",
            "ok": rf_ok, "value": rf_value, "detail": rf_detail,
        })

        # LOO accuracy
        loo = await cal.async_loo_accuracy()      # the executor: P² comparisons
        if loo:
            err_str = f"{loo['mean_error_m']}m"
            checks.append({
                "group": "calibration", "name": "LOO Accuracy",
                "ok": True, "value": err_str,
                "detail": f"Mean error: {err_str}, median: "
                          f"{loo.get('median_error_m', '?')}m "
                          f"({loo['point_count']} points)",
            })
    else:
        checks.append({
            "group": "calibration", "name": "CalibrationStore",
            "ok": False, "value": "not loaded",
            "detail": "CalibrationStore is not initialized",
        })

    # ── Device Registry ───────────────────────────────────────────────────
    try:
        from .const import DATA_DEVICE_REGISTRY
        _dev_reg = hass.data.get(DOMAIN, {}).get(DATA_DEVICE_REGISTRY)
        if _dev_reg:
            _dev_count = _dev_reg.device_count()
            _labeled = _dev_reg.all_labeled()
            _labeled_count = len(_labeled)
            checks.append({
                "group": "identity", "name": "Device Registry",
                "ok": True, "value": f"{_dev_count} devices",
                "detail": f"{_dev_count} persistent devices, {_labeled_count} labeled",
            })
            # Migration status
            obj_store = hass.data.get(DOMAIN, {}).get(DATA_OBJECTS)
            _obj_count = len(obj_store.all()) if obj_store else 0
            _needs_migration = _dev_count == 0 and _obj_count > 0
            checks.append({
                "group": "identity", "name": "Identity Migration",
                "ok": not _needs_migration,
                "value": "needed" if _needs_migration else "complete",
                "detail": (f"{_obj_count} objects in legacy store need migration to Device Registry"
                           if _needs_migration else
                           f"Device Registry active ({_dev_count} devices, {_labeled_count} labeled)"),
            })
        else:
            checks.append({
                "group": "identity", "name": "Device Registry",
                "ok": False, "value": "not loaded",
                "detail": "DeviceRegistry is not initialized",
            })
    except Exception:
        _quiet_error("ws_fabric:health_device_registry")
        pass

    # ── Dependent store identity migration ──────────────────────────────────
    try:
        from .const import DATA_MOVEMENT, DATA_TRACEBACK, DATA_ALERTS, DATA_DEVICE_REGISTRY
        _dev_reg = hass.data.get(DOMAIN, {}).get(DATA_DEVICE_REGISTRY)
        if _dev_reg and _dev_reg.device_count() > 0:
            # Movement store: check how many entries have padspan_id
            _mv = hass.data.get(DOMAIN, {}).get(DATA_MOVEMENT)
            if _mv:
                _mv_total = len(_mv.entries)
                _mv_with_pid = sum(1 for e in _mv.entries if e.get("padspan_id"))
                checks.append({
                    "group": "identity", "name": "Movement History",
                    "ok": _mv_total == 0 or _mv_with_pid > 0,
                    "value": f"{_mv_with_pid}/{_mv_total}",
                    "detail": f"{_mv_with_pid} of {_mv_total} movement entries have stable padspan_id",
                })

            # Traceback: check recent frames for padspan_id
            _tb = hass.data.get(DOMAIN, {}).get(DATA_TRACEBACK)
            if _tb and _tb.frames:
                _recent = _tb.frames[-min(100, len(_tb.frames)):]
                _tb_objs = sum(len(f.get("o", [])) for f in _recent)
                _tb_with_pid = sum(1 for f in _recent for o in f.get("o", []) if o.get("pid"))
                checks.append({
                    "group": "identity", "name": "Traceback Frames",
                    "ok": _tb_objs == 0 or _tb_with_pid > 0,
                    "value": f"{_tb_with_pid}/{_tb_objs} (last 100 frames)",
                    "detail": f"{_tb_with_pid} of {_tb_objs} traceback objects have stable padspan_id",
                })

            # Alert configs: check for padspan_id
            _al = hass.data.get(DOMAIN, {}).get(DATA_ALERTS)
            if _al:
                _al_total = len(_al.data)
                _al_with_pid = sum(1 for v in _al.data.values() if isinstance(v, dict) and v.get("padspan_id"))
                checks.append({
                    "group": "identity", "name": "Follow Alerts",
                    "ok": _al_total == 0 or _al_with_pid > 0,
                    "value": f"{_al_with_pid}/{_al_total}",
                    "detail": f"{_al_with_pid} of {_al_total} alert configs have stable padspan_id",
                })
    except Exception:
        _quiet_error("ws_fabric:health_padspan_ids")
        pass

    # ── Label pipeline health ───────────────────────────────────────────────
    try:
        from .const import DATA_DEVICE_REGISTRY
        _dev_reg = hass.data.get(DOMAIN, {}).get(DATA_DEVICE_REGISTRY)
        obj_store = hass.data.get(DOMAIN, {}).get(DATA_OBJECTS)
        if _dev_reg:
            # Compare label counts: DeviceRegistry vs ObjectStore
            _reg_labeled = len(_dev_reg.all_labeled())
            _obj_labeled = 0
            _obj_only = 0  # labels in ObjectStore but NOT in DeviceRegistry
            if obj_store:
                _obj_all = obj_store.all()
                for _oaddr, _oval in _obj_all.items():
                    if isinstance(_oval, dict) and _oval.get("label"):
                        _obj_labeled += 1
                        _pid = _dev_reg.resolve(_oaddr)
                        if not _pid or not _dev_reg.get_label(_pid):
                            _obj_only += 1
            checks.append({
                "group": "identity", "name": "Label Pipeline",
                "ok": _obj_only == 0,
                "value": f"Registry: {_reg_labeled}, Legacy: {_obj_labeled}" + (f", {_obj_only} unmigrated" if _obj_only else ""),
                "detail": (f"{_obj_only} labels exist only in legacy ObjectStore — re-save them or restart to trigger migration"
                           if _obj_only else
                           f"All labels in DeviceRegistry ({_reg_labeled} devices). Legacy ObjectStore has {_obj_labeled} entries (fallback only)."),
            })
    except Exception:
        _quiet_error("ws_fabric:health_label_pipeline")
        pass

    # ── HA Entity identity ──────────────────────────────────────────────────
    try:
        from .const import DATA_DEVICE_REGISTRY
        _dev_reg = hass.data.get(DOMAIN, {}).get(DATA_DEVICE_REGISTRY)
        _pc = hass.data.get(DOMAIN, {}).get("presence_coordinator")
        if _dev_reg and _pc and _pc.data:
            _ent_total = len(_pc.data)
            _ent_with_pid = sum(1 for v in _pc.data.values() if isinstance(v, dict) and v.get("padspan_id"))
            checks.append({
                "group": "identity", "name": "Entity Identity",
                "ok": _ent_total == 0 or _ent_with_pid > 0,
                "value": f"{_ent_with_pid}/{_ent_total}",
                "detail": f"{_ent_with_pid} of {_ent_total} tracked objects have padspan_id (used for HA device identity)",
            })
    except Exception:
        _quiet_error("ws_fabric:health_entity_identity")
        pass

    # ── Phase B: Multi-floor + Occupancy ────────────────────────────────────
    try:
        _ad = hass.data.get(DOMAIN, {}).get(DATA_ADAPTIVE)
        _pc = hass.data.get(DOMAIN, {}).get("presence_coordinator")
        if _ad:
            # Floor transition learning
            _ft = _ad.data.get("floor_transitions", {})
            _ft_total = sum(e.get("n", 0) for e in _ft.values() if isinstance(e, dict))
            _ft_pairs = len(_ft)
            checks.append({
                "group": "multifloor", "name": "Floor Transition Learning",
                "ok": True, "value": f"{_ft_total} observations, {_ft_pairs} pairs",
                "detail": f"{_ft_total} floor transitions recorded across {_ft_pairs} floor pairs" +
                          (f" ({', '.join(k + ':' + str(v.get('n',0)) for k,v in _ft.items() if isinstance(v,dict))})" if _ft_pairs else "")
                          if _ft_total else "No floor transitions recorded yet — learning starts automatically when devices change floors",
            })
            # Learned cross-floor attenuation
            _fp = _ad.data.get("floor_pairs", {})
            _fp_ready = sum(1 for v in _fp.values() if isinstance(v, dict) and v.get("n", 0) >= 10)
            _fp_total = len(_fp)
            checks.append({
                "group": "multifloor", "name": "Cross-Floor Attenuation",
                "ok": True, "value": f"{_fp_ready}/{_fp_total} pairs ready",
                "detail": f"{_fp_ready} floor pairs have enough data (>10 obs) for learned attenuation correction" +
                          (". " + ", ".join(f"{k}: {v.get('mean',0):.1f}dB ({v.get('n',0)} obs)" for k,v in _fp.items() if isinstance(v,dict) and v.get("n",0) >= 10) if _fp_ready else ""),
            })
        # Dwell tracking
        if _pc:
            _dwell_count = len(getattr(_pc, "_room_dwell_start", {}))
            _floor_count = len(getattr(_pc, "_device_floor", {}))
            checks.append({
                "group": "multifloor", "name": "Dwell Tracking",
                "ok": True, "value": f"{_dwell_count} devices tracked",
                "detail": f"{_dwell_count} devices with room dwell tracking, {_floor_count} with floor assignment",
            })
        # Occupancy
        try:
            _st_occ = hass.data.get(DOMAIN, {}).get(DATA_SETTINGS)
            _occ_training = ((_st_occ.data if _st_occ else {}).get("occupancy_training") or []) if _st_occ else []
            _occ_mult = float((_st_occ.data if _st_occ else {}).get("occupancy_multiplier", 1.5)) if _st_occ else 1.5
            checks.append({
                "group": "occupancy", "name": "Occupancy Estimator",
                "ok": True, "value": f"multiplier {_occ_mult}x, {len(_occ_training)} training observations",
                "detail": f"BLE device multiplier: {_occ_mult}x" +
                          (f" (trained from {len(_occ_training)} observations)" if _occ_training else " (default — train with actual headcounts to improve accuracy)"),
            })
        except Exception:
            _quiet_error("ws_fabric:health_occupancy")
            pass
    except Exception:
        _quiet_error("ws_fabric:health_adaptive")
        pass

    # ── Phase 4: HA recorder health ────────────────────────────────────────
    # A recorder can go silently comatose — its own thread stays alive, its
    # queue drains, but rows stop landing in the database — with nothing
    # anywhere warning about it (confirmed live on a real install,
    # 2026-09-02 to 09-07: five days of missing history across three
    # unrelated integrations, discovered only by chance while looking at an
    # unrelated chart). No entity-agnostic "is the DB still being written
    # to" signal exists in HA's public API — recorder.recording/backlog only
    # report the in-memory queue's own health, not whether commits actually
    # land — so this cross-checks whichever entities changed most recently
    # SYSTEM-WIDE (never scoped to padspan's own entities: this is a general
    # HA recorder check, "so this is consistent" per the owner's own ask)
    # against their own persisted history. Sampling several avoids a false
    # "unhealthy" reading from picking the one candidate that happens to be
    # excluded from recording entirely (recorder: exclude in configuration.yaml,
    # or this integration's own settings.recorder excludes) rather than one
    # the recorder has actually stopped writing.
    try:
        from homeassistant.components.recorder import history as _rec_history  # noqa: PLC0415
        from homeassistant.helpers.recorder import get_instance as _rec_instance  # noqa: PLC0415
        from homeassistant.util import dt as _dt_util  # noqa: PLC0415

        _rec = _rec_instance(hass)
        _recent_states = sorted(
            (s for s in hass.states.async_all() if s.last_updated),
            key=lambda s: s.last_updated, reverse=True,
        )[:8]
        _lag_s: float | None = None
        _sample_eid: str | None = None
        for _st in _recent_states:
            _db = await _rec.async_add_executor_job(
                _rec_history.get_last_state_changes, hass, 1, _st.entity_id)
            _db_states = _db.get(_st.entity_id) or []
            if not _db_states:
                continue  # likely just excluded from recording — try the next candidate
            _lag_s = (_dt_util.utcnow() - _db_states[-1].last_updated).total_seconds()
            _sample_eid = _st.entity_id
            break
        if _sample_eid is None:
            checks.append({
                "group": "recorder", "name": "Recorder Writing History",
                "ok": False, "value": "unknown",
                "detail": "Every recently-changed entity sampled has no recorder "
                          "history at all — cannot tell whether the recorder is writing.",
            })
        else:
            # 15 minutes is generous over any real commit_interval (default 1s,
            # rarely configured past a few minutes) — margin against false alarms,
            # not a claim that a healthy recorder normally lags this much.
            _healthy = _lag_s is not None and _lag_s < 900
            checks.append({
                "group": "recorder", "name": "Recorder Writing History",
                "ok": _healthy,
                "value": f"{int(_lag_s)}s behind" if _lag_s is not None else "unknown",
                "detail": (
                    f"{_sample_eid}'s last DB-persisted change is {int(_lag_s)}s behind its live state"
                    if _healthy else
                    f"{_sample_eid} changed live, but its last recorder entry is {int(_lag_s)}s old — "
                    "the recorder may have stopped writing (a full HA core restart has fixed this before)"
                ),
            })
        checks.append({
            "group": "recorder", "name": "Recorder Thread",
            "ok": bool(getattr(_rec, "recording", True)) and not getattr(_rec, "migration_in_progress", False),
            "value": "running" if getattr(_rec, "recording", True) else "stopped",
            "detail": f"queue backlog: {getattr(_rec, 'backlog', '?')}" +
                      (" — schema migration in progress" if getattr(_rec, "migration_in_progress", False) else ""),
        })
    except Exception as _e:
        _quiet_error("ws_fabric:health_recorder")
        checks.append({
            "group": "recorder", "name": "Recorder Writing History",
            "ok": False, "value": "error",
            "detail": f"Could not check recorder health: {_e}",
        })

    # ── Summary ──────────────────────────────────────────────────────────────
    total = len(checks)
    passed = sum(1 for c in checks if c["ok"])
    failed = total - passed

    # ── Maps diagnostic info ───────────────────────────────────────────────
    maps_diag: list[dict[str, Any]] = []
    if ms:
        # Walls live in the fabric, per floor — not on a photograph.
        _mdl_h = hass.data.get(DOMAIN, {}).get(DATA_MODEL)
        _bars_by_floor: dict[str, int] = {}
        for _b in (_mdl_h.rf_barriers_m() if _mdl_h else []):
            _fl = str(_b.get("floor_id") or "")
            _bars_by_floor[_fl] = _bars_by_floor.get(_fl, 0) + 1
        for m in ms.list_maps():
            img = m.get("image") or {}
            cal = m.get("calibration") or {}
            stk = m.get("stack") or {}
            maps_diag.append({
                "id": m.get("id", "?"),
                "name": m.get("name", "?"),
                "floor_id": m.get("floor_id", "?"),
                "width": img.get("width", 0),
                "height": img.get("height", 0),
                "px_per_meter": cal.get("px_per_meter"),
                "cal_mode": cal.get("mode", "none"),
                "z_level": stk.get("z_level", 0),
                "has_receivers": len(m.get("receivers") or []),
                "has_room_bounds": len(m.get("room_bounds") or {}),
                "has_rf_barriers": _bars_by_floor.get(str(m.get("floor_id") or ""), 0),
            })

    connection.send_result(msg["id"], {
        "summary": {"total": total, "passed": passed, "failed": failed, "healthy": failed == 0},
        "checks": checks,
        "scanners": scanner_list,
        "scanner_positions_m": position_list if mdl else [],
        "room_geometry_m": geometry_list if mdl else [],
        "fabric_floors": fabric_floors,
        "adjacency": mdl.adjacency() if mdl else {},
        "maps": maps_diag,
    })


@websocket_api.websocket_command({"type": "padspan_ha/fabric_resync"})
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_fabric_resync(hass: HomeAssistant, connection, msg) -> None:
    """Wipe all ha_sync scanner entries and rebuild clean from HA + snapshot.

    Fixes stale room/floor assignments. Preserves manual entries.
    Also prunes to actual BLE radios only.
    """
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/fabric_reset_spatial"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_fabric_reset_spatial(hass: HomeAssistant, connection, msg) -> None:
    """Reset the spatial model (Phase 2+3).

    Clears scanner positions, beacon positions (each beacon's height goes
    with it) and barriers, after an automatic backup of the fabric store
    (no backup, no reset). Placed lights and devices, and their heights, are
    kept, as the button's own warning says. The room
    fabric (FabricStore) is deliberately untouched — a built floor's room
    shapes are ground truth and no reset may wipe them. Calibration points
    keep their metres, and map_transforms (each map's placement and measured
    scale) are kept, for the same reason: they are the only record and
    nothing rebuilds them ("Migrate to Metres", which used to, is gone, and
    since the derived-placement conversion maps[].stack holds no placement).
    """
    await forward(hass, connection, msg)
