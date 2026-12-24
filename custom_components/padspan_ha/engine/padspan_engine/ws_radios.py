# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The scanner (radio) commands of the engine's side: the engine's part of the legacy module `ws_radios.py`.

- scanner_offset_set: a receiver's RSSI calibration offset.
- radio_lost_set / radio_disabled_set: a receiver marked lost or disabled, so location math leaves it out.
- radio_reset: each record of one receiver cleared, in the settings, the maps, the calibration, the learning, the
  solver and the Bluetooth feed.

- radio_area_set: a receiver's device goes into an area of Home Assistant. The engine names the device and the area
  from its views, and it asks the bridge for the write to the device registry (the request `device_area_set`).
- radio_audit: each live receiver beside its device of Home Assistant and its place in the house model.

Each handler is the body of the legacy websocket handler of the same command (commands.py). The legacy file keeps
what the bridge needs: each command's schema and access rule.
"""

from __future__ import annotations

import logging
from typing import Any

from . import clock as dt_util
from .bluetooth_live import get_bluetooth_live
from .command_registry import CommandError, command
from .const import DATA_ADAPTIVE, DATA_MAPS, DATA_MODEL, DATA_SETTINGS, DOMAIN, NOT_LOADED_MESSAGE, refusal
from .context import Engine
from .ha_views import area_registry, device_registry
from .quiet_errors import note as _quiet_error
from .util import ha_device_config_entries
from .ws_calibration import _get_cal_store
from .ws_common import RadioDeviceIndex, _invalidate_snapshot_cache

_LOGGER = logging.getLogger(__name__)
AREA_REQUEST = "device_area_set"


@command("padspan_ha/scanner_offset_set")
async def scanner_offset_set(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Set (or clear) the RSSI calibration offset for a single Bluetooth scanner."""
    source = str(data.get("source", "")).strip()
    if not source:
        raise CommandError("invalid_source", "Pick a receiver first.")
    offset = max(-50.0, min(50.0, float(data.get("offset_db", 0.0))))
    st = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    if st:
        offsets: dict[str, float] = dict(st.data.get("scanner_offsets") or {})
        if offset == 0.0:
            offsets.pop(source, None)   # zero = no offset, clean up
        else:
            offsets[source] = round(offset, 1)
        await st.async_set(scanner_offsets=offsets)
    return {"source": source, "offset_db": offset}


@command("padspan_ha/radio_area_set")
async def radio_area_set(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Assign a BLE scanner to an HA area.  This is how PadSpan knows which
    room a scanner is in — the scanner's area becomes the "room" for objects
    it hears the loudest.  Pass area_name='' to clear the assignment.
    """
    dev_id = (data.get("device_id") or "").strip()
    source = (data.get("source") or "").strip()
    area_name = (data.get("area_name") or "").strip()

    # Resolve device_id from the source string if not provided directly.
    #
    # An area written to the wrong scanner is worse than an area not written at
    # all: it silently moves a room. So a name that collides with another
    # device's is reported back rather than guessed between (issue #65).
    ambiguous: list = []
    if not dev_id and source:
        try:
            match = RadioDeviceIndex(engine).resolve(source)
            if match.device is not None:
                dev_id = match.device.id
            ambiguous = match.candidates
        except Exception:
            _quiet_error("ws_radios:area_set_match")
            pass

    if not dev_id:
        if ambiguous:
            raise CommandError(
                "device_ambiguous",
                **refusal("This radio's name matches more than one HA device ({devices}). Rename them so none is "
                          "contained in another, then try again.", devices=", ".join(str(c) for c in ambiguous[:4])),
            )
        raise CommandError("device_not_found", "Home Assistant has no device for this receiver, so its room can't be set here: set its area in Home Assistant.")

    # Resolve area_id from area_name (blank → clear area assignment)
    area_id: str | None = None
    if area_name:
        try:
            ar_r = area_registry.async_get(engine)
            for a in ar_r.async_list_areas():
                if a.name.casefold() == area_name.casefold():
                    area_id = a.id
                    break
        except Exception:
            _quiet_error("ws_radios:area_set_areas")
            pass
        if not area_id:
            raise CommandError("area_not_found", **refusal("There's no area called {area} in Home Assistant.", area=area_name))

    # The write to Home Assistant's device registry is the bridge's act. A registry that refuses the device gives
    # its reason, which the legacy handler sent as `update_failed`.
    result = await engine.bridge.ask(AREA_REQUEST, {"device_id": dev_id, "area_id": area_id})
    if not result.ok:
        raise CommandError("update_failed", str(result.error)[:500])
    # The bridge sends the device registry again after the write. Until that message, the engine's view takes the
    # area that the bridge confirmed, so the next build gives the receiver its room.
    held = device_registry.async_get(engine).async_get(dev_id)
    if held is not None:
        held.area_id = area_id
    _invalidate_snapshot_cache(engine)
    return {"ok": True, "device_id": dev_id, "area_id": area_id, "area_name": area_name or None}


@command("padspan_ha/radio_lost_set")
async def radio_lost_set(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Mark or unmark a BLE radio as 'lost' (excluded from location math)."""
    source = str(data.get("source") or "").strip()
    lost = bool(data.get("lost", True))
    if not source:
        raise CommandError("invalid_source", "Pick a receiver first.")
    st = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    if not st:
        raise CommandError("no_settings", NOT_LOADED_MESSAGE)
    lost_radios = dict(st.data.get("lost_radios", {}))
    if lost:
        lost_radios[source] = {"marked_at": dt_util.utcnow().isoformat()}
    else:
        lost_radios.pop(source, None)
    await st.async_set(lost_radios=lost_radios)
    return {"ok": True, "source": source, "lost": lost}


@command("padspan_ha/radio_disabled_set")
async def radio_disabled_set(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Mark or unmark a BLE radio as 'disabled' (intentionally excluded from location math)."""
    source = str(data.get("source") or "").strip()
    disabled = bool(data.get("disabled", True))
    if not source:
        raise CommandError("invalid_source", "Pick a receiver first.")
    st = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    if not st:
        raise CommandError("no_settings", NOT_LOADED_MESSAGE)
    disabled_radios = dict(st.data.get("disabled_radios", {}))
    if disabled:
        disabled_radios[source] = {"marked_at": dt_util.utcnow().isoformat()}
    else:
        disabled_radios.pop(source, None)
    await st.async_set(disabled_radios=disabled_radios)
    return {"ok": True, "source": source, "disabled": disabled}


@command("padspan_ha/radio_reset")
async def radio_reset(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Nuclear reset for a single BLE scanner — clears ALL associated data.

    Used when a scanner is replaced or relocated.  Clears across 6 subsystems:
      1. Settings: RSSI offset, lost flag, disabled flag
      2. Maps: receiver pin placements on all maps
      3. Calibration: removes all scanner_readings entries + prunes empty points
      4. Adaptive: removes room fingerprint observations from this scanner
      5. Presence coordinator: clears Kalman/EMA smoothing state
      6. Bluetooth live: clears advertisement cache entries from this scanner
    """
    source = str(data.get("source") or "").strip()
    if not source:
        raise CommandError("invalid_source", "Pick a receiver first.")

    summary: dict = {}

    # 1. Settings — pop from scanner_offsets, lost_radios, disabled_radios
    st = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    if st:
        offsets = dict(st.data.get("scanner_offsets") or {})
        lost = dict(st.data.get("lost_radios") or {})
        disabled = dict(st.data.get("disabled_radios") or {})
        had_offset = source in offsets
        had_lost = source in lost
        had_disabled = source in disabled
        offsets.pop(source, None)
        lost.pop(source, None)
        disabled.pop(source, None)
        await st.async_set(
            scanner_offsets=offsets,
            lost_radios=lost,
            disabled_radios=disabled,
        )
        summary["settings"] = {
            "offset_cleared": had_offset,
            "lost_cleared": had_lost,
            "disabled_cleared": had_disabled,
        }

    # 2. Maps — remove receiver placements
    ms = engine.data.get(DOMAIN, {}).get(DATA_MAPS)
    if ms:
        receivers_removed = await ms.async_remove_receiver_by_source(source)
        summary["maps"] = {"receivers_removed": receivers_removed}

    # 3. Calibration — remove scanner readings + prune empty points
    try:
        cal = await _get_cal_store(engine)
        cal_result = await cal.async_remove_scanner(source)
        summary["calibration"] = cal_result
    except Exception as err:
        _LOGGER.warning("Radio reset: calibration cleanup failed: %s", err)

    # 4. Adaptive — remove room fingerprints
    ad = engine.data.get(DOMAIN, {}).get(DATA_ADAPTIVE)
    if ad:
        ad_removed = await ad.async_remove_scanner(source)
        summary["adaptive"] = {"room_pairs_removed": ad_removed}

    # 5. Presence coordinator — clear Kalman smoothing state
    # The presence coordinator: the config holder ('coordinator') has no
    # clear_scanner, so a Radio Reset never cleared the scanner's smoothing.
    coord = engine.data.get(DOMAIN, {}).get("presence_coordinator")
    if coord and hasattr(coord, "clear_scanner"):
        pc_cleared = coord.clear_scanner(source)
        summary["presence"] = {"devices_cleared": pc_cleared}

    # 6. Bluetooth live — clear advertisement cache
    bl = get_bluetooth_live(engine)
    if bl:
        bl_cleared = bl.clear_scanner(source)
        summary["bluetooth"] = {"addresses_cleared": bl_cleared}

    _LOGGER.info("Radio reset complete for source=%s: %s", source, summary)
    return {"ok": True, "source": source, "summary": summary}


def live_radios(engine: Engine) -> list[dict[str, Any]]:
    """The Bluetooth radios heard in the last five minutes: what counts as a live receiver (the audit here, and
    "Put my receivers in their rooms", ws_fabric.ws_receivers_to_rooms: one rule)."""
    from .bluetooth_live import get_bluetooth_live  # noqa: PLC0415
    bl = get_bluetooth_live(engine)
    return list(((bl.get_snapshot(max_ads=0, max_age_s=300) if bl else {}) or {}).get("radios") or [])


@command("padspan_ha/radio_audit")
async def radio_audit(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Cross-reference BLE radios with ESPHome devices and fabric scanners.

    For each active BLE radio, returns:
    - BLE source info (source, name, connectable, scanning, last_heard)
    - HA device info (name, manufacturer, model, sw_version, hw_version, MACs)
    - ESPHome identification (config entry, identifiers)
    - Area/floor assignment from HA vs fabric
    - Mismatch flags when HA and fabric disagree
    """
    dr = device_registry.async_get(engine)
    ar = area_registry.async_get(engine)

    # Area lookups
    area_id_to_name: dict[str, str] = {}
    area_id_to_floor: dict[str, str] = {}
    for a in ar.async_list_areas():
        area_id_to_name[a.id] = a.name
        fl = getattr(a, "floor_id", None)
        if fl:
            area_id_to_floor[a.id] = str(fl)

    # Get live BLE snapshot
    radios = live_radios(engine)

    # Fabric scanner mappings
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    fabric_scanners = (mdl.data.get("scanners") or {}) if mdl else {}
    fabric_positions = mdl.scanner_positions_m() if mdl else {}

    # Built once for the whole pass, then queried per radio.
    _radio_index = RadioDeviceIndex(engine)

    # ESPHome config entry IDs
    esphome_entry_ids: set[str] = set()
    for ent in engine.config_entries.async_entries():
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
                    ce = engine.config_entries.async_get_entry(ce_id)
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

    return {
        "total_radios": len(radios),
        "total_mismatches": sum(1 for r in results if not r["ok"]),
        "radios": results,
    }
