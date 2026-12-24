# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The state of each topic that the engine serves (CONVERSION_PLAN.md, section 6).

A topic replaces a legacy read that a screen repeats or keeps as its state.
`tools/conversion/tables/topics.json` names each topic with the legacy reads
that it replaces. A function here gives a topic's whole state as entities: an
object under its id for each thing that the legacy read listed. A stream
(streams.py) makes the snapshot and the deltas from that state.

A state holds nothing of one user. A signed link to a map's picture, which
the legacy read `maps_list` gave beside the maps, is for one user and one
session, so a client asks for it by a command.

NOT_YET names each topic of the table that no function serves yet. A test
holds the two lists to the table, so a topic cannot stay out of both.
"""
from __future__ import annotations

from typing import Any, Callable

from .const import DATA_CAPTURE, DATA_LOST_AND_FOUND, DATA_MAPS, DATA_MOVEMENT, DATA_SETTINGS, DOMAIN
from .context import Engine

Entities = dict[str, dict[str, Any]]


def _lost_and_found(engine: Engine, _role: str, _params: dict[str, Any]) -> Entities:
    """The last confirmed room of each device, with its time, under the device's key. The legacy read
    `lost_and_found_get` gave the same records as `records`."""
    store = engine.data.get(DOMAIN, {}).get(DATA_LOST_AND_FOUND)
    return dict(store.get_all()) if store is not None else {}


def _maps(engine: Engine, _role: str, _params: dict[str, Any]) -> Entities:
    """Each map under its id, as the legacy read `maps_list` gave it in `maps`."""
    store = engine.data.get(DOMAIN, {}).get(DATA_MAPS)
    if store is None:
        return {}
    return {str(entry["id"]): entry for entry in store.list_maps() if isinstance(entry, dict) and entry.get("id")}


# How many room changes the topic `movement` holds. The legacy Follow page asked for the last 60 of its device.
MOVEMENT_LIMIT = 60


def _movement(engine: Engine, _role: str, params: dict[str, Any]) -> Entities:
    """The last room changes of one device, which the parameter `device` names, as the legacy read
    `movement_history_get` gave them in `entries` for that device. A room change has no id of its own, so its
    entity's id is its time. Two changes of one device at one time get the ids `<time>` and `<time>#2`. With no
    device, the topic is empty: a list of each device's changes is a page that a client asks for by a command."""
    store = engine.data.get(DOMAIN, {}).get(DATA_MOVEMENT)
    device = str(params.get("device") or "")
    if store is None or not device:
        return {}
    found: Entities = {}
    for entry in store.get_history(device=device, limit=MOVEMENT_LIMIT):
        if not isinstance(entry, dict):
            continue
        key, number = str(entry.get("ts")), 1
        while key in found:
            number += 1
            key = f"{entry.get('ts')}#{number}"
        found[key] = entry
    return found


STATUS = "status"
SESSION = "session:"


def _capture(engine: Engine, _role: str, _params: dict[str, Any]) -> Entities:
    """The signal capture's state and its sessions. The entity `status` holds what the legacy read `capture_status`
    gave: the recorder's live state, and `enabled`, the setting that allows a capture. Each session of the legacy
    read `capture_list` is an entity under `session:<its id>`. A client orders the sessions by their start, `t0`."""
    held = engine.data.get(DOMAIN, {})
    store, settings = held.get(DATA_CAPTURE), held.get(DATA_SETTINGS)
    status = store.status() if store is not None else {
        "recording": False, "session_id": "", "frames": 0, "objects": 0, "bytes": 0, "sources": 0, "gt_room": "",
        "truncated": 0, "started_ts": 0, "ends_ts": 0}
    status["enabled"] = (getattr(settings, "data", None) or {}).get("rssi_capture_enabled") is True
    found: Entities = {STATUS: status}
    for session in (store.list_sessions() if store is not None else []):
        if session.get("id"):
            found[f"{SESSION}{session['id']}"] = session
    return found


TOPICS: dict[str, Callable[[Engine, str, dict[str, Any]], Entities]] = {
    "capture": _capture,
    "lost_and_found": _lost_and_found,
    "maps": _maps,
    "movement": _movement,
}
# Each topic that only an administrator may read, by the topic table. The bridge checks the rule before it sends a
# subscribe, and the engine checks it again, because a frame is no proof of the role.
ADMINISTRATOR_ONLY = ("capture",)
NOT_YET = ("status", "devices", "model", "calibration", "house3d", "settings", "guests", "occupancy", "setup")


def state(engine: Engine, topic: str, role: str, params: dict[str, Any] | None = None) -> Entities:
    """The whole state of a topic for one role. KeyError for a topic that no function serves, and PermissionError
    for a role that may not read the topic."""
    source = TOPICS[topic]
    if topic in ADMINISTRATOR_ONLY and role != "administrator":
        raise PermissionError(f"the topic {topic} is for an administrator")
    return source(engine, role, dict(params or {}))
