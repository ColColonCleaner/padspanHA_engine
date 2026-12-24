# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""padspan_ha.house_import: a whole house's maps, floor heights and rooms from one plan file (Projects T0389 A205).

A house drawn in a CAD program gives exact numbers for every map's placement and every room's outline, so the import
takes those numbers as they are and writes them through PadSpan's own store methods, as the panel's commands do. The
plan file is JSON under Home Assistant's config folder:

    {"erase_calibration": true,
     "move": {"<floor id>": [a, b, c, d, e, f]},
     "maps": [{"map_id": "<id of a map to keep>" | absent, "floor_id": "...", "name": "...",
               "image": "<path under the config folder: a new map's image, or a kept map's new image>",
               "placement": {"origin_x_m", "origin_y_m", "scale_x_m", "scale_y_m", "rotation_rad", "shear_rad"},
               "stack": {"z_level": 1, "ceiling_height_m": 2.4} | absent}],
     "floors": [{"id": "...", "base_elevation_m": 0.0, "floor_to_floor_m": 2.63}],
     "rooms": {"<floor id>": {"<room>": [[x, y], ...]}},
     "open_edges": [{"id": "bar_<8 hex>", "name": "...", "floor_id": "...", "points_m": [[x, y], [x, y]]}],
     "walls": [{"id": "bar_<8 hex>", "name": "...", "floor_id": "...", "material": "concrete",
                "attenuation_dbm": 8, "points_m": [[x, y], [x, y], ...]}],
     "remove_walls": ["bar_<8 hex>"],
     "lights": {"<light, fan, binary_sensor, sensor or lock entity id>": {"x_m": 0.0, "y_m": 0.0, "floor_id": "..."}},
     "remove_lights": ["<light, fan, binary_sensor, sensor or lock entity id>"],
     "house3d": {"openings": {"door_<8 hex>": {...}}, "pieces": {"fur_<8 hex>": {...}},
                 "lights": {"<entity id>": {"kind": "fan"}}}}

The steps run in this order: erase the calibration points; move each receiver, pinned beacon, light and wall on a
floor by that floor's affine map, x' = a x + b y + c and y' = d x + e y + f; place each kept map again, after a new
image where the entry gives one, as the panel's Replace Image does; then add each new map and place it; set each
map's stack where the entry gives one, and a kept map's name where its entry names one; set the floor heights; then replace each listed floor's rooms with the file's
rooms. A room that the saved layout holds on another floor moves to the floor that the file lists it on (Projects T0389
A217): each receiver, pinned beacon, light, wall and calibration point inside it on the old floor takes the new floor,
its shape leaves the old floor, and its settings and its receivers' room take the new floor. Nothing of it is deleted.
A floor that has a map in the plan gets its rooms the way the panel makes them (Projects T0389 A212): first as
that map's own room shapes (`room_bounds`, fractions of its image), then in the saved layout as exactly what the map's
placement gives back from those fractions, stamped with the map, its placement and its picture, as the Rooms tab's
commit of an untouched Map placements room is. A floor with no map in the plan gets its rooms in the saved layout only,
unstamped. Then the open edges (Projects T0389 A215): each a wall barrier of material "open", 0 dB, with no rail, as
the Open edges tool writes it, through the fabric's own spatial update; they replace the open edges that the floors
named in the list held before. Then the walls (Projects T0389 A219): each a signal wall with its id, its material
(brick, concrete, metal or custom) and its loss in dB, through the same spatial update, so a wall whose id the fabric
holds is replaced. `remove_walls` takes away each wall that it names by id, so a later import can drop a wall that an
earlier one wrote. Every other wall stays. Then the devices' pins (`lights`, Projects T0389 A223): each light, fan,
sensor or lock goes to its spot in metres on its floor, through the model's own setter, as the lights map's drag places
it, with its looks and its height as they were, on the drag's own licence condition. Each entity must exist in Home
Assistant and each floor in the saved layout or the plan. `remove_lights` (Projects T0389 A230) takes away each pin
that it names, as the panel's un-place does, on the same condition, also for an entity that Home Assistant no longer
holds. A name with no pin is reported, and the plan may not place and remove one device. Last, Live Aboard's file (`house3d`): the doors, windows and
doorways (`openings`), the pieces (`pieces`, stairs and furniture) and each light's own entry (`lights`: its kind,
height or run, as the Heights tool stores it), through house3d_store.apply_edit and the store's own write, so each entry
passes the checks of the 3D editor's Save, and with the editor's own conditions: Live Aboard on and PadSpan Pro. A dry
run checks the file, the 3D entries included, and counts what each step would change, and writes nothing.
"""

from __future__ import annotations

import base64
import json
import math
import re
from pathlib import Path
from typing import Any

import voluptuous as vol

from . import fabric_truth
from .const import DATA_CALIBRATION, DATA_FABRIC, DATA_MAPS, DATA_MODEL, DOMAIN

PLACEMENT_FIELDS = ("origin_x_m", "origin_y_m", "scale_x_m", "scale_y_m", "rotation_rad", "shear_rad")
MAX_PLAN_BYTES = 2 * 1024 * 1024
# A wall from a plan file: an id that a later import can replace or remove (a barrier's id as Live Aboard's store
# takes it, house3d_store.BARRIER_ID), the Signal walls tool's solid materials (views/maps.js _MAT_ATTEN; open is an
# open edge, its own section) and the tool's range of loss.
WALL_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,40}$")
WALL_MATERIALS = ("brick", "concrete", "metal", "custom")
WALL_LOSS_MAX_DB = 30.0
# Live Aboard's file sections that a plan may set: the 3D editor's doors, windows and doorways, its pieces, and each
# light's own entry (its kind, height or run, as the Heights tool stores it).
HOUSE3D_SECTIONS = ("openings", "pieces", "lights")
# A device that the lights map places, as the panel's placement command takes it (ws_fabric.ws_fabric_light_position_set).
DEVICE_ID = re.compile(r"^(light|fan|binary_sensor|sensor|lock)\.[a-z0-9_]{1,240}$")


class PlanError(ValueError):
    """The plan file cannot be imported as written: its message names the field."""


def _finite(v: Any, where: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
        raise PlanError(f"{where}: a finite number is needed")
    return float(v)


def parse_plan(raw: Any) -> dict[str, Any]:
    """The plan file's content, checked field by field, with each number as a float. Raises PlanError."""
    if not isinstance(raw, dict):
        raise PlanError("the plan file holds no JSON object")
    plan: dict[str, Any] = {"erase_calibration": bool(raw.get("erase_calibration", False)),
                            "move": {}, "maps": [], "floors": [], "rooms": {}}
    for fl, m in (raw.get("move") or {}).items():
        if not isinstance(m, list) or len(m) != 6:
            raise PlanError(f"move.{fl}: six numbers a, b, c, d, e, f are needed")
        plan["move"][str(fl)] = [_finite(v, f"move.{fl}") for v in m]
    for i, m in enumerate(raw.get("maps") or []):
        if not isinstance(m, dict) or not str(m.get("floor_id") or ""):
            raise PlanError(f"maps[{i}]: a floor_id is needed")
        p = m.get("placement")
        if not isinstance(p, dict):
            raise PlanError(f"maps[{i}].placement: an object is needed")
        place = {k: _finite(p.get(k, 0.0), f"maps[{i}].placement.{k}") for k in PLACEMENT_FIELDS}
        if place["scale_x_m"] <= 0 or place["scale_y_m"] <= 0:
            raise PlanError(f"maps[{i}].placement: both scales must be above 0")
        entry = {"map_id": str(m.get("map_id") or ""), "floor_id": str(m["floor_id"]),
                 "name": str(m.get("name") or "Imported map"), "image": str(m.get("image") or ""),
                 "placement": place, "stack": None}
        # A kept map whose entry names a name takes it (Projects T0389 A222). A new map is added with its name.
        entry["rename"] = str(m.get("name") or "").strip() if entry["map_id"] else ""
        stk = m.get("stack")
        if stk is not None:
            if not isinstance(stk, dict):
                raise PlanError(f"maps[{i}].stack: an object is needed")
            entry["stack"] = {k: _finite(stk[k], f"maps[{i}].stack.{k}") for k in ("z_level", "ceiling_height_m")
                              if k in stk}
            if "z_level" in entry["stack"]:
                if entry["stack"]["z_level"] != int(entry["stack"]["z_level"]):
                    raise PlanError(f"maps[{i}].stack.z_level: a whole number is needed")
                entry["stack"]["z_level"] = int(entry["stack"]["z_level"])
        if not entry["map_id"] and not entry["image"]:
            raise PlanError(f"maps[{i}]: a map_id to keep or an image for a new map is needed")
        plan["maps"].append(entry)
    for i, f in enumerate(raw.get("floors") or []):
        if not isinstance(f, dict) or not str(f.get("id") or ""):
            raise PlanError(f"floors[{i}]: an id is needed")
        entry = {"id": str(f["id"])}
        for k in ("base_elevation_m", "floor_to_floor_m"):
            if k in f:
                entry[k] = _finite(f[k], f"floors[{i}].{k}")
        plan["floors"].append(entry)
    for fl, rooms in (raw.get("rooms") or {}).items():
        if not isinstance(rooms, dict):
            raise PlanError(f"rooms.{fl}: an object of room outlines is needed")
        out: dict[str, list[list[float]]] = {}
        for name, pts in rooms.items():
            if not str(name).strip() or not isinstance(pts, list) or len(pts) < 3:
                raise PlanError(f"rooms.{fl}.{name}: three or more points are needed")
            out[str(name).strip()] = [[_finite(p[0], f"rooms.{fl}.{name}"), _finite(p[1], f"rooms.{fl}.{name}")]
                                      for p in pts if isinstance(p, (list, tuple)) and len(p) == 2]
            if len(out[str(name).strip()]) != len(pts):
                raise PlanError(f"rooms.{fl}.{name}: each point is [x, y]")
        plan["rooms"][str(fl)] = out
    names = [n for rooms in plan["rooms"].values() for n in rooms]
    if len(names) != len(set(names)):
        raise PlanError("rooms: a room name may stand on one floor only")
    plan["open_edges"] = []
    for i, e in enumerate(raw.get("open_edges") or []):
        pts = e.get("points_m") if isinstance(e, dict) else None
        if not isinstance(pts, list) or len(pts) != 2 or not all(isinstance(p, (list, tuple)) and len(p) == 2
                                                                  for p in pts):
            raise PlanError(f"open_edges[{i}]: two points [x, y] are needed")
        if not str(e.get("floor_id") or "") or not str(e.get("name") or "").strip():
            raise PlanError(f"open_edges[{i}]: a floor_id and a name are needed")
        plan["open_edges"].append({
            "id": str(e.get("id") or ""), "name": str(e["name"]).strip(), "floor_id": str(e["floor_id"]),
            "material": "open", "attenuation_dbm": 0.0, "rail": "none",
            "points_m": [[_finite(p[0], f"open_edges[{i}]"), _finite(p[1], f"open_edges[{i}]")] for p in pts]})
    plan["walls"] = []
    for i, w in enumerate(raw.get("walls") or []):
        pts = w.get("points_m") if isinstance(w, dict) else None
        if not isinstance(pts, list) or len(pts) < 2 or not all(isinstance(p, (list, tuple)) and len(p) == 2
                                                                for p in pts):
            raise PlanError(f"walls[{i}]: two or more points [x, y] are needed")
        if not WALL_ID.fullmatch(str(w.get("id") or "")):
            raise PlanError(f"walls[{i}]: an id of 1 to 40 letters, digits or _ . : - is needed, so a later import "
                            "can replace it")
        if not str(w.get("floor_id") or "") or not str(w.get("name") or "").strip():
            raise PlanError(f"walls[{i}]: a floor_id and a name are needed")
        material = str(w.get("material") or "").strip().lower()
        if material not in WALL_MATERIALS:
            raise PlanError(f"walls[{i}]: material must be one of {', '.join(WALL_MATERIALS)}")
        if "attenuation_dbm" not in w:
            raise PlanError(f"walls[{i}]: attenuation_dbm is needed, the wall's loss in dB")
        loss = _finite(w["attenuation_dbm"], f"walls[{i}].attenuation_dbm")
        if not 0.0 <= loss <= WALL_LOSS_MAX_DB:
            raise PlanError(f"walls[{i}]: attenuation_dbm must lie from 0 to {WALL_LOSS_MAX_DB:g}")
        plan["walls"].append({"id": str(w["id"]), "name": str(w["name"]).strip(), "floor_id": str(w["floor_id"]),
                              "material": material, "attenuation_dbm": loss,
                              "points_m": [[_finite(p[0], f"walls[{i}]"), _finite(p[1], f"walls[{i}]")] for p in pts]})
    if len({w["id"] for w in plan["walls"]}) != len(plan["walls"]):
        raise PlanError("walls: each id may stand once")
    plan["remove_walls"] = [str(v) for v in raw.get("remove_walls") or []]
    if not all(WALL_ID.fullmatch(v) for v in plan["remove_walls"]):
        raise PlanError("remove_walls: each id is 1 to 40 letters, digits or _ . : -")
    h3 = raw.get("house3d") or {}
    if not isinstance(h3, dict) or set(h3) - set(HOUSE3D_SECTIONS):
        raise PlanError("house3d: only openings, pieces and lights")
    for k in HOUSE3D_SECTIONS:
        if not isinstance(h3.get(k, {}), dict):
            raise PlanError(f"house3d.{k}: an object of entries is needed")
    plan["house3d"] = {k: dict(h3[k]) for k in HOUSE3D_SECTIONS if h3.get(k)}
    lights = raw.get("lights")
    if lights is None:
        lights = {}
    if not isinstance(lights, dict):
        raise PlanError("lights: an object of entity ids is needed")
    plan["lights"] = {}
    for eid, e in lights.items():
        eid = str(eid)
        if not DEVICE_ID.fullmatch(eid):
            raise PlanError(f"lights.{eid[:60]}: a light, fan, binary_sensor, sensor or lock entity id is needed")
        if not isinstance(e, dict):
            raise PlanError(f"lights.{eid}: an object with x_m, y_m and floor_id is needed")
        x, y = _finite(e.get("x_m"), f"lights.{eid}.x_m"), _finite(e.get("y_m"), f"lights.{eid}.y_m")
        if not str(e.get("floor_id") or ""):
            raise PlanError(f"lights.{eid}: a floor_id is needed")
        plan["lights"][eid] = {"x_m": x, "y_m": y, "floor_id": str(e["floor_id"])}
    gone = raw.get("remove_lights")
    if gone is None:
        gone = []
    if not isinstance(gone, list):
        raise PlanError("remove_lights: a list of entity ids is needed")
    plan["remove_lights"] = [str(v) for v in gone]
    for eid in plan["remove_lights"]:
        if not DEVICE_ID.fullmatch(eid):
            raise PlanError(f"remove_lights.{eid[:60]}: a light, fan, binary_sensor, sensor or lock entity id is needed")
        if eid in plan["lights"]:
            raise PlanError(f"remove_lights.{eid}: the plan also places it in lights")
    return plan


async def _house3d_store(hass: Any) -> Any:
    """Live Aboard's store, on the 3D editor's own conditions: Live Aboard on, and PadSpan Pro."""
    from .engine.padspan_engine.house3d_store import async_get_store, enabled  # noqa: PLC0415
    from .ws_common import _tier_at_least  # noqa: PLC0415

    if not enabled(hass):
        raise PlanError("house3d: Live Aboard is off (Settings → Atlas → Live Aboard)")
    if not _tier_at_least(hass, "pro"):
        raise PlanError("house3d: Live Aboard's editing needs PadSpan Pro")
    return await async_get_store(hass)


def _apply(m: list[float], x: float, y: float) -> tuple[float, float]:
    a, b, c, d, e, f = m
    return (round(a * x + b * y + c, 4), round(d * x + e * y + f, 4))


def move_placed(fabric_data: dict[str, Any], moves: dict[str, list[float]]) -> dict[str, int]:
    """Move each receiver, pinned beacon, light and wall on a floor in `moves` by its affine map, in place. Each entry
    keeps every other field. Returns the count moved of each kind."""
    counts = {"receivers": 0, "beacons": 0, "lights": 0, "walls": 0}
    for key, kind in (("scanner_positions_m", "receivers"), ("beacon_positions_m", "beacons"),
                      ("light_positions_m", "lights")):
        for pos in (fabric_data.get(key) or {}).values():
            m = moves.get(str((pos or {}).get("floor_id") or "")) if isinstance(pos, dict) else None
            if m is None or not isinstance(pos.get("x_m"), (int, float)) or not isinstance(pos.get("y_m"), (int, float)):
                continue
            pos["x_m"], pos["y_m"] = _apply(m, float(pos["x_m"]), float(pos["y_m"]))
            counts[kind] += 1
    for bar in fabric_data.get("rf_barriers_m") or []:
        m = moves.get(str((bar or {}).get("floor_id") or "")) if isinstance(bar, dict) else None
        if m is None:
            continue
        bar["points_m"] = [list(_apply(m, float(p[0]), float(p[1]))) for p in bar.get("points_m") or []]
        counts["walls"] += 1
    return counts


# How far outside a moving room's outline a thing may stand and still go with the room: a pin or a wall drawn on the
# room's edge.
ON_EDGE_M = 0.05


def carry_with_rooms(fabric_data: dict[str, Any], cal_data: dict[str, Any] | None,
                     moved: dict[str, dict[str, str]]) -> dict[str, int]:
    """Give each moving room's new floor, in place, to each receiver, pinned beacon, light and calibration point on the
    room's old floor that stands inside the room or on its edge, and to each wall there whose points all do. A
    calibration point keeps its map, because a point never moves to another picture (calibration_store's
    async_remap_from_metres). The room's outline comes from `fabric_data`, so this runs before the shape leaves the old
    floor. `moved` is {room: {"from": old floor, "to": new floor}}. Returns the count of each kind."""
    counts = {"receivers": 0, "beacons": 0, "lights": 0, "walls": 0, "calibration_points": 0}
    for room, mv in moved.items():
        geo = (((fabric_data.get("floors") or {}).get(mv["from"]) or {}).get("rooms") or {}).get(room)

        def _in(p: Any, geo: Any = geo) -> bool:
            try:
                d = fabric_truth.room_distance_m(geo, float(p[0]), float(p[1]))
            except (TypeError, ValueError, IndexError):
                return False
            return d is not None and d <= ON_EDGE_M

        def _on_old_floor(rec: Any, old: str = mv["from"]) -> bool:
            return isinstance(rec, dict) and str(rec.get("floor_id") or "") == old

        for key, kind in (("scanner_positions_m", "receivers"), ("beacon_positions_m", "beacons"),
                          ("light_positions_m", "lights")):
            for pos in (fabric_data.get(key) or {}).values():
                if _on_old_floor(pos) and _in((pos.get("x_m"), pos.get("y_m"))):
                    pos["floor_id"] = mv["to"]
                    counts[kind] += 1
        for bar in fabric_data.get("rf_barriers_m") or []:
            pts = bar.get("points_m") if isinstance(bar, dict) else None
            if _on_old_floor(bar) and pts and all(_in(p) for p in pts):
                bar["floor_id"] = mv["to"]
                counts["walls"] += 1
        for pt in (cal_data or {}).get("points") or []:
            if _on_old_floor(pt) and _in((pt.get("x_m"), pt.get("y_m"))):
                pt["floor_id"] = mv["to"]
                counts["calibration_points"] += 1
    return counts


def room_bounds_on_map(mdl: Any, map_id: str, rooms: dict[str, list[list[float]]]) -> dict[str, dict[str, Any]]:
    """Each room's outline as fractions of the map's image, through its placement: the map's own room shapes. A room
    that reaches beyond the picture cannot be one of its shapes, because a stored fraction lies between 0 and 1."""
    out: dict[str, dict[str, Any]] = {}
    for room, pts in rooms.items():
        fr = [mdl.metres_to_map_frac(float(x), float(y), map_id) for x, y in pts]
        if any(f is None for f in fr):
            raise PlanError(f"room {room}: map {map_id} has no placement to carry it")
        if any(not (-1e-6 <= v <= 1 + 1e-6) for f in fr for v in f):
            raise PlanError(f"room {room}: reaches beyond the picture of map {map_id}")
        out[room] = {"type": "poly", "points": [[round(min(1.0, max(0.0, f[0])), 6),
                                                 round(min(1.0, max(0.0, f[1])), 6)] for f in fr]}
    return out


def resolve_config_file(config_dir: str, rel: str) -> Path:
    """A file's path, which must lie under the config folder: the plan file, or a new map's image."""
    base = Path(config_dir).resolve()
    path = (base / rel).resolve()
    if base not in path.parents or not path.is_file():
        raise PlanError(f"{rel}: no file of that name under the config folder")
    return path


def _png_size(raw: bytes) -> tuple[int, int]:
    if raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
        raise PlanError("a map image must be a PNG file")
    return int.from_bytes(raw[16:20], "big"), int.from_bytes(raw[20:24], "big")


async def async_house_import(hass: Any, plan: dict[str, Any], dry_run: bool = False) -> dict[str, Any]:
    """Run the plan's steps through PadSpan's stores. Returns what each step did, or would do on a dry run."""
    from .ws_fabric import async_write_measured_transform  # noqa: PLC0415 - the panel's Measure write

    dom = hass.data.get(DOMAIN, {})
    cal, fab, mdl, ms = dom.get(DATA_CALIBRATION), dom.get(DATA_FABRIC), dom.get(DATA_MODEL), dom.get(DATA_MAPS)
    if not (cal and fab and mdl and ms):
        raise PlanError("PadSpan has not finished loading")
    for m in plan["maps"]:
        if m["map_id"] and not ms.get_map(m["map_id"]):
            raise PlanError(f"map {m['map_id']}: no such map")
    images: dict[str, tuple[bytes, int, int]] = {}
    for m in plan["maps"]:
        if m["image"]:
            path = resolve_config_file(hass.config.config_dir, m["image"])
            raw = await hass.async_add_executor_job(path.read_bytes)
            images[m["image"]] = (raw, *_png_size(raw))
    current_rooms = {fl: sorted((fab.data.get("floors", {}).get(fl, {}) or {}).get("rooms") or {})
                     for fl in plan["rooms"]}
    # A room that the saved layout holds on another floor than the plan's moves (Projects T0389 A217).
    moved = {room: {"from": old, "to": fl} for fl, rooms in plan["rooms"].items() for room in rooms
             if (old := fab._find_room_floor(room)) is not None and old != fl}
    report: dict[str, Any] = {
        "dry_run": dry_run,
        "calibration_points": len((cal.data or {}).get("points") or []) if plan["erase_calibration"] else 0,
        "moved": move_placed(json.loads(json.dumps(fab.data)), plan["move"]),
        "maps_kept": [m["map_id"] for m in plan["maps"] if m["map_id"]],
        "maps_new_image": [{"map_id": m["map_id"], "size": images[m["image"]][1:]}
                           for m in plan["maps"] if m["map_id"] and m["image"]],
        "maps_added": [{"name": m["name"], "floor_id": m["floor_id"], "size": images[m["image"]][1:]}
                       for m in plan["maps"] if not m["map_id"]],
        "floors": plan["floors"],
        "rooms_removed": {fl: [r for r in current_rooms[fl] if r not in plan["rooms"][fl] and r not in moved]
                          for fl in plan["rooms"]},
        "rooms_moved": moved,
        "carried": carry_with_rooms(json.loads(json.dumps(fab.data)),
                                    json.loads(json.dumps(cal.data or {})) if moved else None, moved),
        "rooms_written": {fl: sorted(rooms) for fl, rooms in plan["rooms"].items()},
        "rooms_on_map": {fl: next((m["map_id"] or f"new map {m['name']}" for m in plan["maps"]
                                   if m["floor_id"] == fl), None) for fl in plan["rooms"]},
        "stacks": {m["map_id"] or m["name"]: m["stack"] for m in plan["maps"] if m["stack"]},
        "maps_renamed": {m["map_id"]: m["rename"] for m in plan["maps"] if m["rename"]},
    }
    edge_floors = {e["floor_id"] for e in plan["open_edges"]}
    old_open = [str(b.get("id")) for b in fab.data.get("rf_barriers_m") or []
                if str(b.get("floor_id") or "") in edge_floors and str(b.get("material") or "").strip().lower() == "open"]
    report["open_edges"] = {fl: sum(1 for e in plan["open_edges"] if e["floor_id"] == fl) for fl in sorted(edge_floors)}
    report["open_edges_replaced"] = len(old_open)
    held = {str(b.get("id")) for b in fab.data.get("rf_barriers_m") or [] if isinstance(b, dict)}
    wall_floors = sorted({w["floor_id"] for w in plan["walls"]})
    report["walls"] = {fl: sum(1 for w in plan["walls"] if w["floor_id"] == fl) for fl in wall_floors}
    report["walls_replaced"] = sum(1 for w in plan["walls"] if w["id"] in held)
    walls_gone = [i for i in plan["remove_walls"] if i in held and i not in {w["id"] for w in plan["walls"]}]
    report["walls_removed"] = len(walls_gone)
    walls_norm = [fab._norm_barrier(dict(w)) for w in plan["walls"]]
    if any(b is None for b in walls_norm):
        raise PlanError("walls: a wall needs a name of at most 200 characters and 2 to 1,000 points")
    store3d = None
    if plan["house3d"]:
        from .engine.padspan_engine.house3d_store import EditError, NewerFile, apply_edit  # noqa: PLC0415
        store3d = await _house3d_store(hass)
        try:
            apply_edit(store3d.data, plan["house3d"])          # the editor's checks, on a copy: nothing is written
        except (EditError, NewerFile) as err:
            raise PlanError(f"house3d: {err}") from err
        report["house3d"] = {k: len(v) for k, v in plan["house3d"].items()}
    pins_gone: list[str] = []
    if plan["lights"] or plan["remove_lights"]:
        from . import ws_common  # noqa: PLC0415
        from .licence import placement_tier  # noqa: PLC0415
        if not ws_common._tier_at_least(hass, placement_tier()):
            raise PlanError("lights: placing a device needs the licence that the lights map's placement needs")
        floors_known = set(fab.data.get("floors") or {}) | {f["id"] for f in plan["floors"]}
        for eid, e in plan["lights"].items():
            if hass.states.get(eid) is None:
                raise PlanError(f"lights.{eid}: Home Assistant has no such entity")
            if e["floor_id"] not in floors_known:
                raise PlanError(f"lights.{eid}: no floor {e['floor_id']}")
        placed_before = mdl.light_positions_m()
        report["lights"] = {"moved": sorted(e for e in plan["lights"] if e in placed_before),
                            "placed": sorted(e for e in plan["lights"] if e not in placed_before)}
        if plan["remove_lights"]:
            # A pin taken away as the panel's un-place takes it (ws_fabric_light_remove), also for an entity that
            # Home Assistant no longer holds. An id with no pin is named, and nothing is done for it.
            pins_gone = sorted(e for e in plan["remove_lights"] if e in placed_before)
            report["lights"]["removed"] = pins_gone
            report["lights"]["not_placed"] = sorted(e for e in plan["remove_lights"] if e not in placed_before)
    if dry_run:
        return report
    if plan["erase_calibration"]:
        await cal.async_clear_all()
    if plan["move"]:
        move_placed(fab.data, plan["move"])
        await fab.store.async_save(fab.data)
    for m in plan["maps"]:
        if not m["map_id"]:
            continue
        if m["image"]:
            # As the panel's Replace Image: the new picture, then the model's own recompute. A picture of another
            # shape leaves the map with no placement, and the measured write then gives it the plan's.
            raw, w, h = images[m["image"]]
            updated = await ms.async_replace_image(m["map_id"], base64.b64encode(raw).decode("ascii"), w, h, None,
                                                   skip_frac_renorm=True)
            await mdl.async_recompute_transform_for_map(m["map_id"], updated, ms)
        if not mdl.map_transform(m["map_id"]):
            await async_write_measured_transform(hass, m["map_id"], {**m["placement"], "floor_id": m["floor_id"]})
            continue
        res = await mdl.async_reanchor_map(m["map_id"], ms.get_map(m["map_id"]), cal, **m["placement"])
        if not res.get("ok"):
            raise PlanError(f"map {m['map_id']}: placement refused, {res.get('error')}")
    new_ids = []
    for m in plan["maps"]:
        if m["map_id"]:
            continue
        raw, w, h = images[m["image"]]
        info = await ms.async_add_map(m["name"], Path(m["image"]).name, "image/png", w, h,
                                      base64.b64encode(raw).decode("ascii"), m["floor_id"])
        await async_write_measured_transform(hass, info["id"], {**m["placement"], "floor_id": m["floor_id"]})
        new_ids.append(info["id"])
    report["maps_added_ids"] = new_ids
    added = iter(new_ids)
    ids = [m["map_id"] or next(added) for m in plan["maps"]]
    for m, mid in zip(plan["maps"], ids):
        if m["stack"]:
            await ms.async_update_map(mid, stack=dict(m["stack"]))
        if m["rename"]:
            await ms.async_update_map(mid, name=m["rename"])
    map_for_floor: dict[str, str] = {}
    for m, mid in zip(plan["maps"], ids):
        map_for_floor.setdefault(m["floor_id"], mid)
    # Every floor's room shapes before any room is written: a room beyond its map's picture stops the import with the
    # rooms as they were.
    bounds = {fl: room_bounds_on_map(mdl, map_for_floor[fl], rooms)
              for fl, rooms in plan["rooms"].items() if fl in map_for_floor}
    if plan["floors"]:
        await mdl.async_set_floor_elevations(plan["floors"])
    if moved:
        # What stands in a moving room takes the new floor while the old outline is still there. Then the fabric's own
        # removal takes the shape off the old floor, and only the shape: ModelStore.async_remove_room also deletes the
        # room's settings and takes its receivers' room. The settings and the receivers' room take the new floor.
        carried = carry_with_rooms(fab.data, cal.data, moved)
        for room, mv in moved.items():
            res = await fab.async_remove_room(room)
            if not res.get("ok"):
                raise PlanError(f"room {room}: its shape could not leave {mv['from']}, {res.get('error')}")
            meta = (mdl.data.get("room_meta") or {}).get(room)
            if isinstance(meta, dict):
                meta["floor_id"] = mv["to"]
            for rx in (mdl.data.get("scanners") or {}).values():
                if isinstance(rx, dict) and rx.get("room") == room:
                    rx["floor_id"] = mv["to"]
        await fab.store.async_save(fab.data)
        await mdl.store.async_save(mdl.data)
        if carried["calibration_points"]:
            await cal.store.async_save(cal.data)
            cal.rf_points_changed()
    for fl, rooms in plan["rooms"].items():
        for room in report["rooms_removed"][fl]:
            await mdl.async_remove_room(room)
        mid = map_for_floor.get(fl)
        stamp: dict[str, Any] = {}
        placed: dict[str, dict] = {}
        if mid:
            await ms.async_update_map(mid, room_bounds=bounds[fl])
            # The Map placements layout, through the one sanctioned conversion that the Rooms tab's candidate comes
            # from, so the saved room is exactly the untouched placement room that its stamp claims.
            placed = fabric_truth.rooms_from_transforms([ms.get_map(mid)], mdl)
            stamp = {"source_map_id": mid,
                     "source_transform": fabric_truth.placement_snapshot(mdl.map_transform(mid)),
                     "source_image": fabric_truth.image_identity(ms.get_map(mid))}
        for room, pts in rooms.items():
            if mid:
                pts = placed[room]["points_m"]
            res = await fab.async_correct_room(fl, room, {"type": "poly", "points_m": pts}, **stamp)
            if not res.get("ok"):
                raise PlanError(f"room {room} on {fl}: {res.get('error')}")
    if plan["open_edges"]:
        norm = [fab._norm_barrier(dict({k: v for k, v in e.items() if k != "id" or v})) for e in plan["open_edges"]]
        if any(b is None for b in norm):
            raise PlanError("open_edges: a wall needs a name of at most 200 characters and 2 to 1,000 points")
        await fab.async_spatial_update(set_barriers=norm,
                                       remove_barrier_ids=[i for i in old_open if i not in {b["id"] for b in norm}],
                                       op="open_edges")
    if walls_norm or walls_gone:
        await fab.async_spatial_update(set_barriers=walls_norm, remove_barrier_ids=walls_gone, op="walls")
    # Each device's pin, as the lights map's drag sets it: the new spot, its looks and its height as they were.
    for eid, e in plan["lights"].items():
        old = mdl.light_positions_m().get(eid) or {}
        await mdl.async_set_light_position_m(
            eid, e["x_m"], e["y_m"], e["floor_id"], color=str(old.get("color") or ""), shape=str(old.get("shape") or ""),
            rotation=float(old.get("rotation") or 0.0), width_cm=old.get("width_cm"), height_cm=old.get("height_cm"),
            margin_cm=old.get("margin_cm"), label=str(old.get("label") or ""))
    for eid in pins_gone:
        await mdl.async_remove_light_position_m(eid)
    if store3d is not None:
        from .engine.padspan_engine.house3d_store import apply_edit  # noqa: PLC0415
        async with store3d.lock:
            if not await store3d.async_write(apply_edit(store3d.data, plan["house3d"])):
                raise PlanError("house3d: could not save Live Aboard's file; nothing in it changed")
    for map_dict in ms.list_maps():
        await mdl.async_rederive_map_fracs(map_dict["id"], map_dict)
        await cal.async_remap_from_metres(map_dict["id"])
    await ms.store.async_save(ms.data)
    return report


HOUSE_IMPORT_FIELDS = {
    vol.Required("file"): vol.All(vol.Coerce(str), vol.Length(min=1)),
    vol.Optional("dry_run", default=True): bool,
}


def register_services(hass: Any) -> None:
    """padspan_ha.house_import, admin only, with a response. A dry run is the default, so a call writes only when it
    says dry_run: false."""
    from homeassistant.exceptions import HomeAssistantError  # noqa: PLC0415

    from .ws_capture import _require_admin  # noqa: PLC0415

    async def _import(call) -> dict[str, Any]:
        await _require_admin(hass, call)
        try:
            path = resolve_config_file(hass.config.config_dir, call.data["file"])
            if path.stat().st_size > MAX_PLAN_BYTES:
                raise PlanError("the plan file is larger than 2 MB")
            text = await hass.async_add_executor_job(path.read_text, "utf-8")
            plan = parse_plan(json.loads(text))
            return await async_house_import(hass, plan, dry_run=bool(call.data.get("dry_run", True)))
        except (PlanError, json.JSONDecodeError) as err:
            raise HomeAssistantError(str(err)) from err

    try:
        from homeassistant.core import SupportsResponse  # noqa: PLC0415
        kw: dict[str, Any] = {"supports_response": SupportsResponse.OPTIONAL}
    except ImportError:
        kw = {}
    hass.services.async_register(DOMAIN, "house_import", _import, schema=vol.Schema(HOUSE_IMPORT_FIELDS), **kw)
