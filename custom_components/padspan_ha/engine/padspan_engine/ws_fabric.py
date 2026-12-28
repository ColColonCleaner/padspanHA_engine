# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The commands that write the metric fabric: the engine's part of the legacy module `ws_fabric.py`.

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
- fabric_scanner_z_set / fabric_floor_elevations_set: a receiver's height alone, and each floor's elevation.
- fabric_correct_room / fabric_rooms_merge / fabric_truth_candidates / fabric_rooms_reconcile: a room's outline
  by hand, rooms merged into one after a backup, the preview of each source of a floor's rooms, and the rooms that
  their plans' placements re-derive.
- fabric_rf_barrier_set / fabric_rf_barrier_remove / fabric_rf_barrier_rails_stamp / fabric_open_edges_apply: a
  signal wall, its removal, the railing word of an old open edge, and the one write of the Open edges tool.
- fabric_map_transform_set / fabric_map_reanchor: a plan's measured placement (async_write_measured_transform, the
  one writer of a plan's scale), and a plan's placement redefined.
- fabric_resync / fabric_reset_spatial: the receivers rebuilt from Home Assistant and the snapshot, and the
  positions and walls cleared after a backup.
- receivers_to_rooms_command: the command receivers_to_rooms, "Put my receivers in their rooms", with its dry run
  and its Undo. plan_rooms_m, receivers_to_rooms and _same_spot hold its rules. The pure rule keeps the name
  receivers_to_rooms, so the handler's name is not its command's name.

Each handler is the body of the legacy websocket handler of the same command (commands.py). The legacy file keeps
what the bridge needs: each command's schema and its access rule. It also keeps fabric_health, which reads Home
Assistant's recorder and each state of Home Assistant.
"""
from __future__ import annotations

import copy
import logging
import math
from typing import Any

from .backups import _auto_backup
from .command_registry import CommandError, command, field_of
from .const import (CALIBRATION_STORE_KEY, DATA_CALIBRATION, DATA_FABRIC, DATA_MAPS, DATA_MODEL, DATA_SETTINGS,
                    DEFAULT_FLOOR_ID, DOMAIN, FABRIC_STORE_KEY, NOT_LOADED_MESSAGE, refusal)
from .context import Engine
from .licence import hass_addon_allowed, hass_tier_at_least, placement_tier
from .model_store import KEEP_HEIGHT
from .quiet_errors import note as _quiet_error
from .report import _scale_band, bump as _bump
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

    The store is saved only when a plan's record changed. async_rederive_map_fracs counts each pin that it writes,
    also a pin that stays where it was, and the legacy handler saved for that count. The engine's start runs this at
    each start, and a restart must leave the database as it was (CONVERSION_PLAN.md, the checks of Phase 1).
    """
    ms = engine.data.get(DOMAIN, {}).get(DATA_MAPS)
    if ms is None or mdl is None:
        return
    try:
        changed = 0
        for m in ms.data.get("maps", []):
            if isinstance(m, dict) and m.get("id") and mdl.map_transform(m["id"]):
                before = copy.deepcopy(m)
                await mdl.async_rederive_map_fracs(m["id"], m)
                changed += m != before
        if changed:
            await ms.store.async_save(ms.data)
    except Exception as err:
        _quiet_error("ws_fabric:redraw_plan_pins")
        _LOGGER.debug("Plan pins not redrawn from metres: %s", err)


def plan_rooms_m(maps_list: list[dict], mdl: Any) -> tuple[dict[str, dict], dict[str, str], dict[str, dict[str, dict]]]:
    """Rooms drawn on a floor plan, for "Put my receivers in their rooms" (review 2026-11-13, break 5: a room drawn by
    hand reached the house only through the Setup Wizard's "Put it on the map", after the receivers step, so the button
    could not use it). In metres, on its plan's floor, for a plan with a scale: the arithmetic "Put it on the map"
    previews (fabric_truth.recompute_room_from_map). Read only: no room is written to the house here. And the rooms
    drawn only on a plan with no scale yet, {room: map_id}, so the button can say what is missing. And (review
    2026-11-11) a room of one name traced on plans of two floors or more, {room: {floor_id: outline}}: never one picked
    blind (the last plan's was), receivers_to_rooms takes the one on the receiver's area's floor."""
    from . import fabric_truth  # noqa: PLC0415
    found: dict[str, dict[str, dict]] = {}
    waiting: dict[str, str] = {}
    for m in maps_list or []:
        if not isinstance(m, dict) or not m.get("id"):
            continue
        readable = fabric_truth.placement_is_readable(mdl.map_transform(m["id"]) or {})
        fid = str(m.get("floor_id") or DEFAULT_FLOOR_ID)
        for room in (m.get("room_bounds") or {}):
            geo = fabric_truth.recompute_room_from_map(m, room, mdl) if readable else None
            if geo and geo.get("type") == "poly":
                found.setdefault(room, {})[fid] = {**geo, "floor_id": fid}
            elif not readable:
                waiting.setdefault(room, str(m["id"]))
    rooms = {r: next(iter(f.values())) for r, f in found.items() if len(f) == 1}
    return rooms, {r: mid for r, mid in waiting.items() if r not in found}, {r: f for r, f in found.items() if len(f) > 1}


def receivers_to_rooms(scanners: dict[str, Any], rooms: dict[str, Any], placed: set[str], live: set[str],
                       waiting: dict[str, str] | None = None, split: dict[str, dict[str, dict]] | None = None,
                       area_floor: dict[str, str] | None = None) -> tuple[dict[str, dict], list[dict]]:
    """Pure. "Put my receivers in their rooms" (owner, 2026-11-12): each live receiver (`live`: ws_radios.live_radios,
    the one rule; the model's scanners also keep other devices that have an area) whose room (its Home Assistant area,
    or the room set by hand) has an outline goes to a point inside that outline (plan_geom.inner_point: never out in an
    L's notch), on its floor, at the default height, to be dragged to where it is mounted. Never one that already has a
    position (`placed`: in metres or on a plan). `waiting`: rooms drawn only on a plan with no scale yet ({room:
    map_id}, plan_rooms_m). `split`: a room traced on plans of two floors or more (plan_rooms_m), the one on the floor of
    the receiver's room's Home Assistant area (`area_floor`, {area name: floor id}) taken, else the receiver skipped:
    two_plans. (positions {source: {x_m, y_m, z_m, floor_id}}, skipped [{source, why: placed_already | no_area |
    two_plans | no_outline | no_scale (with map_id)}])."""
    from .plan_geom import inner_point  # noqa: PLC0415
    out: dict[str, dict] = {}
    skipped: list[dict] = []
    for src in sorted(live):
        s = (scanners or {}).get(src)
        room = s.get("room") if isinstance(s, dict) else None
        many = (split or {}).get(room) if room and room not in (rooms or {}) else None
        geo = many.get((area_floor or {}).get(room)) if many else ((rooms or {}).get(room) if room else None)
        pts = (geo or {}).get("points_m") or []
        if src in placed:
            skipped.append({"source": src, "why": "placed_already"})
        elif not room:
            skipped.append({"source": src, "why": "no_area"})
        elif many and geo is None:
            skipped.append({"source": src, "why": "two_plans"})
        elif len(pts) < 3 and room in (waiting or {}):
            skipped.append({"source": src, "why": "no_scale", "map_id": waiting[room]})
        elif len(pts) < 3:
            skipped.append({"source": src, "why": "no_outline"})
        else:
            x, y = inner_point(pts)
            out[src] = {"x_m": round(float(x), 3), "y_m": round(float(y), 3), "z_m": 2.4,
                        "floor_id": str(geo.get("floor_id") or DEFAULT_FLOOR_ID), "map_id": None}
    return out, skipped


def _same_spot(now: dict | None, was: list) -> bool:
    """A receiver still exactly where the press put it: x, y, its height and its floor (one moved, raised or refiled since is left)."""
    return bool(now) and abs(float(now.get("x_m", 1e9)) - was[0]) < 1e-3 and abs(float(now.get("y_m", 1e9)) - was[1]) < 1e-3 \
        and abs(float(now.get("z_m", 1e9)) - was[2]) < 1e-3 and str(now.get("floor_id") or "") == str(was[3])


@command("padspan_ha/receivers_to_rooms")
async def receivers_to_rooms_command(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Every live receiver with a room that has an outline, and no position yet, put inside its room: one backup of the
    fabric, then one write through the one spatial writer (fabric.async_spatial_update, as each receiver's own save).
    What it placed is kept (settings.ai_map_wizard.receivers_placed, the smallest record the stores allow), so its Undo
    survives a reload: `undo` takes a backup, then takes back in one write only those still exactly where it put them
    (one moved, raised or refiled since is left). Counted (setup_receivers_rooms:pressed|undone, setup_receivers_placed:<band>).

    The function's name is not the command's name, because the pure rule above holds the name receivers_to_rooms."""
    from .ai_wizard import async_mark  # noqa: PLC0415
    from .maps_store import MapsStore  # noqa: PLC0415
    from .report import rooms_band  # noqa: PLC0415
    from .ws_radios import live_radios  # noqa: PLC0415
    dom = engine.data.get(DOMAIN, {})
    mdl, fab, st = dom.get(DATA_MODEL), dom.get(DATA_FABRIC), dom.get(DATA_SETTINGS)
    if mdl is None or fab is None:
        raise CommandError("no_model", NOT_LOADED_MESSAGE)
    now = mdl.scanner_positions_m()
    if msg.get("undo"):
        was = (((st.data if st else {}) or {}).get("ai_map_wizard") or {}).get("receivers_placed") or {}
        gone = [s for s, w in was.items() if _same_spot(now.get(s), w)]
        if gone:
            if not await _auto_backup(engine, "Before taking receivers back out of their rooms", [FABRIC_STORE_KEY]):
                raise CommandError("backup_failed", "The safety backup couldn't be made, so no receiver was moved.")
            await fab.async_spatial_update(remove_scanners=gone, op="receivers_to_rooms_undo")
            _invalidate_snapshot_cache(engine)
        await async_mark(engine, "receivers_placed", placed={})
        _bump(engine, "setup_receivers_rooms:undone")
        return {"ok": True, "undone": gone, "left": [s for s in was if s not in gone]}
    maps = dom.get(DATA_MAPS)
    on_plans = {MapsStore.receiver_key(r) for m in (maps.list_maps() if maps is not None else []) for r in (m.get("receivers") or [])
                if isinstance(r, dict)} - {""}
    live = {str(r.get("source")) for r in live_radios(engine) if isinstance(r, dict) and r.get("source")}
    # The house's own rooms, and (review 2026-11-13) rooms drawn on a plan with a scale that aren't on the house yet:
    # those count as soon as they are drawn; the house's outline wins where both have one.
    plan_rooms, waiting, split = plan_rooms_m(maps.list_maps() if maps is not None else [], mdl)
    house_rooms = mdl.room_geometry_m()
    split = {r: f for r, f in split.items() if r not in house_rooms}
    area_floor: dict[str, str] = {}
    if split:                                    # a room traced on two floors' plans: its Home Assistant area's floor decides
        from .ha_views import area_registry as ar  # noqa: PLC0415
        area_floor = {a.name: str(a.floor_id) for a in ar.async_get(engine).async_list_areas() if a.name and getattr(a, "floor_id", None)}
    pos, skipped = receivers_to_rooms(mdl.data.get("scanners") or {}, {**plan_rooms, **house_rooms}, set(now) | on_plans, live,
                                      {r: mid for r, mid in waiting.items() if r not in house_rooms}, split, area_floor)
    if msg.get("dry_run"):                       # what a press would do now, and what its Undo would take back: Setup's count and reasons
        kept = (((st.data if st else {}) or {}).get("ai_map_wizard") or {}).get("receivers_placed") or {}
        return {"ok": True, "ready": [{"source": s, "room": (mdl.data.get("scanners") or {}).get(s, {}).get("room")} for s in pos],
                "skipped": skipped, "undo": sum(1 for s, w in kept.items() if _same_spot(now.get(s), w))}
    if pos:
        if not await _auto_backup(engine, "Before putting receivers in their rooms", [FABRIC_STORE_KEY]):
            raise CommandError("backup_failed", "The safety backup couldn't be made, so no receiver was moved.")
        await fab.async_spatial_update(set_scanners=pos, op="receivers_to_rooms")
        await _redraw_plan_pins(engine, mdl)
        _invalidate_snapshot_cache(engine)
        await async_mark(engine, "receivers_placed", placed={s: [p["x_m"], p["y_m"], p["z_m"], p["floor_id"]] for s, p in pos.items()})
    _bump(engine, "setup_receivers_rooms:pressed")
    _bump(engine, f"setup_receivers_placed:{rooms_band(len(pos))}")
    rooms = {s: (mdl.data.get("scanners") or {}).get(s, {}).get("room") for s in pos}
    return {"ok": True, "placed": [{"source": s, "room": rooms[s], "x_m": p["x_m"], "y_m": p["y_m"]} for s, p in pos.items()],
            "skipped": skipped}


@command("padspan_ha/fabric_scanner_z_set")
async def fabric_scanner_z_set(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Set only a scanner's mounting height (z stays through map syncs)."""
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if not mdl:
        raise CommandError("no_model", NOT_LOADED_MESSAGE)
    ok = await mdl.async_set_scanner_z_m((msg.get("source") or "").strip(), float(field_of(msg, "z_m", (int, float))))
    if not ok:
        raise CommandError("not_found", "This receiver isn't placed on a floor plan yet, so it has no height to set.")
    return {"ok": True}


@command("padspan_ha/fabric_floor_elevations_set")
async def fabric_floor_elevations_set(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Upsert per-floor elevation data (floor-to-floor height / base elevation).

    Merge-only: unlisted floors are untouched; ids unknown to the ModelStore
    (HA-registry floor ids appear here the first time elevation data is
    written for them) are created.  Null clears a field.
    """
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if not mdl:
        raise CommandError("no_model", NOT_LOADED_MESSAGE)
    floors = await mdl.async_set_floor_elevations(msg.get("floors") or [])
    return {
        "floors": floors,
        "floor_elevations": mdl.floor_base_elevations_m(),
    }


@command("padspan_ha/fabric_correct_room")
async def fabric_correct_room(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Directly correct one room's real-world shape in the FabricStore.

    Always allowed — a committed floor blocks bulk re-commits, never
    corrections. This is the room editor's save path.

    `source_map_id` is the client asserting "this geometry is, unedited, what
    that map's placement implies right now" — the Rooms tab sends it only
    when committing an untouched Map-placements candidate room. The stamp's
    transform is read HERE, from the model store, never from the client: the
    claim is about the server's current placement, so the server records what
    that placement actually is. No readable placement, no stamp — the write
    still happens, it just carries no claim.
    """
    fab = engine.data.get(DOMAIN, {}).get(DATA_FABRIC)
    if not fab:
        raise CommandError("no_fabric", NOT_LOADED_MESSAGE)
    room = (msg.get("room") or "").strip()
    geo = msg.get("geometry")
    if not room or not isinstance(geo, dict):
        raise CommandError("invalid", "Pick a room and give its shape.")
    source_map_id = (msg.get("source_map_id") or "").strip() or None
    source_transform = None
    source_image = None
    if source_map_id:
        from . import fabric_truth  # noqa: PLC0415
        mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
        ms = engine.data.get(DOMAIN, {}).get(DATA_MAPS)
        source_transform = fabric_truth.placement_snapshot(
            mdl.map_transform(source_map_id) if mdl else None)
        if source_transform is None:
            source_map_id = None
        elif ms:
            source_image = fabric_truth.image_identity(ms.get_map(source_map_id))
    res = await fab.async_correct_room(
        msg.get("floor_id") or DEFAULT_FLOOR_ID, room, geo,
        source_map_id=source_map_id, source_transform=source_transform,
        source_image=source_image)
    if not res.get("ok"):
        raise CommandError(res.get("error", "failed"), str(res))
    return res


@command("padspan_ha/fabric_rooms_merge")
async def fabric_rooms_merge(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Merge rooms into one (the Rooms tab, 2026-11-10): `keep`'s outline
    becomes one clean polygon round it and `rooms` (plan_geom.merge_outline,
    the same pure function Rooms from plans merges with: one code path),
    saved through the room editor's own correction; then each of `rooms` is
    deleted as the editor's Delete does (shape, meta, adjacency, scanner
    assignments). A safety backup first (fabric and model), refused without
    one. Polygons only; every room on this floor. Calibration labels are
    never changed."""
    from . import plan_geom  # noqa: PLC0415
    from .const import FABRIC_STORE_KEY, MODEL_STORE_KEY  # noqa: PLC0415
    fab = engine.data.get(DOMAIN, {}).get(DATA_FABRIC)
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if not fab or not mdl:
        raise CommandError("no_fabric", NOT_LOADED_MESSAGE)
    floor_id = (msg.get("floor_id") or "").strip() or DEFAULT_FLOOR_ID
    keep = (msg.get("keep") or "").strip()
    others = [r for r in dict.fromkeys(str(x).strip() for x in msg.get("rooms") or []) if r and r != keep]
    geo = mdl.room_geometry_m()
    names = [keep, *others]
    if not keep or not others:
        raise CommandError("invalid", "Pick two or more rooms to merge.")
    bad = [r for r in names if not isinstance(geo.get(r), dict) or str(geo[r].get("floor_id")) != floor_id
           or geo[r].get("type", "poly") != "poly" or len(geo[r].get("points_m") or []) < 3]
    if bad:
        raise CommandError("invalid", **refusal("Only outlined rooms on this floor merge: {rooms}", rooms=", ".join(bad)))
    # Pillow and a pure-Python trace: up to a second or more on a small machine, so off the event loop (review B4).
    outline, pieces = await engine.async_add_executor_job(plan_geom.merge_outline, [geo[r]["points_m"] for r in names])
    outline = plan_geom.simplify(outline, 0.05)
    if pieces > 1 or len(outline) < 3:
        raise CommandError("apart", "These rooms don't touch (more than a metre apart), so they can't be one outline. Move them together first.")
    backup = await _auto_backup(engine, f"Before merging rooms: {', '.join(names)}", [FABRIC_STORE_KEY, MODEL_STORE_KEY], slot="room_merge", slot_keep=3)
    if not backup:
        raise CommandError("backup_failed", "The safety backup couldn't be made, so nothing was merged.")
    res = await fab.async_correct_room(floor_id, keep, {"type": "poly", "points_m": outline})
    if not res.get("ok"):
        raise CommandError(res.get("error", "failed"), str(res))
    removed, failed = [], []
    for r in others:                                     # each delete checked: one that fails is said, not hidden (review B10)
        try:
            res = await mdl.async_remove_room(r)
        except Exception:  # noqa: BLE001
            _quiet_error("ws_fabric:rooms_merge")
            res = {}
        (removed if res.get("ok") else failed).append(r)
    _bump(engine, "room_merged")
    _invalidate_snapshot_cache(engine)
    return {"ok": not failed, "room": keep, "removed": removed, "failed": failed, "points_m": outline, "backup_id": backup,
            **({"message": f"Merged into \"{keep}\", but {', '.join(failed)} couldn't be deleted: it overlaps the merged room. "
                           "Delete it, or restore the safety backup."} if failed else {})}


@command("padspan_ha/fabric_truth_candidates")
async def fabric_truth_candidates(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Read-only preview of every form of truth a floor's layout can come
    from, so the user can compare and pick the most accurate one BEFORE
    anything is committed to the base fabric.

    Returns {fabric, transforms} — each {rooms, stats} — plus the per-map
    placement table.

    THERE USED TO BE THREE. The third, `stack`, composed the hand-tuned
    alignment and anchored it to metres, and it was a genuine second opinion
    while the alignment was stored separately. It is derived from the same
    record `transforms` reads, so the two agree to 0.0 m by construction —
    measured over 20 maps, exactly zero. A truth selector offering two
    candidates that cannot differ is not a comparison, and an owner picking
    between them is being asked a question with one answer.

    `agrees` and the two repair buttons went with it, for the same reason: a
    map cannot disagree with itself. Every one of the four historical states
    they were built to catch — a trim, a 50 m displacement, a half-turn, a
    mirror — reports nothing here now, because the picture moves with the
    record. See `map_geometry_faults` for the faults that are still possible.
    """
    from . import fabric_truth

    fab = engine.data.get(DOMAIN, {}).get(DATA_FABRIC)
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    ms = engine.data.get(DOMAIN, {}).get(DATA_MAPS)
    if not fab or not mdl or not ms:
        raise CommandError("no_stores", NOT_LOADED_MESSAGE)
    fl = str(msg.get("floor_id") or DEFAULT_FLOOR_ID)
    all_maps = ms.data.get("maps") or []
    floor_maps = [m for m in all_maps if str(m.get("floor_id", DEFAULT_FLOOR_ID)) == fl]

    fabric_rooms = {r: g for r, g in fab.rooms_flat().items() if str(g.get("floor_id")) == fl}
    transforms_rooms = fabric_truth.rooms_from_transforms(floor_maps, mdl)

    gauge = fabric_truth.metre_gauge(mdl)
    _faults = {f["map_id"]: f for f in fabric_truth.map_geometry_faults(all_maps, mdl)}

    placements = []
    for m in floor_maps:
        mid = m.get("id", "")
        t = mdl.map_transform(mid) or {}
        placements.append({
            "map_id": mid,
            "name": m.get("name", mid),
            "system": {
                "origin_x_m": t.get("origin_x_m"), "origin_y_m": t.get("origin_y_m"),
                "scale_x_m": t.get("scale_x_m"), "scale_y_m": t.get("scale_y_m"),
                "rotation_rad": t.get("rotation_rad", 0),
                "shear_rad": t.get("shear_rad", 0),
                "measured": bool(t.get("reference_measurements")),
            } if t else None,
            "geometry_fault": _faults.get(mid),
        })

    # Rooms on this floor the explicit reconcile could safely re-derive —
    # provenance-stamped, unedited since, their source map's placement moved.
    # Rides in this response because the Rooms tab already fetches it on
    # every render; the ACTION is its own command below.
    reconcilable = [r for r in fabric_truth.reconcilable_rooms(fab.rooms_flat(), all_maps, mdl)
                    if r["floor_id"] == fl]

    # Maps on this floor whose trace and committed fabric have drifted apart
    # as a group — one of the two records predates a map change, and only a
    # person looking at the preview can tell which. Same ride-along.
    divergence = [d for d in fabric_truth.room_divergence_faults(fab.rooms_flat(), all_maps, mdl)
                  if d["floor_id"] == fl]

    return {
        "floor_id": fl,
        "fabric": {"rooms": fabric_rooms, "stats": fabric_truth.rooms_stats(fabric_rooms)},
        "transforms": {"rooms": transforms_rooms, "stats": fabric_truth.rooms_stats(transforms_rooms)},
        "world_gauge": gauge,
        "no_world_frame_reason": None if gauge else "no map anywhere in the house has a reference-measured scale",
        "placements": placements,
        "reconcilable": reconcilable,
        "divergence": divergence,
    }


@command("padspan_ha/fabric_rooms_reconcile")
async def fabric_rooms_reconcile(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Re-derive this floor's provenance-clean rooms from their maps' current
    placements. The ONE sanctioned map→fabric write, and only as this
    explicit command — never a side effect of another save.

    Eligibility is decided HERE, at execution time, by
    `fabric_truth.reconcilable_rooms` — a client cannot widen the set by
    sending room names, because it does not send any. A room a person has
    hand-corrected carries no provenance stamp and is structurally out of
    reach. Every skip and every failure is reported by name; nothing is
    swallowed. (Its silent, unconditional ancestor is the f3466fc incident —
    see the FabricStore header for why this one is shaped the way it is.)
    """
    from . import fabric_truth

    fab = engine.data.get(DOMAIN, {}).get(DATA_FABRIC)
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    ms = engine.data.get(DOMAIN, {}).get(DATA_MAPS)
    if not fab or not mdl or not ms:
        raise CommandError("no_stores", NOT_LOADED_MESSAGE)
    fl = str(msg.get("floor_id") or DEFAULT_FLOOR_ID)
    all_maps = ms.data.get("maps") or []
    maps_by_id = {m.get("id"): m for m in all_maps if m.get("id")}

    eligible = [r for r in fabric_truth.reconcilable_rooms(fab.rooms_flat(), all_maps, mdl)
                if r["floor_id"] == fl]
    fixed: list[str] = []
    failed: list[dict[str, str]] = []
    for r in eligible:
        m = maps_by_id.get(r["map_id"])
        geo = fabric_truth.recompute_room_from_map(m, r["room"], mdl) if m else None
        if geo is None:
            failed.append({"room": r["room"], "error": "recompute_failed"})
            continue
        snap = fabric_truth.placement_snapshot(mdl.map_transform(r["map_id"]))
        res = await fab.async_correct_room(
            fl, r["room"], geo, committed_by="reconcile",
            source_map_id=r["map_id"], source_transform=snap,
            source_image=fabric_truth.image_identity(m))
        if res.get("ok"):
            fixed.append(r["room"])
        else:
            failed.append({"room": r["room"], "error": str(res.get("error", "failed"))})
    if fixed:
        _invalidate_snapshot_cache(engine)
    return {
        "floor_id": fl, "fixed": fixed, "failed": failed,
        "eligible": [r["room"] for r in eligible],
    }


@command("padspan_ha/fabric_rf_barrier_set")
async def fabric_rf_barrier_set(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Add or update an RF barrier in real-world metres, by id.

    A barrier without an id is new; the reply carries the stored entry with
    the id it was given, and that id is how it is addressed from then on.
    """
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if not mdl:
        raise CommandError("no_model", NOT_LOADED_MESSAGE)
    barrier = msg.get("barrier")
    if not isinstance(barrier, dict) or not barrier.get("name"):
        raise CommandError("invalid", "A signal wall needs a name.")
    barrier.setdefault("floor_id", DEFAULT_FLOOR_ID)
    stored = await mdl.async_set_rf_barrier_m(barrier)
    if stored is None:
        raise CommandError("invalid", "A wall needs a name of at most 200 characters and 2 to 1,000 points")
    _bump(engine, "wall_placed")
    return {"ok": True, "barrier": stored}


@command("padspan_ha/fabric_rf_barrier_remove")
async def fabric_rf_barrier_remove(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Remove an RF barrier by id."""
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if not mdl:
        raise CommandError("no_model", NOT_LOADED_MESSAGE)
    bid = (msg.get("barrier_id") or "").strip()
    if not bid:
        raise CommandError("invalid", "Pick a signal wall first.")
    await mdl.async_remove_rf_barrier_m(bid)
    _bump(engine, "wall_removed")
    return {"ok": True}


@command("padspan_ha/fabric_rf_barrier_rails_stamp")
async def fabric_rf_barrier_rails_stamp(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Open edges from before 2026-11-02 get the railing they showed as their
    own word (live_aboard.js stampEdgeRails, after a Save of the person's own).
    Only the `rail` key changes, on the record as stored, where it stands
    (FabricStore.async_stamp_barrier_rails).
    """
    fab = engine.data.get(DOMAIN, {}).get(DATA_FABRIC)
    if not fab:
        raise CommandError("no_fabric", NOT_LOADED_MESSAGE)
    counts = await fab.async_stamp_barrier_rails(field_of(msg, "rails", dict))
    for word, n in counts.items():
        if n:
            _bump(engine, f"rail_stamped:{word}", n)
    return {"ok": True, "stamped": counts}


@command("padspan_ha/fabric_open_edges_apply")
async def fabric_open_edges_apply(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """The Open edges tool's one write (Mapping → Edit → Signal walls): the open
    edges, what is left of a wall one replaces and the walls it removes, in one
    save, all or nothing, so a dropped connection can't leave half a wall. Each
    use counts once, as open_edge:<action>, never as walls placed.
    """
    fab = engine.data.get(DOMAIN, {}).get(DATA_FABRIC)
    if not fab:
        raise CommandError("no_fabric", NOT_LOADED_MESSAGE)
    norm = [fab._norm_barrier(dict(b)) if b.get("name") else None for b in msg["set_barriers"]]
    if any(b is None for b in norm):
        raise CommandError("invalid", "Each wall needs a name of at most 200 characters and 2 to 1,000 points")
    await fab.async_spatial_update(set_barriers=norm, remove_barrier_ids=msg["remove_barrier_ids"], op="open_edges")
    _bump(engine, f"open_edge:{field_of(msg, 'action', str)}")
    return {"ok": True, "barriers": norm}


@command("padspan_ha/fabric_map_transform_set")
async def fabric_map_transform_set(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Set the affine transform for a map (frac ↔ metres).

    Admin-gated with its three siblings. It rewrites where a map sits in the
    house, which every position, every room and the world frame itself are
    read through — the same write `fabric_map_reanchor` has always required an
    admin for. Without the decorator any authenticated HA user could move any
    map.
    """
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if not mdl:
        raise CommandError("no_model", NOT_LOADED_MESSAGE)
    map_id = (msg.get("map_id") or "").strip()
    transform = msg.get("transform")
    if not map_id or not isinstance(transform, dict):
        raise CommandError("invalid", "Pick a floor plan and its placement.")
    _stored = await async_write_measured_transform(engine, map_id, transform)
    return {
        "ok": True, "map_id": map_id,
        "scale_x_m": _stored.get("scale_x_m"),
        "scale_y_m": _stored.get("scale_y_m"),
        "refs": len(_stored.get("reference_measurements", [])),
    }


# The sources a measurement the rooms helper saved carries (plan_ai_write.scale_save):
# one guided measurement now; a printed dimension, confirmed or corrected, later.
HELPER_SCALE_SOURCES: tuple[str, ...] = ("guided", "plan_dimension", "plan_dimension_corrected")


async def async_write_measured_transform(engine: Engine, map_id: str, transform: dict) -> dict:
    """THE Measure tool's write, shared: Mapping → Edit → Measure's Save
    (ws_fabric_map_transform_set) and the rooms helper's one guided
    measurement (plan_ai_write.scale_save) both come through here, so "what
    sets a plan's scale" has one answer. The map's record through
    ModelStore.async_set_map_transform, the house's metre scale seeded if it
    has none (write-once), the plan's calibration pins re-derived from their
    metres. Returns the record as stored.

    A hand measurement of a plan whose stored measurement the helper made is
    counted, by how far it moved the scale (plan_build_scale_remeasured): the
    field's check on the helper's accuracy."""
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    try:                                       # only counted: whatever the stored record holds, it never stops or alters the save
        _old = mdl.map_transform(map_id) or {}
        _by_helper = any(isinstance(r, dict) and r.get("source") in HELPER_SCALE_SOURCES for r in _old.get("reference_measurements") or [])
        _was_sx = _old.get("scale_x_m")
    except Exception:  # noqa: BLE001
        _quiet_error("ws_fabric:measured_transform_old")
        _by_helper, _was_sx = False, None
    # A payload that does not STATE a floor has not moved the map to 'main'.
    # `_put_map_transform` carries `floor_id` with the placement coordinates
    # for exactly that reason — this is the σ rule on the field that decides
    # which storey a map's rooms are drawn on, and this handler is the one
    # writer that takes a client dict whole. The default below is only for a
    # record that has never had a floor, which is a map's first measurement.
    if "floor_id" not in transform and not mdl.map_transform(map_id):
        transform["floor_id"] = DEFAULT_FLOOR_ID
    await mdl.async_set_map_transform(map_id, transform)
    # An install's FIRST measurement is what gives the house a metre
    # scale, and this is the writer every measurement comes through. The
    # migration seeds a store that already had measured maps; without
    # this an install that measures its first map after upgrading would
    # wait for the next restart to be able to draw anything. Write-once,
    # so a re-measure re-places THIS MAP and does not rescale the house.
    try:
        _ms_seed = engine.data.get(DOMAIN, {}).get(DATA_MAPS)
        await mdl.async_ensure_world_gauge(
            (_ms_seed.data.get("maps") or []) if _ms_seed else [])
    except Exception:  # a gauge that could not be seeded is refusal, not failure
        _LOGGER.exception("Could not seed the world gauge after a transform write")
    # Remap calibration points using the new transform
    try:
        _cal = engine.data.get(DOMAIN, {}).get(DATA_CALIBRATION)
        if _cal:
            await _cal.async_remap_from_metres(map_id)
    except Exception:
        _quiet_error("ws_fabric:measured_transform_calibration")
        pass
    _stored = (mdl.data.get("map_transforms") or {}).get(map_id, {})
    # The plan has a scale, by whichever door it came (Measure, the helper, the upload's own screen): the upload's
    # "Set this plan's scale now" no longer waits on it, so a scale taken away later never brings that screen back.
    _ms_nudge = engine.data.get(DOMAIN, {}).get(DATA_MAPS)
    if _ms_nudge is not None and _stored.get("scale_x_m"):
        await _ms_nudge.async_end_scale_nudge(map_id)
    try:
        _new_refs = [r for r in _stored.get("reference_measurements") or [] if isinstance(r, dict)]
        if _by_helper and _new_refs and not any(r.get("source") in HELPER_SCALE_SOURCES for r in _new_refs):
            _was, _now = float(_was_sx or 0), float(_stored.get("scale_x_m") or 0)
            if _was > 0 and _now > 0:
                _bump(engine, f"plan_build_scale_remeasured:{_scale_band(abs(_now / _was - 1) * 100)}")
    except Exception:  # noqa: BLE001 — a count, never a failed save
        _quiet_error("ws_fabric:measured_transform_refs")
        pass
    return _stored


@command("padspan_ha/fabric_map_reanchor")
async def fabric_map_reanchor(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Explicitly redefine a map's placement. All six fields.

    THE ALIGN EDITOR'S COMMIT. Dragging a plan over another one is a
    placement now, not a separate "stack" the metre record could not see, so
    the whole placement comes through here — scales and lean included — and
    through the one guard that can refuse it. Metres are the truth: the map's
    fracs re-derive through the new placement. Refuses (writing nothing) when
    it would strand the calibration pins off the map, and says so, which is
    why it is a Save button and not a mouseup.
    """
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    ms = engine.data.get(DOMAIN, {}).get(DATA_MAPS)
    if not mdl:
        raise CommandError("no_model", NOT_LOADED_MESSAGE)
    if not ms:
        raise CommandError("no_maps", NOT_LOADED_MESSAGE)
    map_id = (msg.get("map_id") or "").strip()
    m = ms.get_map(map_id)
    if not m:
        raise CommandError("not_found", "Map not found")
    _cal = engine.data.get(DOMAIN, {}).get(DATA_CALIBRATION)
    res = await mdl.async_reanchor_map(
        map_id, m, _cal,
        origin_x_m=msg.get("origin_x_m"),
        origin_y_m=msg.get("origin_y_m"),
        rotation_rad=msg.get("rotation_rad"),
        scale_x_m=msg.get("scale_x_m"),
        scale_y_m=msg.get("scale_y_m"),
        shear_rad=msg.get("shear_rad"),
    )
    if not res.get("ok"):
        _err = res.get("error", "reanchor_failed")
        _detail = "Re-anchor refused"
        if _err == "points_out_of_range":
            _detail = (
                f"Re-anchor refused: {res.get('out_of_range', 0)}/{res.get('owned', 0)} "
                "calibration pins would land off the map under this pose; nothing was changed"
            )
        elif _err == "not_measured":
            _detail = "Map has no measured transform to re-anchor"
        elif _err == "invalid_pose":
            _detail = ("Placement must be finite numbers describing a map with "
                       "some area — a zero scale or a 90° lean places nothing")
        raise CommandError(_err, _detail)
    if res.get("map_items_rederived"):
        await ms.store.async_save(ms.data)
    return res


@command("padspan_ha/fabric_resync")
async def fabric_resync(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Wipe all ha_sync scanner entries and rebuild clean from HA + snapshot.

    Fixes stale room/floor assignments. Preserves manual entries.
    Also prunes to actual BLE radios only.
    """
    mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if not mdl:
        raise CommandError("no_model", NOT_LOADED_MESSAGE)
    stats = await mdl.async_resync_clean()
    # Prune to radios only (using presence coordinator's last known radios)
    pc = engine.data.get(DOMAIN, {}).get("presence_coordinator")
    pruned = 0
    if pc:
        try:
            from .snapshot_builder import _live_snapshot
            snap = await _live_snapshot(engine)
            _radios = (snap.get("ble") or {}).get("radios") or []
            _radio_srcs = {str(r.get("source")) for r in _radios if r.get("source")}
            if _radio_srcs:
                pruned = await mdl.async_prune_non_radio_scanners(_radio_srcs)
        except Exception:
            _quiet_error("ws_fabric:resync_prune")
            # Pruning is a cleanup pass on top of the clean rebuild
            # `async_resync_clean` already committed above — a snapshot that
            # is momentarily empty or a coordinator still warming up must not
            # fail the whole resync command over a step that is safe to skip
            # and simply leaves a few non-radio scanner entries for next time.
            pass
    # Force snapshot sync to pick up floor_ids
    try:
        snap = await _live_snapshot(engine)
        _radios = (snap.get("ble") or {}).get("radios") or []
        if _radios:
            await mdl.async_sync_from_snapshot(_radios)
    except Exception:
        _quiet_error("ws_fabric:resync_snapshot")
        # Same reasoning as the prune step above: this is a best-effort
        # freshness pass after the resync already succeeded, not a
        # precondition for it — an empty/unavailable snapshot here just means
        # floor_ids catch up on the next regular sync instead of immediately.
        pass
    final_count = len(mdl.data.get("scanners", {}))
    return {
        "ok": True,
        **stats,
        "pruned": pruned,
        "final_count": final_count,
    }


@command("padspan_ha/fabric_reset_spatial")
async def fabric_reset_spatial(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Reset the spatial model (Phase 2+3).

    Clears scanner positions, beacon positions (each beacon's height goes
    with it) and barriers, after an automatic backup of the fabric store
    (no backup, no reset). Placed lights and devices, and their heights, are
    kept, as the button's own warning says. The room
    fabric (FabricStore) is deliberately untouched — a built floor's room
    shapes are ground truth and no reset may wipe them. Calibration points
    keep their metres, and map_transforms (each map's placement and measured
    scale) are kept, for the same reason: they are the only record and
    nothing rebuilds them ("Migrate to Metres", which used to, is gone, and
    since the derived-placement conversion maps[].stack holds no placement).
    """
    ms = engine.data.get(DOMAIN, {}).get(DATA_MAPS)
    # Clear spatial data only.
    # Spatial ground truth lives in the fabric (pass 2); map_transforms
    # stay model-owned and are kept.  The legacy model copies are left
    # untouched — they are the rollback/import source, never live data.
    fab = engine.data.get(DOMAIN, {}).get(DATA_FABRIC)
    if not fab:
        raise CommandError("no_fabric", NOT_LOADED_MESSAGE)
    scanners = list(fab.scanner_positions_m())
    beacons = list(fab.beacon_positions_m())
    barrier_ids = [str(b.get("id", "")) for b in fab.rf_barriers_m()]
    if not (scanners or beacons or barrier_ids):
        # Nothing to clear, so no backup: an empty snapshot would only take a
        # slot among the automatic backups from the one that holds the
        # positions a previous press cleared.
        return {
            "ok": True, "cleared": True, "removed": 0, "backup_id": None,
        }
    backup_id = await _auto_backup(
        engine, "Before Reset Spatial Model", [FABRIC_STORE_KEY])
    if backup_id is None:
        raise CommandError(
            "backup_failed",
            "Could not take a backup first, so nothing was reset.")
    removed = (await fab.async_spatial_update(
        remove_scanners=scanners,
        remove_beacons=beacons,
        remove_barrier_ids=barrier_ids,
        op="reset_spatial",
    ))["removed"]

    return {
        "ok": True, "cleared": True,
        "removed": removed, "backup_id": backup_id,
    }
