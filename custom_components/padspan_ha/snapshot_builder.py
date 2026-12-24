# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The live snapshot: one build of every object the system currently sees, cached for a short TTL and shared by every view. This is the largest single piece of PadSpan and it has its own file for that reason.

Split out of websocket.py; registration stays there.
"""

from __future__ import annotations

import logging
import secrets
import time as _time
import asyncio
from collections import deque

import voluptuous as vol
import time
from typing import Any
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import area_registry, device_registry, entity_registry
from homeassistant.util import dt as dt_util
from .const import (
    DOMAIN,
    DATA_SETTINGS,
    DATA_OBJECTS,
    DATA_OBJECT_HISTORY,
    OBJECT_HISTORY_STORE_KEY,
    DATA_BEACON_LAST_MACS,
    DATA_COORDINATOR,
    DATA_CALIBRATION,
    DATA_TRACEBACK,
    DATA_LOST_AND_FOUND,
    DATA_ESPRESENSE_MQTT,
    DATA_DEVICE_REGISTRY,
)
from .bluetooth_live import get_bluetooth_live
from .private_ble_resolver import PrivateBLEResolver, get_resolver as _get_ble_resolver
from .ingest_policy import Identity as _IngestIdentity, IngestPolicy
from .beacon_identity import (
    PERSIST_SPLIT_MIN,
    decide_split as _decide_beacon_split,
    durable_addresses as _durable_addresses,
    keeps_beside,
    memory_is_settled as _memory_is_settled,
    own_address,
    rotation_bridge_allowed,
    same_device_by_address,
    two_stay,
    update_address_memory as _update_address_memory,
)
from .shared_beacons import async_shared_beacons, async_tell_apart

from .ble_enrichment import apply_address_maker as _apply_address_maker, enrich_object as _enrich_ble_object
from .device_detail import (
    apply_detail as _apply_detail,
    broadcast_name as _broadcast_name,
    scrub_apple_hex as _scrub_apple_hex,
    takes_address as _takes_address,
)
from . import device_tables as _device_tables
from . import low_memory as _low_memory
from .espresense_mqtt import random_kind_id as _espresense_random_kind
from .merge_guard import MergeGuard
from .receiver_beacons import RECEIVER_BEACON_UUID, is_receiver_beacon_key, receiver_beacon_key
from .perf_sampler import record_duration
from .presence_rules import away_timeout_s, is_away, mark_departed
from .util import ha_device_config_entries, ha_devices
from .ws_common import (
    RadioDeviceIndex,
    radio_display,
    _ALL_ADDR_CAP,
    _DATA_SNAPSHOT_CACHE,
    _DATA_SNAPSHOT_CACHE_LOCK,
    _DEFAULT_IBEACON_UUIDS,
    _SNAPSHOT_CACHE_TTL_S,
    _XREF_ADDR_SAMPLE,
    _capped_mac_history,
    _get_settings,
    _invalidate_snapshot_cache,  # noqa: F401  re-exported: the cache is owned here
    _is_rpa_addr,
    _object_history_ttl_s,
)
from .quiet_errors import note as _quiet_error
# The engine's part of this module (the engine package's snapshot_builder.py). Each name stays importable from here,
# for this file's own code and for the bridge's other files.
from .engine.padspan_engine.snapshot_builder import (  # noqa: F401
    HOLD_STRANGERS_OVER,
    HOLD_STRANGERS_UNDER,
    SCALE_SNAPSHOT_TTL_S,
    SCREEN_SNAPSHOT_AGE_S,
    _AROUND_NOW_S,
    _DATA_ADS_TO_ENRICH,
    _EDDY_KEYS,
    _FINDMY,
    _FINDMY_STORE,
    _HELD,
    _HELD_ADS,
    _HELD_ADS_ANSWER,
    _HELD_ADS_LOCK,
    _HELD_ADS_LOG,
    _HELD_ANSWER,
    _HELD_ANSWER_LOCK,
    _HELD_ASK_EVERY_S,
    _HELD_LOG,
    _HELD_LOG_CAP,
    _HELD_LOG_S,
    _HISTORY_MEMOS,
    _HOLD_KINDS,
    _HOLD_ON,
    _LABEL_LINKS,
    _LABEL_LINKS_STORE,
    _MERGE_MEMO,
    _NRPA_LISTED_S,
    _NRPA_MEMO,
    _NRPA_PURGED,
    _NRPA_PURGE_DONE,
    _SETTLED_POLLS,
    _address_makers,
    _address_types,
    _advert_index,
    _apple_classes,
    _apple_on,
    _build_live_snapshot,
    _could_merge,
    _enrich_advertisements,
    _enrich_adverts,
    _findmy_bridge,
    _findmy_forget_in_history,
    _findmy_step,
    _finish_held,
    _for_screen,
    _held_adverts_answer,
    _held_answer_of,
    _held_device,
    _held_log,
    _held_row,
    _held_state,
    _history_strangers,
    _hold_adverts,
    _hold_next,
    _label_follow_step,
    _label_links,
    _label_links_save,
    _live_snapshot,
    _maker_mac,
    _may_merge_own,
    _named_or_followed,
    _non_resolvable_private,
    _object_store_label,
    _radio_says_for,
    _receiver_beacon_names,
    _reenrich_history,
    _registry_id,
    _registry_ids,
    _replayed,
    _scale_on,
    _screen_snapshot,
    _xref_of,
    async_load_object_history,
    cap_object_history,
    ensure_ads_enriched,
    evict_nrpa_strangers,
    forget_history_memos,
    held_adverts,
    held_for_report,
    held_objects,
    screen_snapshot_age_s,
    set_aside_receiver_beacons,
    slim_snapshot,
    snapshot_ttl_s,
)

_LOGGER = logging.getLogger(__name__)















































# ── Steps the build and the held answer (held_objects) both take ─────────────

















































_LF_PRUNED = "_lost_and_found_strangers_pruned"


def _prune_lost_and_found_strangers(hass: HomeAssistant, lf: Any, objects: list) -> None:
    """Once per start: drop the Lost & Found records of plain-MAC objects that
    nobody labelled, followed or registered — the strangers that versions
    before 0.38.106 recorded (lost_and_found_store.record). Every other key
    (iBeacon, IRK, a Find My identity, an entity) is kept, whatever it is.
    Waits until the label stores are loaded: without them a labelled tag
    would look like a stranger."""
    dom = hass.data.get(DOMAIN, {})
    dev_reg = dom.get(DATA_DEVICE_REGISTRY)
    obj_store = dom.get(DATA_OBJECTS)
    if dom.get(_LF_PRUNED) or dev_reg is None or obj_store is None:
        return
    dom[_LF_PRUNED] = True
    from .presence_coordinator import obj_is_identified  # noqa: PLC0415
    st = dom.get(DATA_SETTINGS)
    followed = {str(f).upper() for f in ((st.data if st else {}).get("followed_addrs") or [])}
    ident_now = {o.get("key") for o in objects if isinstance(o, dict) and obj_is_identified(o)}

    def keep(key: str, rec: dict[str, Any]) -> bool:
        if rec.get("identified"):
            return True     # recorded for someone's device (lost_and_found_store)
        mac = key[4:].upper() if key.startswith("ble:") else ""
        if len(mac) != 17 or mac.count(":") != 5:
            return True
        return bool(
            key in ident_now or mac in followed or key.upper() in followed
            or obj_store.get_label(mac)
            or dev_reg.get_label_by_key(key) or dev_reg.get_label_by_key(mac)
            or dev_reg.get(str(rec.get("padspan_id") or ""))
            or dev_reg.get(dev_reg.resolve(key) or "")
        )

    try:
        n = lf.prune(keep)
        if n:
            _LOGGER.info("Lost & Found: removed %d records of devices nobody tracks", n)
            from .telemetry import bump as _bump  # noqa: PLC0415
            _bump(hass, "lost_and_found_pruned", n)
    except Exception as err:
        _quiet_error("snapshot:lost_found_prune")
        _LOGGER.debug("Lost & Found stranger prune: %s", err)


























@websocket_api.websocket_command({"type": "padspan_ha/adverts_held"})
@websocket_api.async_response
async def ws_adverts_held(hass: HomeAssistant, connection, msg) -> None:
    """The adverts a big crowd's live update leaves out (held_adverts), for a
    screen that lists adverts, when it opens (panel.js _mergeHeldAds)."""
    await _live_snapshot(hass)
    connection.send_result(msg["id"], await _held_adverts_answer(hass, True))


@websocket_api.websocket_command({"type": "padspan_ha/objects_held"})
@websocket_api.async_response
async def ws_objects_held(hass: HomeAssistant, connection, msg) -> None:
    """The strangers a big crowd's live update leaves out (held_objects), for
    the screens that list them, when opened (views/held_objects.js). With the
    seconds since their build (built_s_ago), for the panel to age them; the
    panel lists each key once, the live update's first."""
    await _live_snapshot(hass)
    answer = await held_objects(hass, True)
    connection.send_result(msg["id"], {**answer, "built_s_ago": max(0.0, time.time() - (answer.get("now") or time.time()))})








@websocket_api.websocket_command({"type": "padspan_ha/live_snapshot", vol.Optional("slim"): bool})
@websocket_api.async_response
async def ws_live_snapshot(hass: HomeAssistant, connection, msg) -> None:
    """Return the full live snapshot to the panel, enriched with presence + calibration data.

    This is called every 5s by the panel's poll loop.  It:
      1. Builds the raw snapshot via _live_snapshot()
      2. Overlays smoothed k-NN positions from the presence coordinator
      3. Injects stale followed objects that are missing from BLE
      4. Attaches calibration status metadata for the Setup tab
    """
    snap = await _screen_snapshot(hass)
    ensure_ads_enriched(hass, snap)    # before the copies below, as when the build ran it
    from .perf_sampler import note_snapshot_request  # noqa: PLC0415
    note_snapshot_request(hass)

    # The snapshot is shared via the TTL cache — shallow-copy the envelope and
    # the object dicts before the overlays below so mutations never leak into
    # other callers (notably the presence coordinator's next poll).
    snap = dict(snap)
    try:
        _objs_env = dict(snap.get("objects") or {})
        _objs_env["list"] = [dict(_o) for _o in (_objs_env.get("list") or [])]
        snap["objects"] = _objs_env
    except Exception:
        _quiet_error("snapshot:ws_objects_envelope")
        pass
    # Guest tags (guest_tags.py): a lent tag's objects carry the guest.
    try:
        from .guest_tags import snapshot_overlay  # noqa: PLC0415
        snapshot_overlay(hass, snap["objects"]["list"])
    except Exception:  # noqa: BLE001
        _quiet_error("snapshot:ws_guest_overlay")
        pass

    # Overlay presence-coordinator smoothed data (x_frac, y_frac,
    # knn_confidence, room, room_confidence) so the UI can show
    # calibration-derived positions and stable room assignments.
    try:
        pc = hass.data.get(DOMAIN, {}).get("presence_coordinator")
        if pc and pc.data:
            # The pin fields too (issue #89): a pinned beacon's declared
            # position and its drift from the solve. The coordinator has
            # always set them; left off this list, Overview could not draw a
            # pinned beacon at its pin, and Calibration's matrix never got
            # its anchor rows.
            _MERGE_KEYS = ("x_m", "y_m", "floor_id", "knn_confidence",
                           "room", "room_confidence", "rssi_margin_confidence",
                           "outside", "_smoothed", "_stale", "room_unsure", "placed_by", "floor_split",
                           "_pinned", "anchor_true_x_m", "anchor_true_y_m",
                           "anchor_true_floor_id", "anchor_drift_m", "anchor_drift_severity")
            obj_list = (snap.get("objects") or {}).get("list") or []
            for obj in obj_list:
                key = obj.get("key", "")
                if not key:
                    continue
                smoothed = pc.data.get(key)
                if not smoothed:
                    continue
                for mk in _MERGE_KEYS:
                    val = smoothed.get(mk)
                    if val is not None:
                        obj[mk] = val
    except Exception as _overlay_err:
        _LOGGER.warning("Coordinator overlay failed — positioning data may be stale: %s", _overlay_err, exc_info=True)

    # ── `room` is PRESENT TENSE, once, here ──────────────────────────────────
    # An object keeps its last known room forever, which is deliberate: it is
    # how "last seen in the Garage" survives a dropout. But leaving that value
    # in `room` meant every surface that printed the field asserted the device
    # was THERE, and each one had to remember to check the age. They did not:
    # the same car showed as being in the Garage on five separate surfaces,
    # hours after it left, while its own entities correctly read not_home —
    # and each was fixed only when someone happened to spot it.
    #
    # So the snapshot answers it instead of asking every caller to. A departed
    # object has no current room; where it was last seen moves to `last_room`,
    # and `away` says so outright. Anything that reads `room` is now correct by
    # construction, including code not written yet.
    try:
        from .presence_coordinator import obj_is_identified  # noqa: PLC0415
        _away_s = away_timeout_s(hass)
        _lost_and_found = hass.data.get(DOMAIN, {}).get(DATA_LOST_AND_FOUND)
        _lf_st = hass.data.get(DOMAIN, {}).get(DATA_SETTINGS)
        _lf_followed = {str(f).upper() for f in ((_lf_st.data if _lf_st else {}).get("followed_addrs") or [])}
        if _lost_and_found:
            _prune_lost_and_found_strangers(hass, _lost_and_found,
                                            (snap.get("objects") or {}).get("list") or [])
        for _obj in mark_departed((snap.get("objects") or {}).get("list") or [], _away_s):
            # Persistent lost-and-found (gap #10, best-in-class
            # roadmap): the same one-time-per-transition moment
            # `last_room` is set is exactly when a confirmation is
            # worth persisting — the room is blank already, so this
            # does not re-fire every poll.
            _key = _obj.get("key") or ""
            if _lost_and_found and _key:
                await _lost_and_found.record(
                    _key, _obj["last_room"],
                    label=_obj.get("user_label") or _obj.get("name"),
                    padspan_id=_obj.get("padspan_id"),
                    seen_at=time.time() - float(_obj.get("age_s") or 0),
                    # Followed counts too: the Follow button needs
                    # no label, and the prune keeps followed devices.
                    identified=(obj_is_identified(_obj)
                                or str(_obj.get("address") or "").upper() in _lf_followed
                                or _key.upper() in _lf_followed),
                )
    except Exception as _away_err:
        _LOGGER.warning("Away marking failed: %s", _away_err, exc_info=True)

    # ── Hold the room through a short signal gap (hold_last_room_s) ─────────
    # Display only, OFF by default (0). A device back from a short gap has
    # its room cleared until the vote confirms one again; with the setting on,
    # the room it had before the gap is shown meanwhile, marked room_held.
    # The vote, smoothing, gate and re-entry reset are untouched.
    try:
        _hold_st = hass.data.get(DOMAIN, {}).get(DATA_SETTINGS)
        _hold_s = float(((_hold_st.data if _hold_st else {}).get("hold_last_room_s") or 0.0))
        _hold_pc = hass.data.get(DOMAIN, {}).get("presence_coordinator")
        if _hold_s > 0 and _hold_pc is not None and hasattr(_hold_pc, "held_room"):
            # Counted once per hold (opt-in report: room_hold_used), not per snapshot.
            _was = hass.data.setdefault(DOMAIN, {}).setdefault("_room_held_keys", set())
            _now: set = set()
            for _obj in (snap.get("objects") or {}).get("list") or []:
                if _obj.get("room") or _obj.get("away"):
                    continue
                _held = _hold_pc.held_room(_obj.get("key") or "", _hold_s)
                if _held:
                    _obj["room"] = _held
                    _obj["room_held"] = True
                    _now.add(_obj.get("key") or "")
            if _now - _was:
                from .telemetry import bump as _bump  # noqa: PLC0415
                _bump(hass, "room_hold_used", len(_now - _was))
            hass.data[DOMAIN]["_room_held_keys"] = _now
    except Exception as _hold_err:
        _LOGGER.warning("Room hold failed: %s", _hold_err, exc_info=True)

    # A name following a rotating address (label_follow.py): the screen's copy
    # alone, after everything above that writes (Lost & Found, the room hold).
    # The presence poll, Follow's alerts and the stores never see this.
    try:
        _ll = hass.data.get(DOMAIN, {}).get(_LABEL_LINKS)
        if _ll is not None and _ll.shows_anything():
            from .label_follow import overlay as _ll_overlay  # noqa: PLC0415
            snap["objects"]["list"] = _ll_overlay(snap["objects"]["list"], _ll)
    except Exception as _ll_err:  # noqa: BLE001 — the rows as they were
        _quiet_error("snapshot:ws_label_links")
        _LOGGER.debug("Name links not shown: %s", _ll_err)

    # Rebuild room_tag_map from overlaid objects so the map matches the
    # presence coordinator's smoothed room assignments (spatial centroid).
    # Without this, the map uses pre-overlay raw RSSI rooms while the
    # object list uses post-overlay smoothed rooms → mismatch.
    # A room lists who is IN it. An object keeps its last known room forever —
    # that is deliberate, it is how "last seen in the Garage" survives a
    # dropout — but occupancy is a present-tense question, so anything past the
    # away timeout is not an occupant. Without this filter a car that left an
    # hour ago stayed listed in the Garage beside devices seen 20 seconds ago.
    try:
        _away_s = away_timeout_s(hass)
        _rtm_fresh: dict[str, list[str]] = {}
        for _obj in (snap.get("objects") or {}).get("list") or []:
            _r = _obj.get("room")
            _eid = _obj.get("entity_id") or _obj.get("key") or ""
            if _r and _eid and not is_away(_obj, _away_s):
                _rtm_fresh.setdefault(_r, []).append(_eid)
        if _rtm_fresh:
            snap["room_tag_map_live"] = _rtm_fresh
            snap["room_tag_map"] = _rtm_fresh
    except Exception:
        _quiet_error("snapshot:ws_away")
        pass

    # Inject calibration status so the UI knows the state of the cal store
    try:
        _cal = hass.data.get(DOMAIN, {}).get(DATA_CALIBRATION)
        if _cal:
            _pts = _cal.data.get("points", [])
            from .calibration_store import is_owner_point  # noqa: PLC0415
            # PadSpan's own points (a pinned beacon's [auto], a robot run's [robot]) against the owner's.
            _auto = sum(1 for p in _pts if not is_owner_point(p.get("label")))
            _empty = sum(1 for p in _pts if not (p.get("scanner_readings") or []))
            _knn_active_count = 0
            _spatial_active_count = 0
            _pc3 = hass.data.get(DOMAIN, {}).get("presence_coordinator")
            if _pc3:
                _knn_active_count = len(getattr(_pc3, "_knn_position", {}))
                _spatial_active_count = len(getattr(_pc3, "_spatial_position", {}))
            # Collect all scanner source names used in calibration data
            _cal_sources = set()
            for _p in _pts:
                for _r in (_p.get("scanner_readings") or []):
                    if _r.get("source"):
                        _cal_sources.add(_r["source"])

            # Live k-NN diagnostic: pick up to 3 objects with EMA data from the
            # presence coordinator and test them against the calibration store
            _knn_diag = []
            _ema_sources = set()
            if _pc3:
                _ema_dict = getattr(_pc3, "_ema_rssi", {})
                for _ek, _ev in list(_ema_dict.items())[:5]:
                    _ema_sources.update(_ev.keys())
                    _shared = set(_ev.keys()) & _cal_sources
                    _result = _cal.knn_locate(dict(_ev)) if _shared else None
                    _knn_diag.append({
                        "key": _ek[:40],
                        "ema_scanners": len(_ev),
                        "ema_sources": sorted(list(_ev.keys()))[:5],
                        "shared_with_cal": len(_shared),
                        "knn_result": {
                            "confidence": _result.get("confidence") if _result else None,
                            "room": _result.get("nearest_room") if _result else None,
                            "map_id": (_result.get("map_id") or "")[:20] if _result else None,
                            "k_used": _result.get("k_used") if _result else None,
                            "shared_scanners": _result.get("shared_scanners") if _result else None,
                        } if _result else None,
                    })
            snap["calibration_status"] = {
                "total_points": len(_pts),
                "auto_points": _auto,
                "manual_points": len(_pts) - _auto,
                "empty_points": _empty,
                "maps": len({p.get("map_id") for p in _pts if p.get("map_id")}),
                "scanners": len({r.get("source") for p in _pts for r in (p.get("scanner_readings") or [])}),
                "knn_min_required": 5,
                "knn_active": len(_pts) >= 5,
                "knn_positioned_objects": _knn_active_count,
                "spatial_positioned_objects": _spatial_active_count,
                "store_initialized": True,
                "rf_trained": getattr(_cal, "rf_trained", False),
                # not_used (k-NN is the setting) | training | ready | not_trained
                "rf_state": getattr(_cal, "rf_state", "not_used"),
                "positioning_algorithm": (
                    (hass.data.get(DOMAIN, {}).get(DATA_SETTINGS).data.get("positioning_algorithm", "knn"))
                    if hass.data.get(DOMAIN, {}).get(DATA_SETTINGS) else "knn"
                ),
                "cal_sources": sorted(list(_cal_sources))[:20],
                "ema_sources": sorted(list(_ema_sources))[:20],
                "source_overlap": len(_cal_sources & _ema_sources),
                "knn_diag": _knn_diag,
            }
        else:
            snap["calibration_status"] = {
                "total_points": 0,
                "store_initialized": False,
                "knn_active": False,
                "knn_positioned_objects": 0,
                "spatial_positioned_objects": 0,
            }
    except Exception:
        _quiet_error("snapshot:ws_calibration_status")
        pass

    # (Traceback recorded here, from a panel's request — so nothing was
    # recorded while no PadSpan panel was open, and overnight playback was
    # empty. It records from the presence poll now, which always runs:
    # PresenceCoordinator._async_update_data.)

    # ── Expose suspend status ──────────────────────────────────────────────
    try:
        _pc_sus = hass.data.get(DOMAIN, {}).get("presence_coordinator")
        if _pc_sus:
            snap["suspended"] = _pc_sus.suspended
            if _pc_sus.suspended:
                import time as _time_mod
                if _pc_sus._suspend_permanent:
                    snap["suspend_remaining_s"] = 0  # permanent until unsuspended
                else:
                    _remaining = max(0, _pc_sus._suspend_until - _time_mod.monotonic())
                    snap["suspend_remaining_s"] = round(_remaining)
            # The panel's status dot (views/status_dot.js): positioning's last
            # update failed. Only then; a working house's snapshot is as before.
            if getattr(_pc_sus, "last_update_success", True) is False:
                snap["positioning_failed"] = True
    except Exception:
        _quiet_error("snapshot:ws_suspended")
        pass

    # A linked robot vacuum's spot (vacuum_import.py) — only while the user
    # has its link on; otherwise the snapshot has no such key at all.
    try:
        from .vacuum_import import live_position
        _vac = live_position(hass)
        if _vac:
            snap["vacuum"] = _vac
        # With two robots or more (robot_fleet.py), every robot's spot with its id and name; "vacuum" stays robot 1's
        # for older panels. One robot: no such key.
        from .robot_fleet import snapshot_vacuums
        _vacs = snapshot_vacuums(hass)
        if _vacs is not None:
            snap["vacuums"] = _vacs
    except Exception:
        _quiet_error("snapshot:ws_vacuum")
        pass

    # A receiver's own beacon belongs to its receiver: no page lists or maps it as a device to move, rename or label.
    try:
        set_aside_receiver_beacons(snap)
    except Exception:  # noqa: BLE001 — the full list goes instead
        _quiet_error("snapshot:ws_receiver_beacons")

    # Optimize for scale: the slim copy, only while the setting is on.
    if msg.get("slim") and _scale_on(hass):
        try:
            _st = hass.data.get(DOMAIN, {}).get(DATA_SETTINGS)
            _fol = {str(f).upper() for f in ((_st.data if _st else {}).get("followed_addrs") or []) if f}
            snap = slim_snapshot(snap, _fol)
            from .telemetry import bump  # noqa: PLC0415
            bump(hass, "snapshot_slim_sent")
        except Exception as err:  # noqa: BLE001 — the full one goes instead
            _quiet_error("snapshot:ws_slim")
            _LOGGER.debug("Slim snapshot not made: %s", err)
    connection.send_result(msg["id"], {"snapshot": snap})
