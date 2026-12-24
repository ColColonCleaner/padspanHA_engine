# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Follow Home Assistant area renames (2026-11-22).

PadSpan keys a room by its Home Assistant area's NAME. Renaming an area in
Home Assistant used to leave the room under the old name everywhere PadSpan
stores it, so it showed as "PadSpan only, not a Home Assistant area"
(views/rooms.js) and the new area as a room with nothing drawn.

Home Assistant's area_registry_updated event says only which area changed
(action, area_id), not its old name, so the names are kept here by area_id,
filled at setup and kept up to date by the same events. On a rename this
renames the room, once, in every store below that is loaded, each saved
once, after an automatic backup (ws_backup._auto_backup, slot "area_rename",
the last 3 kept), and logs one line saying what was renamed:

    fabric       floors[*].rooms[<room>] (the room's shape), beacon_positions_m[*].room
    model        room_meta[<room>], room_adjacency[<room>] and its neighbour lists, scanners[*].room
    maps         maps[*].room_bounds[<room>], maps[*].receivers[*].room
    calibration  points[*].room (and a room walk's "[walk] <room>" label); the forest retrains
    settings     room_tag_map[<room>] (and the coordinator's copy of it)
    alerts       Follow alerts' watch_rooms
    adaptive     room_fingerprints[<room>], transition_counts[<room>][<room>], lately's bounces and moves (the same)
    location     the daily location checks' counts by room (location_truth.py)

Not renamed (history, or a name kept only to show): see the list in
docs/manual/08-rooms-and-floors.md and the release note. The model's legacy
room_geometry_m copy is left alone on purpose: FabricStore's drift check
compares it with what it held, and the fabric is what rooms are read from.

A rename onto a name PadSpan already has as a room is not carried over (it
would merge two rooms): the log says so and nothing changes.

This module is the engine's part. The event is Home Assistant's, so the bridge listens for it and keeps the names by
area_id (the legacy file's listener). Each store above but one is the engine's, so the bridge sends each rename to the
engine with a command of its own, `padspan_ha/area_renamed`. No websocket handler has that name, so no client can send
it (tools/conversion/tables/commands-added.json).

The Follow alerts' settings hold addresses, so the bridge keeps them, and the engine holds each alert's rule
(alert_rules.py). The engine renames the room in its rules, and it asks the bridge to rename the room in the alert
settings with the request `alert_rooms_rename` (contract/messages.py). The bridge then sends the rules again. The
automatic backup is the engine's request to the bridge too (backups.py), and it names the alert settings' store while
the engine holds the rules.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from .command_registry import INVALID, CommandError, command, field_of
from .const import (
    ADAPTIVE_STORE_KEY, ALERTS_STORE_KEY, CALIBRATION_STORE_KEY, DATA_ADAPTIVE, DATA_ALERTS,
    DATA_CALIBRATION, DATA_FABRIC, DATA_LOCATION_TRUTH, DATA_MAPS, DATA_MODEL, DATA_SETTINGS, DOMAIN, FABRIC_STORE_KEY,
    LOCATION_TRUTH_STORE_KEY, MAPS_STORE_KEY, MODEL_STORE_KEY, SETTINGS_STORE_KEY,
)
from .context import Engine
from .quiet_errors import note as _quiet_error

_LOGGER = logging.getLogger(__name__)

RENAMED = "padspan_ha/area_renamed"    # the command that only the bridge sends
ALERTS_REQUEST = "alert_rooms_rename"  # the request to the bridge, which keeps the alert settings
_DATA_LOCK = "_area_rename_lock"
WALK_LABEL = "[walk] "                  # room_walk.LABEL_PREFIX + " "


# ── Each store's rename, on its data: how many places changed ────────────────

def _move_key(d: Any, old: str, new: str) -> int:
    if isinstance(d, dict) and old in d and new not in d:
        d[new] = d.pop(old)
        return 1
    return 0


def rename_in_fabric(data: dict, old: str, new: str) -> int:
    n = 0
    for floor in (data.get("floors") or {}).values():
        if isinstance(floor, dict):
            n += _move_key(floor.get("rooms"), old, new)
    for b in (data.get("beacon_positions_m") or {}).values():
        if isinstance(b, dict) and b.get("room") == old:
            b["room"] = new
            n += 1
    return n


def rename_in_model(data: dict, old: str, new: str) -> int:
    n = _move_key(data.get("room_meta"), old, new)
    adj = data.get("room_adjacency")
    n += _move_key(adj, old, new)
    for k, nbrs in (adj or {}).items():
        if isinstance(nbrs, list) and old in nbrs:
            adj[k] = [new if x == old else x for x in nbrs]
            n += 1
    for s in (data.get("scanners") or {}).values():
        if isinstance(s, dict) and s.get("room") == old:
            s["room"] = new
            n += 1
    return n


def rename_in_maps(data: dict, old: str, new: str) -> int:
    n = 0
    for m in data.get("maps") or []:
        if not isinstance(m, dict):
            continue
        n += _move_key(m.get("room_bounds"), old, new)
        for r in m.get("receivers") or []:
            if isinstance(r, dict) and r.get("room") == old:
                r["room"] = new
                n += 1
    return n


def rename_in_calibration(data: dict, old: str, new: str) -> int:
    n = 0
    for p in data.get("points") or []:
        if isinstance(p, dict) and p.get("room") == old:
            p["room"] = new
            if p.get("label") == WALK_LABEL + old:
                p["label"] = WALK_LABEL + new
            n += 1
    return n


def rename_in_room_tag_map(rtm: Any, old: str, new: str) -> int:
    return _move_key(rtm, old, new)


def rename_in_alerts(data: dict, old: str, new: str) -> int:
    n = 0
    for cfg in data.values():
        rooms = cfg.get("watch_rooms") if isinstance(cfg, dict) else None
        if isinstance(rooms, list) and old in rooms:
            cfg["watch_rooms"] = [new if r == old else r for r in rooms]
            n += 1
    return n


def rename_in_adaptive(data: dict, old: str, new: str) -> int:
    n = _move_key(data.get("room_fingerprints"), old, new)
    lately = data.get("lately") or {}
    for tc in (data.get("transition_counts"), lately.get("bounces"), lately.get("moves")):
        n += _move_key(tc, old, new)
        for row in (tc or {}).values():
            n += _move_key(row, old, new)
    return n


def rename_in_location_truth(data: dict, old: str, new: str) -> int:
    from .location_truth import rename_room  # noqa: PLC0415
    return rename_room(data.get("days") or {}, old, new)


def has_room(engine: Engine, name: str) -> bool:
    """Whether PadSpan already has a room by this name (its shape, its details
    or a plan's bounds)."""
    dom = engine.data.get(DOMAIN) or {}
    fab = getattr(dom.get(DATA_FABRIC), "data", None) or {}
    if any(name in ((f or {}).get("rooms") or {}) for f in (fab.get("floors") or {}).values() if isinstance(f, dict)):
        return True
    if name in ((getattr(dom.get(DATA_MODEL), "data", None) or {}).get("room_meta") or {}):
        return True
    maps = (getattr(dom.get(DATA_MAPS), "data", None) or {}).get("maps") or []
    return any(name in ((m or {}).get("room_bounds") or {}) for m in maps if isinstance(m, dict))


def uses_room(engine: Engine, name: str) -> bool:
    """has_room, or a calibration point or a Follow alert names it."""
    if has_room(engine, name):
        return True
    dom = engine.data.get(DOMAIN) or {}
    points = (getattr(dom.get(DATA_CALIBRATION), "data", None) or {}).get("points") or []
    if any(isinstance(p, dict) and p.get("room") == name for p in points):
        return True
    alerts = getattr(dom.get(DATA_ALERTS), "data", None) or {}
    return any(isinstance(c, dict) and name in (c.get("watch_rooms") or []) for c in alerts.values())


# ── The rename ───────────────────────────────────────────────────────────────

async def _rename_in_alert_settings(engine: Engine, old: str, new: str) -> None:
    """The bridge renames the room in the Follow alerts' settings, which it keeps (the request alert_rooms_rename).
    Its rule is rename_in_alerts. An answer that is not ok raises, as a store's save that failed raises. The bridge
    sends the rules again after the rename. Until that message, the engine's rules say the same."""
    answer = await engine.bridge.ask(ALERTS_REQUEST, {"old": old, "new": new})
    if not answer.ok:
        raise RuntimeError(f"the bridge did not rename the room {old} in the alert settings: {answer.error}")


async def async_rename_room(engine: Engine, old: str, new: str) -> dict[str, int] | None:
    """Rename room `old` to `new` in every loaded store. Returns what changed,
    by store ({} when PadSpan had nothing under `old`), or None when it was not
    done (the name is taken, or the backup could not be made)."""
    old, new = str(old or ""), str(new or "")
    if not old or not new or old == new:
        return {}
    dom = engine.data.setdefault(DOMAIN, {})
    async with dom.setdefault(_DATA_LOCK, asyncio.Lock()):
        plan = [  # (name, data key, store key, rename)
            ("fabric", DATA_FABRIC, FABRIC_STORE_KEY, rename_in_fabric),
            ("model", DATA_MODEL, MODEL_STORE_KEY, rename_in_model),
            ("maps", DATA_MAPS, MAPS_STORE_KEY, rename_in_maps),
            ("calibration", DATA_CALIBRATION, CALIBRATION_STORE_KEY, rename_in_calibration),
            ("alerts", DATA_ALERTS, ALERTS_STORE_KEY, rename_in_alerts),
            ("adaptive", DATA_ADAPTIVE, ADAPTIVE_STORE_KEY, rename_in_adaptive),
            ("location", DATA_LOCATION_TRUTH, LOCATION_TRUTH_STORE_KEY, rename_in_location_truth),
        ]
        stores = [(name, dom.get(key), skey, fn) for name, key, skey, fn in plan
                  if isinstance(getattr(dom.get(key), "data", None), dict)]
        st = dom.get(DATA_SETTINGS)
        rtm = dict((getattr(st, "data", None) or {}).get("room_tag_map") or {})
        # Nothing under the old name (an area PadSpan never used): no backup, no save.
        if not uses_room(engine, old) and old not in rtm:
            return {}
        if has_room(engine, new):
            _LOGGER.warning("Home Assistant area %r was renamed to %r, but PadSpan already has a room called %r, "
                            "so the room was not renamed (that would merge two rooms).", old, new, new)
            return None
        from .backups import _auto_backup  # noqa: PLC0415
        keys = [skey for _, _, skey, _ in stores] + ([SETTINGS_STORE_KEY] if st is not None else [])
        backup = await _auto_backup(engine, f"Before renaming room {old} to {new} (Home Assistant area renamed)",
                                    keys, slot="area_rename", slot_keep=3)
        if not backup:
            _LOGGER.warning("Home Assistant area %r was renamed to %r; the safety backup could not be made, "
                            "so PadSpan's room was not renamed.", old, new)
            return None
        done: dict[str, int] = {}
        for name, store, _, fn in stores:
            n = fn(store.data, old, new)
            if n:
                if name == "alerts":
                    await _rename_in_alert_settings(engine, old, new)
                else:
                    await store.store.async_save(store.data)
                done[name] = n
        if old in rtm and st is not None:
            rename_in_room_tag_map(rtm, old, new)
            await st.async_set(room_tag_map=rtm)
            coord = dom.get("coordinator")
            if coord is not None and isinstance(getattr(coord, "room_tag_map", None), dict):
                rename_in_room_tag_map(coord.room_tag_map, old, new)
            done["settings"] = 1
    try:
        if done.get("calibration"):
            dom[DATA_CALIBRATION].rf_points_changed()
        if done.get("location"):
            dom[DATA_LOCATION_TRUTH].judge()
        from .ws_common import _invalidate_snapshot_cache  # noqa: PLC0415
        _invalidate_snapshot_cache(engine)
    except Exception:  # noqa: BLE001 — the rename itself is saved
        _quiet_error("area_rename:after")
    _LOGGER.info("Home Assistant area renamed: PadSpan room %r is now %r (%s; backup %s)", old, new,
                 ", ".join(f"{k} {v}" for k, v in done.items()), backup)
    return done


# ── The command that only the bridge sends ───────────────────────────────────

@command(RENAMED)
async def area_renamed(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """An area whose name changed in Home Assistant: its room takes the new name in each store. `done` is false when
    the room keeps its old name, because the new name is a room already or because no backup was made. `changed` holds
    the count of the places that changed, by store, and it is empty when PadSpan had nothing under the old name."""
    old, new = field_of(data, "old"), field_of(data, "new")
    if not old or not new:
        raise CommandError(INVALID, f"the command needs the area's old name and its new name, and got {old!r} and {new!r}")
    if old == new:
        raise CommandError(INVALID, f"the old name and the new name are one name, {old}")
    changed = await async_rename_room(engine, old, new)
    return {"done": changed is not None, "changed": changed or {}}
