# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The scanner (radio) commands of the engine's side: the engine's part of the legacy module `ws_radios.py`.

- scanner_offset_set: a receiver's RSSI calibration offset.
- radio_lost_set / radio_disabled_set: a receiver marked lost or disabled, so location math leaves it out.
- radio_reset: each record of one receiver cleared, in the settings, the maps, the calibration, the learning, the
  solver and the Bluetooth feed.

Each handler is the body of the legacy websocket handler of the same command (commands.py). The legacy file keeps
what the bridge needs: each command's schema and access rule. It also keeps `radio_area_set`, which writes an area
into Home Assistant's device registry, and `radio_audit`, which reads facts of Home Assistant that the engine's
views do not hold.
"""

from __future__ import annotations

import logging
from typing import Any

from . import clock as dt_util
from .bluetooth_live import get_bluetooth_live
from .commands import CommandError, command
from .const import DATA_ADAPTIVE, DATA_MAPS, DATA_SETTINGS, DOMAIN, NOT_LOADED_MESSAGE
from .context import Engine
from .ws_calibration import _get_cal_store

_LOGGER = logging.getLogger(__name__)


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
