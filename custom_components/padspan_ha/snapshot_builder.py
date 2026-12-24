# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The live snapshot: one build of every object the system currently sees, cached for a short TTL and shared by every view. This is the largest single piece of PadSpan and it has its own file for that reason.

Split out of websocket.py; registration stays there.

The engine's file of the same name holds the build, and the bodies of the two commands `adverts_held` and
`objects_held`. Each of their handlers here keeps its schema, and forwards the command to the engine.
"""

from __future__ import annotations

import logging
import secrets
import time as _time
import asyncio
from collections import deque

import voluptuous as vol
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
from .engine_forward import forward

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
    _LF_PRUNED,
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
    _prune_lost_and_found_strangers,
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
    screen_copy,
    screen_snapshot_age_s,
    set_aside_receiver_beacons,
    slim_snapshot,
    snapshot_ttl_s,
)

_LOGGER = logging.getLogger(__name__)















































# ── Steps the build and the held answer (held_objects) both take ─────────────











































































@websocket_api.websocket_command({"type": "padspan_ha/adverts_held"})
@websocket_api.async_response
async def ws_adverts_held(hass: HomeAssistant, connection, msg) -> None:
    """The adverts a big crowd's live update leaves out (held_adverts), for a
    screen that lists adverts, when it opens (panel.js _mergeHeldAds)."""
    await forward(hass, connection, msg)


@websocket_api.websocket_command({"type": "padspan_ha/objects_held"})
@websocket_api.async_response
async def ws_objects_held(hass: HomeAssistant, connection, msg) -> None:
    """The strangers a big crowd's live update leaves out (held_objects), for
    the screens that list them, when opened (views/held_objects.js). With the
    seconds since their build (built_s_ago), for the panel to age them; the
    panel lists each key once, the live update's first."""
    await forward(hass, connection, msg)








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
    snap = await screen_copy(hass)
    from .perf_sampler import note_snapshot_request  # noqa: PLC0415
    note_snapshot_request(hass)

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
