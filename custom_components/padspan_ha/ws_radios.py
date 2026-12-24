# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Websocket handlers for scanner (radio) management.

Split out of websocket.py; registration stays there.

The engine's file of the same name (engine/padspan_engine/ws_radios.py) holds the body of `scanner_offset_set`,
`radio_lost_set`, `radio_disabled_set` and `radio_reset`. Each of their handlers here keeps its schema and its access
rule, and forwards the command to the engine. `radio_area_set` stays here: it writes an area into Home Assistant's
device registry. `radio_audit` stays here too: it reads a device's hardware version and the ESPHome config entries,
which the engine's views of Home Assistant do not hold.
"""

from __future__ import annotations

import voluptuous as vol
from typing import Any
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry, device_registry
from .const import (
    refusal,
    DOMAIN,
    DATA_MODEL,
)
from .engine_forward import forward
from .ws_common import admin_if_enhanced_security, _invalidate_snapshot_cache, RadioDeviceIndex, finite_float, id_text
from .util import ha_device_config_entries
from .quiet_errors import note as _quiet_error


@websocket_api.websocket_command({
    "type": "padspan_ha/scanner_offset_set",
    "source": str,
    vol.Optional("offset_db", default=0.0): finite_float,
})
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_scanner_offset_set(hass: HomeAssistant, connection, msg) -> None:
    """Set (or clear) the RSSI calibration offset for a single Bluetooth scanner."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/radio_area_set",
        vol.Optional("device_id"): str,
        vol.Optional("source"): str,
        vol.Optional("area_name"): str,
    }
)
@websocket_api.async_response
async def ws_radio_area_set(hass: HomeAssistant, connection, msg) -> None:
    """Assign a BLE scanner to an HA area.  This is how PadSpan knows which
    room a scanner is in — the scanner's area becomes the "room" for objects
    it hears the loudest.  Pass area_name='' to clear the assignment.
    """
    dev_id = (msg.get("device_id") or "").strip()
    source = (msg.get("source") or "").strip()
    area_name = (msg.get("area_name") or "").strip()

    # Resolve device_id from the source string if not provided directly.
    #
    # An area written to the wrong scanner is worse than an area not written at
    # all: it silently moves a room. So a name that collides with another
    # device's is reported back rather than guessed between (issue #65).
    ambiguous: list = []
    if not dev_id and source:
        try:
            match = RadioDeviceIndex(hass).resolve(source)
            if match.device is not None:
                dev_id = match.device.id
            ambiguous = match.candidates
        except Exception:
            _quiet_error("ws_radios:area_set_match")
            pass

    if not dev_id:
        if ambiguous:
            connection.send_error(
                msg["id"], "device_ambiguous",
                **refusal("This radio's name matches more than one HA device ({devices}). Rename them so none is "
                          "contained in another, then try again.", devices=", ".join(str(c) for c in ambiguous[:4])),
            )
            return
        connection.send_error(msg["id"], "device_not_found", "Home Assistant has no device for this receiver, so its room can't be set here: set its area in Home Assistant.")
        return

    # Resolve area_id from area_name (blank → clear area assignment)
    area_id: str | None = None
    if area_name:
        try:
            ar_r = area_registry.async_get(hass)
            for a in ar_r.async_list_areas():
                if a.name.casefold() == area_name.casefold():
                    area_id = a.id
                    break
        except Exception:
            _quiet_error("ws_radios:area_set_areas")
            pass
        if not area_id:
            connection.send_error(msg["id"], "area_not_found", **refusal("There's no area called {area} in Home Assistant.", area=area_name))
            return

    try:
        dr_u = device_registry.async_get(hass)
        dr_u.async_update_device(dev_id, area_id=area_id)
        _invalidate_snapshot_cache(hass)
        connection.send_result(msg["id"], {"ok": True, "device_id": dev_id, "area_id": area_id, "area_name": area_name or None})
    except Exception as e:
        connection.send_error(msg["id"], "update_failed", str(e)[:500])


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/radio_lost_set",
        "source": id_text,
        "lost": bool,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_radio_lost_set(hass: HomeAssistant, connection, msg) -> None:
    """Mark or unmark a BLE radio as 'lost' (excluded from location math)."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/radio_disabled_set",
        "source": id_text,
        "disabled": bool,
    }
)
@websocket_api.async_response
@admin_if_enhanced_security
async def ws_radio_disabled_set(hass: HomeAssistant, connection, msg) -> None:
    """Mark or unmark a BLE radio as 'disabled' (intentionally excluded from location math)."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command(
    {
        "type": "padspan_ha/radio_reset",
        "source": str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_radio_reset(hass: HomeAssistant, connection, msg) -> None:
    """Nuclear reset for a single BLE scanner — clears ALL associated data.

    Used when a scanner is replaced or relocated.  Clears across 6 subsystems:
      1. Settings: RSSI offset, lost flag, disabled flag
      2. Maps: receiver pin placements on all maps
      3. Calibration: removes all scanner_readings entries + prunes empty points
      4. Adaptive: removes room fingerprint observations from this scanner
      5. Presence coordinator: clears Kalman/EMA smoothing state
      6. Bluetooth live: clears advertisement cache entries from this scanner
    """
    await forward(hass, connection, msg)


def live_radios(hass: HomeAssistant) -> list[dict[str, Any]]:
    """The Bluetooth radios heard in the last five minutes: what counts as a live receiver (the audit here, and
    "Put my receivers in their rooms", ws_fabric.ws_receivers_to_rooms: one rule)."""
    from .bluetooth_live import get_bluetooth_live  # noqa: PLC0415
    bl = get_bluetooth_live(hass)
    return list(((bl.get_snapshot(max_ads=0, max_age_s=300) if bl else {}) or {}).get("radios") or [])


@websocket_api.websocket_command({"type": "padspan_ha/radio_audit"})
@websocket_api.async_response
async def ws_radio_audit(hass: HomeAssistant, connection, msg) -> None:
    """Cross-reference BLE radios with ESPHome devices and fabric scanners.

    For each active BLE radio, returns:
    - BLE source info (source, name, connectable, scanning, last_heard)
    - HA device info (name, manufacturer, model, sw_version, hw_version, MACs)
    - ESPHome identification (config entry, identifiers)
    - Area/floor assignment from HA vs fabric
    - Mismatch flags when HA and fabric disagree
    """
    dr = device_registry.async_get(hass)
    ar = area_registry.async_get(hass)

    # Area lookups
    area_id_to_name: dict[str, str] = {}
    area_id_to_floor: dict[str, str] = {}
    for a in ar.async_list_areas():
        area_id_to_name[a.id] = a.name
        fl = getattr(a, "floor_id", None)
        if fl:
            area_id_to_floor[a.id] = str(fl)

    # Get live BLE snapshot
    radios = live_radios(hass)

    # Fabric scanner mappings
    mdl = hass.data.get(DOMAIN, {}).get(DATA_MODEL)
    fabric_scanners = (mdl.data.get("scanners") or {}) if mdl else {}
    fabric_positions = mdl.scanner_positions_m() if mdl else {}

    # Built once for the whole pass, then queried per radio.
    _radio_index = RadioDeviceIndex(hass)

    # ESPHome config entry IDs
    esphome_entry_ids: set[str] = set()
    for ent in hass.config_entries.async_entries():
        if ent.domain == "esphome":
            esphome_entry_ids.add(ent.entry_id)

    results: list[dict[str, Any]] = []
    for radio in radios:
        src = radio.get("source", "")
        rname = radio.get("name", "")

        entry: dict[str, Any] = {
            "source": src,
            "radio_name": rname,
            "connectable": radio.get("connectable"),
            "scanning": radio.get("scanning"),
            # "active" / "passive" / "auto" / None. Whether the radio TRANSMITS
            # (sends SCAN_REQ), which is a different fact from `connectable`
            # (can open GATT connections) and from `scanning` (is running).
            "scan_mode": radio.get("scan_mode"),
            "requested_scan_mode": radio.get("requested_scan_mode"),
            "last_heard_s": radio.get("last_heard_s"),
        }

        # ── Match to HA device ──────────────────────────────────────────
        dev = None
        dev_id = radio.get("device_id")
        if dev_id:
            dev = dr.async_get(dev_id)
        if not dev:
            # Whole-name match, and no device at all rather than the wrong one
            # when two names collide (issue #65).
            dev = _radio_index.resolve(src, rname).device

        if dev:
            # Extract MACs from connections
            macs: list[dict[str, str]] = []
            for ctype, cid in (dev.connections or set()):
                macs.append({"type": str(ctype), "address": str(cid).upper()})

            # Extract identifiers
            idents: list[dict[str, str]] = []
            is_esphome = False
            for domain, ident in (dev.identifiers or set()):
                idents.append({"domain": str(domain), "id": str(ident)})
                if domain == "esphome":
                    is_esphome = True

            # ESPHome config entry info
            esphome_entries: list[str] = []
            for ce_id in ha_device_config_entries(dev):
                if ce_id in esphome_entry_ids:
                    ce = hass.config_entries.async_get_entry(ce_id)
                    if ce:
                        esphome_entries.append(ce.title)

            # HA area assignment (a scanner device with none: its via device's)
            _area_id = _radio_index.area_id_of(dev)
            ha_area = area_id_to_name.get(_area_id, "") if _area_id else ""
            ha_floor = area_id_to_floor.get(_area_id, "") if _area_id else ""

            entry["device"] = {
                "id": dev.id,
                "name": dev.name,
                "name_by_user": dev.name_by_user,
                "manufacturer": dev.manufacturer,
                "model": dev.model,
                "sw_version": dev.sw_version,
                "hw_version": dev.hw_version,
                "is_esphome": is_esphome,
                "esphome_names": esphome_entries,
                "identifiers": idents,
                "macs": macs,
                "ha_area": ha_area,
                "ha_floor": ha_floor,
            }
        else:
            entry["device"] = None

        # ── Fabric scanner info ─────────────────────────────────────────
        fabric = fabric_scanners.get(src)
        if fabric and isinstance(fabric, dict):
            entry["fabric"] = {
                "room": fabric.get("room"),
                "floor_id": fabric.get("floor_id"),
                "source_type": fabric.get("source_type"),
            }
        else:
            entry["fabric"] = None

        # Fabric metre position
        pos = fabric_positions.get(src)
        if pos and isinstance(pos, dict):
            entry["position_m"] = {
                "x_m": pos.get("x_m"),
                "y_m": pos.get("y_m"),
                "z_m": pos.get("z_m"),
                "floor_id": pos.get("floor_id"),
            }
        else:
            entry["position_m"] = None

        # ── Mismatch detection ──────────────────────────────────────────
        mismatches: list[str] = []
        if entry["device"] and entry["fabric"]:
            ha_area = entry["device"]["ha_area"]
            fabric_room = entry["fabric"]["room"]
            if ha_area and fabric_room and ha_area != fabric_room:
                mismatches.append(f"Room: HA={ha_area} vs fabric={fabric_room}")
            ha_fl = entry["device"]["ha_floor"]
            fab_fl = entry["fabric"]["floor_id"]
            if ha_fl and fab_fl and ha_fl != fab_fl:
                mismatches.append(f"Floor: HA={ha_fl} vs fabric={fab_fl}")
        if not entry["device"]:
            mismatches.append("No matching HA device found")
        if not entry["fabric"]:
            mismatches.append("Not in fabric scanner list")
        entry["mismatches"] = mismatches
        entry["ok"] = len(mismatches) == 0

        results.append(entry)

    # Sort: mismatches first, then by source
    results.sort(key=lambda r: (r["ok"], r["source"]))

    connection.send_result(msg["id"], {
        "total_radios": len(radios),
        "total_mismatches": sum(1 for r in results if not r["ok"]),
        "radios": results,
    })
