# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The engine's commands of Forensics (PadSpan Pro): who was present in a time window, the recorder's counts, and the
clear of the recorded sessions.

The Forensics store, the object store and the object history are the engine's, so each handler here is the body of the
legacy websocket handler of the same command (commands.py). The legacy file of the same name keeps each command's
schema and its access rule, and forwards the command to the engine. It also keeps the commands of the licence, which
stay with the bridge.
"""

from __future__ import annotations

import logging
from typing import Any

from .command_registry import command, field_of
from .const import DATA_FORENSICS, DATA_OBJECT_HISTORY, DATA_OBJECTS, DATA_SETTINGS, DOMAIN
from .context import Engine
from .device_detail import describe as _describe
from .forensics_store import retention_days
from .report import bump as _bump

_LOGGER = logging.getLogger(__name__)


@command("padspan_ha/forensics_query")
async def forensics_query(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Return devices present (recorded) or possibly present (first/last-seen
    overlap) during [from_ts, to_ts] (epoch seconds).

    The answer is the presence history of the household's members by room. The bridge's handler takes this command
    from an administrator alone (the legacy file's access rule).
    """
    from_ts = float(field_of(msg, "from_ts", (int, float)))
    to_ts = float(field_of(msg, "to_ts", (int, float)))
    if to_ts < from_ts:
        from_ts, to_ts = to_ts, from_ts

    _dom = engine.data.get(DOMAIN, {})
    fs = _dom.get(DATA_FORENSICS)
    # The query is a sync scan over every stored session — run it off the
    # event loop (only the 60s tick otherwise touches the store's dict).
    recorded = (await engine.async_add_executor_job(fs.query, from_ts, to_ts, 500, list(fs.addrs.items()))
                if fs else [])
    stats = fs.stats() if fs else {}
    _bump(engine, "forensics_query")

    # Label + vendor enrichment from ObjectStore / object-history cache.
    # Rotating-MAC devices (private BLE / split iBeacon) are cached under
    # irk:/ibeacon: keys with the current MAC only in the entry's address /
    # all_addresses fields — build a reverse MAC index so the user's own
    # labelled phone doesn't show up as an anonymous MAC.
    obj_store = _dom.get(DATA_OBJECTS)
    _hist: dict = _dom.get(DATA_OBJECT_HISTORY) or {}
    _st = _dom.get(DATA_SETTINGS)
    _classify = bool(_st and _st.get("apple_auto_classify"))
    _mac_to_hist: dict[str, tuple[str, dict]] = {}
    for _k, _cached in list(_hist.items()):
        if not _k.startswith(("irk:", "ibeacon:")):
            continue
        _macs = [_cached.get("address")] + list(_cached.get("all_addresses") or [])
        for _m in _macs:
            _mu = str(_m or "").upper()
            if len(_mu) == 17:
                _mac_to_hist.setdefault(_mu, (_k, _cached))
    for r in recorded:
        addr = r["address"]
        if obj_store:
            label = obj_store.get_label(addr) or obj_store.get_label(f"ble:{addr}")
            if label:
                r["user_label"] = label
        h = _hist.get(f"ble:{addr}")
        hist_key = f"ble:{addr}"
        if h is None and addr in _mac_to_hist:
            hist_key, h = _mac_to_hist[addr]
        if h:
            for fld in ("company_name", "device_type", "user_label", "name"):
                if h.get(fld) and not r.get(fld):
                    r[fld] = h[fld]
            if obj_store and not r.get("user_label"):
                label = obj_store.get_label(h.get("canonical_id") or hist_key)
                if label:
                    r["user_label"] = label
        _d = _describe({**(h or {}), **r}, _classify)
        r["best_name"], r["what_it_is"] = _d["best_name"], _d["what_it_is"]

    # Fallback tier: cache entries whose [first_seen, last_seen] span overlaps
    # the window but have no recorded sessions.  A device seen before AND
    # after the window matches too — hence "possible", not "recorded".
    #
    # ONLY offered when the window reaches before recording began: for any
    # window the recorder already covers, span-overlap matches every device
    # currently alive (last_seen = now) and floods the results with the whole
    # neighbourhood (measured: 145 "possible" on a 1-minute window).
    oldest_rec = stats.get("oldest_ts")
    include_possible = oldest_rec is None or from_ts < float(oldest_rec)
    recorded_addrs = {r["address"] for r in recorded}
    possible = []
    for key, cached in list(_hist.items()) if include_possible else []:
        fs_ts = cached.get("_first_seen")
        ls_ts = cached.get("_last_seen_ts")
        if not isinstance(fs_ts, (int, float)) or not isinstance(ls_ts, (int, float)):
            continue
        if fs_ts > to_ts or ls_ts < from_ts:
            continue
        addr = (cached.get("address") or "").upper()
        if addr and addr in recorded_addrs:
            continue
        # Grouped entries (irk:/ibeacon:) carry their rotation history in
        # all_addresses — drop them too if any of those MACs was recorded.
        if any(str(a or "").upper() in recorded_addrs for a in (cached.get("all_addresses") or [])):
            continue
        _d = _describe(cached, _classify)
        possible.append({
            "key": key,
            "kind": cached.get("kind") or "",
            "address": addr,
            "best_name": _d["best_name"],
            "what_it_is": _d["what_it_is"],
            "name": cached.get("name") or "",
            "user_label": cached.get("user_label") or "",
            "company_name": cached.get("company_name") or "",
            "device_type": cached.get("device_type") or "",
            "first_seen": fs_ts,
            "last_seen": ls_ts,
        })
    # Collect ALL matches first, then sort by recency and truncate — an early
    # break would keep an arbitrary insertion-order subset of the cache.
    possible.sort(key=lambda p: p["last_seen"], reverse=True)
    del possible[500:]

    return {
        "recorded": recorded,
        "possible": possible,
        "possible_suppressed": not include_possible,
        "recording_oldest_ts": stats.get("oldest_ts"),
        "retention_days": retention_days(engine),
    }


@command("padspan_ha/forensics_stats")
async def forensics_stats(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Return recorder stats for the Settings UI."""
    fs = engine.data.get(DOMAIN, {}).get(DATA_FORENSICS)
    return fs.stats() if fs else {"addr_count": 0, "session_count": 0, "oldest_ts": None, "newest_ts": None}


@command("padspan_ha/forensics_clear")
async def forensics_clear(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Delete all recorded forensics sessions (irreversible)."""
    fs = engine.data.get(DOMAIN, {}).get(DATA_FORENSICS)
    removed = await fs.async_clear() if fs else 0
    _LOGGER.info("Forensics data cleared (%d addresses removed)", removed)
    return {"ok": True, "removed": removed}
