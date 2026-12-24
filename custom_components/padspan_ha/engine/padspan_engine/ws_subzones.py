# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The commands for sub-zones (subzones.py): the engine's part of the legacy module `ws_subzones.py`.

- subzones_list: any user, and it works while the feature is off. It reads;
  it never writes (an install with no sub-zones still has no file).
- subzone_add / subzone_update / subzone_remove / subzone_from_piece: admin
  only, refused while settings.subzones_enabled is off. A sub-zone's
  geometry is metres on its floor, the same shapes a room has (a polygon or
  a circle). Its room, when not given, is the fabric room its centre is in.
  Removing one also removes its two entities from HA's registry.
- subzone_from_piece: a sub-zone over a Live Aboard furniture piece's
  footprint (the bed, the couch), read from house3d_store; the piece itself
  is never written.

Each handler is the body of the legacy websocket handler of the same command (commands.py). The legacy file keeps
what the bridge needs: each command's schema and its access rule, and the names of a sub-zone's two entities.

The two entities are Home Assistant's, and the bridge makes them. So the removal of a sub-zone asks the bridge to
take them out of the entity registry, with the request `subzone_entities_remove` (contract/messages.py).
"""

from __future__ import annotations

import logging
from typing import Any

from .command_registry import CommandError, command, field_of
from .const import DATA_FABRIC, DOMAIN
from .context import Engine
from .quiet_errors import note as _quiet_error
from .subzones import ZoneError, async_get_store, centre_of, enabled, get_monitor, piece_footprint, room_at

_LOGGER = logging.getLogger(__name__)

OFF_CODE = "subzones_off"
OFF_MESSAGE = "Sub-zones are off. Turn them on in Manage → HA Entities → Entity Publishing Controls."


def _with_room(engine: Engine, zone: dict) -> dict:
    if str(zone.get("room") or "").strip():
        return zone
    fab = engine.data.get(DOMAIN, {}).get(DATA_FABRIC)
    try:
        from .subzones import normalise_zone  # noqa: PLC0415
        x, y = centre_of(normalise_zone("_", zone))
    except (ZoneError, KeyError, TypeError, ValueError, ZeroDivisionError):
        return zone            # the add itself says what is wrong
    return {**zone, "room": room_at(fab.rooms_flat() if fab else {}, str(zone.get("floor_id") or ""), x, y)}


def _payload(engine: Engine, store) -> dict:
    coord = engine.data.get(DOMAIN, {}).get("presence_coordinator")
    members = get_monitor(engine).current(engine, coord) if coord is not None else {}
    return {"enabled": enabled(engine),
            "zones": [{**z, "people": members.get(zid, [])} for zid, z in store.zones().items()]}


@command("padspan_ha/subzones_list")
async def subzones_list(engine: Engine, data: dict[str, Any]) -> dict:
    store = await async_get_store(engine)
    return _payload(engine, store)


def _own_sensor(engine: Engine, eid: str) -> bool:
    """One of PadSpan's own entities (a sub-zone's occupied sensor among them):
    a sub-zone fed by its own output would hold itself on."""
    from .ha_views import entity_registry as er  # noqa: PLC0415
    ent = er.async_get(engine).async_get(eid)
    return bool(ent is not None and getattr(ent, "platform", None) == DOMAIN)


async def _write(engine: Engine, zid: str | None, zone: dict) -> dict:
    if not enabled(engine):
        raise CommandError(OFF_CODE, OFF_MESSAGE)
    sensor = str(zone.get("sensor") or "").strip()
    if sensor and _own_sensor(engine, sensor):
        raise CommandError("invalid", "A sub-zone's presence sensor can't be one of PadSpan's own sensors.")
    store = await async_get_store(engine)
    try:
        z = await store.async_put(zid, _with_room(engine, zone))
    except ZoneError as err:
        raise CommandError("invalid", str(err)) from None
    return {"zone": z, **_payload(engine, store)}


@command("padspan_ha/subzone_add")
async def subzone_add(engine: Engine, data: dict[str, Any]) -> dict:
    return await _write(engine, None, field_of(data, "zone", dict))


@command("padspan_ha/subzone_update")
async def subzone_update(engine: Engine, data: dict[str, Any]) -> dict:
    """The whole sub-zone, changed fields merged over what is stored."""
    zone_id, zone = field_of(data, "zone_id"), field_of(data, "zone", dict)
    store = await async_get_store(engine)
    old = store.zones().get(zone_id)
    if old is None:
        raise CommandError("not_found", "That sub-zone isn't there any more.")
    new = {**old, **zone}
    if "points_m" in zone or "r_m" in zone or "type" in zone:
        # A new shape replaces the old one whole (a circle has no points).
        new = {k: v for k, v in {**old, "room": ""}.items()
               if k not in ("type", "points_m", "cx_m", "cy_m", "r_m")}
        new.update(zone)
    return await _write(engine, zone_id, new)


@command("padspan_ha/subzone_remove")
async def subzone_remove(engine: Engine, data: dict[str, Any]) -> dict:
    if not enabled(engine):
        raise CommandError(OFF_CODE, OFF_MESSAGE)
    store = await async_get_store(engine)
    zid = field_of(data, "zone_id")
    if not await store.async_remove(zid):
        raise CommandError("not_found", "That sub-zone isn't there any more.")
    # The legacy handler took the sub-zone's two entities out of Home Assistant's entity registry here. The registry
    # is the bridge's, so the bridge does that. The sub-zone is gone from the store in each case: when the bridge
    # gives no answer, the two entities stay in Home Assistant with no state, and the log and the count say so.
    gone = await engine.bridge.ask("subzone_entities_remove", {"zone_id": zid})
    if not gone.ok:
        _quiet_error("ws_subzones:entities_remove")
        _LOGGER.warning("PadSpan: the entities of the removed sub-zone %s stay in Home Assistant: %s", zid, str(gone.error)[:500])
    return {"removed": zid, **_payload(engine, store)}


@command("padspan_ha/subzone_from_piece")
async def subzone_from_piece(engine: Engine, data: dict[str, Any]) -> dict:
    if not enabled(engine):
        raise CommandError(OFF_CODE, OFF_MESSAGE)
    from .house3d_store import ReadFailed, async_file_exists  # noqa: PLC0415
    from .house3d_store import async_get_store as _house3d  # noqa: PLC0415
    piece_id = field_of(data, "piece_id")
    piece = None
    if await async_file_exists(engine):
        try:
            piece = ((await _house3d(engine)).data.get("pieces") or {}).get(piece_id)
        except ReadFailed:
            piece = None
    if not isinstance(piece, dict):
        raise CommandError("not_found", "That piece of furniture isn't there any more.")
    name = data.get("name") or piece.get("label") or str((piece.get("recipe") or {}).get("kind") or "Sub-zone")
    return await _write(engine, None, {
        "name": name, "floor_id": piece.get("floor_id"), "type": "poly",
        "points_m": piece_footprint(piece), "piece_id": piece_id})
