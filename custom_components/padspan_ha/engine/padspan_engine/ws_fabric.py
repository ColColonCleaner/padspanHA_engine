# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The commands that write the metric fabric, part 1: the engine's part of the legacy module `ws_fabric.py`.

- fabric_scanner_remove / fabric_scanner_position_set: a receiver out of the
  fabric, or its place in metres. A move redraws each placed plan's pins from
  the metres (_redraw_plan_pins).
- fabric_light_position_set / fabric_light_height_set / fabric_light_remove:
  a light, a fan, a sensor or a lock placed in metres, its height alone, or
  its placement removed. Each is on the placement gate (licence.placement_tier).
  The looks are the lighting tier's, and the size and the angle also come with
  the add-on Advanced smart lighting.
- fabric_beacon_position_set / fabric_beacon_height_set / fabric_beacon_remove:
  a beacon pinned in metres, its height alone, or its pin removed. A receiver's
  own pin is locked against each of them. A removed pin takes its automatic
  calibration points with it, after a backup.
- fabric_room_add / fabric_room_remove: a room of PadSpan's own, or a room out
  of the fabric with its outline, its metadata and its links.
- fabric_sync_mode_set: the rooms from Home Assistant's areas ("auto"), or
  PadSpan's own rooms alone ("manual").

Each handler is the body of the legacy websocket handler of the same command (commands.py). The legacy file keeps
what the bridge needs: each command's schema and its access rule. It also keeps the other commands of the fabric,
which a later step moves.
"""
from __future__ import annotations

import logging
import math
from typing import Any

from .backups import _auto_backup
from .command_registry import CommandError, command, field_of
from .const import (CALIBRATION_STORE_KEY, DATA_CALIBRATION, DATA_MAPS, DATA_MODEL, DEFAULT_FLOOR_ID, DOMAIN,
                    NOT_LOADED_MESSAGE)
from .context import Engine
from .licence import hass_addon_allowed, hass_tier_at_least, placement_tier
from .model_store import KEEP_HEIGHT
from .quiet_errors import note as _quiet_error
from .report import bump as _bump
from .ws_common import POSITION_MAX_M, _invalidate_snapshot_cache

_LOGGER = logging.getLogger(__name__)


# A refusal that names a product the user cannot find is a dead end. Both
# light-placement gates say the same thing, once, and it points at the two
# places that can resolve it: the licence card, and the page that sells a key.
# PadSpan Pro alone: Bright Pro is no longer sold (the owner, 2026-12-05).
_PRO_REQUIRED_MSG = (
    "Light placement needs PadSpan Pro. "
    "Enter a key in Settings \u2192 Features \u2192 PadSpan licence, "
    "or get one at https://padspan.traks.ca/#pro"
)


_HEIGHT_MSG = "z_m must be a height in metres, or null to go back to the default"


_HEIGHTS_MAX = 2000


def _height_ok(v: Any) -> bool:
    return v is None or (isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
                         and abs(v) <= POSITION_MAX_M)


def _heights_of(msg: dict, id_key: str) -> dict[str, Any] | str:
    """{id: z_m or None} from {<id_key>, z_m} or from {heights}; else why not."""
    one, many = id_key in msg, "heights" in msg
    if one == many:
        return f"give either {id_key} with z_m, or heights"
    if one:
        key = (msg.get(id_key) or "").strip()
        if not key or "z_m" not in msg:
            return f"{id_key} and z_m (a height, or null) are both needed"
        out = {key: msg["z_m"]}
    else:
        if "z_m" in msg:
            return "with heights, each height goes in it: no z_m beside it"
        out = {str(k).strip(): v for k, v in (msg.get("heights") or {}).items()}
        if not out or "" in out or len(out) > _HEIGHTS_MAX:
            return f"heights holds 1 to {_HEIGHTS_MAX} ids, each with a height or null"
    if not all(_height_ok(v) for v in out.values()):
        return _HEIGHT_MSG
    return out


@command("padspan_ha/fabric_scanner_remove")
async def fabric_scanner_remove(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Remove a scanner from the positioning fabric."""
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if not mdl:
        raise CommandError("no_model", NOT_LOADED_MESSAGE)
    source = (msg.get("source") or "").strip()
    if not source:
        raise CommandError("invalid", "Pick a receiver first.")
    await mdl.async_remove_scanner(source)
    return {"ok": True}


@command("padspan_ha/fabric_light_position_set")
async def fabric_light_position_set(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Place a light in real-world metres. No photo involved.

    PadSpan Pro editing. The gate used to sit on the per-photo light list in
    maps_update, which the UI stopped writing when lights moved to metres —
    so the licence guarded a path nothing used while the live one was open.
    """
    if not hass_tier_at_least(engine, placement_tier()):
        raise CommandError("pro_required", _PRO_REQUIRED_MSG)
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if not mdl:
        raise CommandError("no_model", NOT_LOADED_MESSAGE)
    eid = (msg.get("entity_id") or "").strip()
    # Fans, motion sensors, temperature sensors and (gap #8, best-in-class
    # roadmap) locks are placed on the lights map exactly like a light —
    # same store, same metres, same drag. The binary_sensor/sensor gates are
    # by domain only; the frontend admits motion-class and temperature-class
    # sensors alone, and a stray placement of another class is harmless (an
    # unlit marker). lock.* needs no such gate — every lock entity is
    # relevant, there is no sub-class to exclude.
    if not (eid.startswith("light.") or eid.startswith("fan.") or eid.startswith("binary_sensor.")
            or eid.startswith("sensor.") or eid.startswith("lock.")):
        raise CommandError("invalid", "Pick a light, fan, motion sensor, temperature, humidity or air-quality sensor, or lock.")
    if not _height_ok(msg.get("z_m")):
        raise CommandError("invalid", _HEIGHT_MSG)
    # Its looks (colour, fixture shape, size, rotation, margin, label) are the
    # lighting tier's. Below it, where placement alone has moved down the
    # ladder (licence.placement_tier), a placement moves the device and keeps
    # whatever looks its record already has: none are set, none are lost.
    old = mdl.light_positions_m().get(eid) or {}
    looks = msg if hass_tier_at_least(engine, "bright") else old
    # Its size and angle (and a perimeter light's margin) come with its fixture shape: Advanced smart lighting's too
    # (the owner, 2026-11-26: "Yes, with the shapes").
    sized = msg if looks is msg or hass_addon_allowed(engine, "lighting") else old
    await mdl.async_set_light_position_m(
        eid, float(field_of(msg, "x_m", (int, float))), float(field_of(msg, "y_m", (int, float))),
        (msg.get("floor_id") or "").strip() or DEFAULT_FLOOR_ID,
        color=(looks.get("color") or "").strip(),
        shape=(looks.get("shape") or "").strip(),
        rotation=float(sized.get("rotation") or 0.0),
        width_cm=sized.get("width_cm"),
        height_cm=sized.get("height_cm"),
        margin_cm=sized.get("margin_cm"),
        label=(looks.get("label") or "").strip(),
        z_m=msg["z_m"] if "z_m" in msg else KEEP_HEIGHT,
    )
    _bump(engine, "light_placed")
    return {"ok": True, "entity_id": eid}


@command("padspan_ha/fabric_light_height_set")
async def fabric_light_height_set(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Set only the height of a placed device (any placement record: a
    light, a fan, a sensor, a lock), x/y untouched: {entity_id, z_m} or
    {heights: {entity_id: z_m}}, a z_m of null clearing it (back to the
    default for its kind). The same gate as placing a light, and the same
    fabric write path, so the history sees it like a placement. All or
    nothing: a device with no placement record refuses the lot."""
    if not hass_tier_at_least(engine, placement_tier()):
        raise CommandError("pro_required", _PRO_REQUIRED_MSG)
    heights = _heights_of(msg, "entity_id")
    if isinstance(heights, str):
        raise CommandError("invalid", heights)
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if not mdl:
        raise CommandError("no_model", NOT_LOADED_MESSAGE)
    missing = await mdl.async_set_light_heights(heights)
    if missing:
        more = f" (and {len(missing) - 1} more)" if len(missing) > 1 else ""
        raise CommandError("not_found",
                           f"{missing[0]}{more} is not placed on the map, so there is no place "
                           "to keep its height. Nothing was changed.")
    stored = mdl.light_positions_m()
    return {"ok": True, "heights": {
        eid: (stored.get(eid) or {}).get("z_m") for eid in heights}}


@command("padspan_ha/fabric_light_remove")
async def fabric_light_remove(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Un-place a light (it returns to automatic room clustering). Bright-tier editing."""
    if not hass_tier_at_least(engine, placement_tier()):
        raise CommandError("pro_required", _PRO_REQUIRED_MSG)
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if not mdl:
        raise CommandError("no_model", NOT_LOADED_MESSAGE)
    eid = (msg.get("entity_id") or "").strip()
    if not eid:
        raise CommandError("invalid", "Pick a Home Assistant entity first.")
    await mdl.async_remove_light_position_m(eid)
    _bump(engine, "light_removed")
    return {"ok": True, "entity_id": eid}


_RECEIVER_LOCKED = "This beacon is a receiver's own, pinned at its receiver. Move the receiver instead. Nothing was changed."


def _receiver_locked(mdl, keys) -> str | None:
    """The first of these keys whose stored pin PadSpan keeps at a receiver (receiver_beacons.is_receiver_pin), or
    None. Such a pin follows its receiver alone (model_store.async_sync_receiver_beacon_pins), so no edit reaches it."""
    from .receiver_beacons import is_receiver_pin  # noqa: PLC0415
    stored = mdl.beacon_positions_m() or {}
    return next((str(k) for k in keys if is_receiver_pin(stored.get(str(k)))), None)


@command("padspan_ha/fabric_beacon_position_set")
async def fabric_beacon_position_set(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Pin a beacon in real-world metres. No photo involved."""
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if not mdl:
        raise CommandError("no_model", NOT_LOADED_MESSAGE)
    key = (msg.get("key") or "").strip()
    if not key:
        raise CommandError("invalid", "Pick a beacon first.")
    if not _height_ok(msg.get("z_m")):
        raise CommandError("invalid", _HEIGHT_MSG)
    from .receiver_beacons import RECEIVER_PIN_KIND  # noqa: PLC0415
    if _receiver_locked(mdl, [key]) or (msg.get("kind") or "").strip() == RECEIVER_PIN_KIND:
        raise CommandError("locked", _RECEIVER_LOCKED)
    fl = (msg.get("floor_id") or "").strip() or DEFAULT_FLOOR_ID
    x_m, y_m = float(field_of(msg, "x_m", (int, float))), float(field_of(msg, "y_m", (int, float)))
    room = (msg.get("room") or "").strip() or mdl.beacon_room_from_geometry(x_m, y_m, fl)
    await mdl.async_set_beacon_position_m(
        key, x_m, y_m, fl,
        room=room, kind=(msg.get("kind") or "").strip(),
        label=(msg.get("label") or "").strip(),
        z_m=msg["z_m"] if "z_m" in msg else KEEP_HEIGHT,
    )
    return {"ok": True, "key": key, "room": room}


@command("padspan_ha/fabric_beacon_height_set")
async def fabric_beacon_height_set(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """fabric_light_height_set for a fixed beacon (by its key), on the same
    gate as pinning one: only its height; x, y and room stay."""
    heights = _heights_of(msg, "key")
    if isinstance(heights, str):
        raise CommandError("invalid", heights)
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if not mdl:
        raise CommandError("no_model", NOT_LOADED_MESSAGE)
    if _receiver_locked(mdl, heights):
        raise CommandError("locked", _RECEIVER_LOCKED)
    missing = await mdl.async_set_beacon_heights(heights)
    if missing:
        raise CommandError("not_found",
                           f"Beacon {missing[0]} is not pinned on the map. Nothing was changed.")
    stored = mdl.beacon_positions_m()
    return {"ok": True, "heights": {
        k: (stored.get(k) or {}).get("z_m") for k in heights}}


@command("padspan_ha/fabric_beacon_remove")
async def fabric_beacon_remove(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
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
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if not mdl:
        raise CommandError("no_model", NOT_LOADED_MESSAGE)
    key = (msg.get("key") or "").strip()
    if not key:
        raise CommandError("invalid", "Pick a beacon first.")
    if _receiver_locked(mdl, [key]):
        raise CommandError("locked", _RECEIVER_LOCKED)
    was_pinned = key in (mdl.beacon_positions_m() or {})
    await mdl.async_remove_beacon_position_m(key)
    removed = 0
    cal = engine.data.get(DOMAIN, {}).get(DATA_CALIBRATION)
    try:
        # Its points under its own key, and any from when it was one object with others (shared_beacons.moved_keys).
        from .shared_beacons import async_shared_beacons, moved_keys  # noqa: PLC0415
        await async_shared_beacons(engine)
        its = {key, *(old for old, new in moved_keys(engine).items() if new == key)}
        if was_pinned and cal is not None and its & set(cal.unpinned_auto(mdl.beacon_positions_m() or {})) \
                and await _auto_backup(engine, "Before an unpinned beacon's automatic points were removed", [CALIBRATION_STORE_KEY]):
            removed = await cal.async_remove_auto(its)
            _bump(engine, "unpin_auto_removed")
    except Exception:  # noqa: BLE001 - the pin is gone; its points stay, and Calibration's Model tab offers them
        _quiet_error("ws_fabric:unpin_auto")
    return {"ok": True, "auto_removed": removed}


@command("padspan_ha/fabric_room_add")
async def fabric_room_add(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Add a PadSpan-native room (no HA area needed)."""
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if not mdl:
        raise CommandError("no_model", NOT_LOADED_MESSAGE)
    room = (msg.get("room") or "").strip()
    if not room:
        raise CommandError("invalid", "Pick a room first.")
    floor_id = (msg.get("floor_id") or "").strip() or DEFAULT_FLOOR_ID
    # Three separate writes, not one: async_ensure_rooms only guarantees the
    # room EXISTS in room_meta (it defaults floor_id to DEFAULT_FLOOR_ID and
    # is shared with callers that never want to move an existing room), so a
    # caller asking for a specific floor has to move it explicitly afterward
    # — and only if the room already has a room_meta entry to move (it always
    # will, straight out of async_ensure_rooms, but the guard costs nothing).
    # The adjacency entry is seeded separately because a brand-new room with
    # no neighbours yet still needs a `[]` list to exist, or later adjacency
    # reads/writes that assume every known room has an entry would KeyError.
    await mdl.async_ensure_rooms([room])
    # Update floor_id if provided
    rm = mdl.data.get("room_meta", {})
    if room in rm:
        rm[room]["floor_id"] = floor_id
        await mdl.store.async_save(mdl.data)
    # Also init adjacency entry if not present
    adj = mdl.data.setdefault("room_adjacency", {})
    if room not in adj:
        adj[room] = []
        await mdl.store.async_save(mdl.data)
    _bump(engine, "room_committed")
    return {"ok": True, "room": room, "floor_id": floor_id}


@command("padspan_ha/fabric_room_remove")
async def fabric_room_remove(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Remove a room from the fabric: geometry, metadata, adjacency, scanners.

    This used to edit mdl.data directly — room_meta, adjacency and the scanner
    map — and never touched room_geometry_m, which had since moved to the
    FabricStore. The room's SHAPE therefore survived every delete, so it kept
    drawing on the map and kept being a room the positioning pipeline could
    choose. The store owns the write now, in one call, so there is no longer a
    place for a fourth copy to be forgotten.
    """
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if not mdl:
        raise CommandError("no_model", NOT_LOADED_MESSAGE)
    room = (msg.get("room") or "").strip()
    if not room:
        raise CommandError("invalid", "Pick a room first.")
    res = await mdl.async_remove_room(room)
    if not res.get("ok"):
        raise CommandError("invalid", res.get("error") or "remove failed")
    _invalidate_snapshot_cache(engine)
    _LOGGER.info("Fabric: removed room %s (geometry=%s, %d scanners detached)",
                 room, res.get("geometry_removed"), res.get("scanners_detached", 0))
    return {**res, "removed": room}


@command("padspan_ha/fabric_sync_mode_set")
async def fabric_sync_mode_set(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Switch fabric sync mode: 'auto' (sync from HA) or 'manual' (standalone)."""
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if not mdl:
        raise CommandError("no_model", NOT_LOADED_MESSAGE)
    mode = (msg.get("mode") or "").strip().lower()
    if mode not in ("auto", "manual"):
        raise CommandError("invalid", "The mode is “auto” or “manual”.")
    await mdl.async_set_sync_mode(mode)
    # If switching to auto, trigger immediate HA sync
    if mode == "auto":
        try:
            await mdl.async_sync_from_ha()
        except Exception:
            _quiet_error("ws_fabric:sync_mode_set")
            # The mode switch itself already succeeded and was already
            # persisted above — this is only the "don't make the user wait
            # for the next scheduled sync" convenience. A failure here (HA
            # areas/registry transiently unavailable, say) must not fail the
            # whole command and revert a mode the user just chose; the next
            # scheduled sync picks it up regardless.
            pass
    return {"ok": True, "mode": mode}


@command("padspan_ha/fabric_scanner_position_set")
async def fabric_scanner_position_set(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Set a scanner's real-world position in metres."""
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if not mdl:
        raise CommandError("no_model", NOT_LOADED_MESSAGE)
    source = (msg.get("source") or "").strip()
    if not source:
        raise CommandError("invalid", "Pick a receiver first.")
    await mdl.async_set_scanner_position_m(
        source, float(field_of(msg, "x_m", (int, float))), float(field_of(msg, "y_m", (int, float))),
        float(msg.get("z_m", 2.4)),
        (msg.get("floor_id") or "").strip() or DEFAULT_FLOOR_ID,
    )
    await _redraw_plan_pins(engine, mdl)
    return {"ok": True, "source": source}


async def _redraw_plan_pins(engine: Engine, mdl: Any) -> None:
    """Redraw each placed plan's pins from the metres, after a receiver's metres change (T0389).

    A plan keeps its own pins in padspan_ha.maps: Calibration → Tune starts its draft from them, and Put it on the
    map, the setup counts and the AI plan tools read them. model_store.async_rederive_map_fracs redrew them only when
    a plan's placement changed, so a move in Mapping → Layout left them behind, and a later Tune save could write
    the old place back. Display only, as that function is: nothing here writes the metres or a room outline.
    """
    ms = engine.data.get(DOMAIN, {}).get(DATA_MAPS)
    if ms is None or mdl is None:
        return
    try:
        changed = 0
        for m in ms.data.get("maps", []):
            if isinstance(m, dict) and m.get("id") and mdl.map_transform(m["id"]):
                changed += await mdl.async_rederive_map_fracs(m["id"], m)
        if changed:
            await ms.store.async_save(ms.data)
    except Exception as err:
        _quiet_error("ws_fabric:redraw_plan_pins")
        _LOGGER.debug("Plan pins not redrawn from metres: %s", err)
