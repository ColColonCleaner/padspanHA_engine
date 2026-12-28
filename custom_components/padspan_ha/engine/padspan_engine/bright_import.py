# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The import of a house from PadSpan Bright: the engine's part of the legacy module `bright_import.py`.

PadSpan Bright is the same product under the domain `padspan_bright`, so its store files have the same form under
another prefix: `<config>/.storage/padspan_bright.<suffix>`. The import copies the house that a person built in Bright
into this install, once, in the legacy order:

    1. No Bright file: the answer nothing_to_import.
    2. The safety backup first, which the engine asks the bridge for. No backup: the answer backup_failed.
    3. A target that holds a floor, a room, a placed light, a wall, a map, a map transform or furniture: the answer
       target_not_empty, with what it holds. The import never merges.
    4. The stores in one transaction of the engine's database (storage/stored.py, replace), then the map pictures,
       then the count for the opt-in report.

The settings file brings only the engine's keys (storage/importer.py, engine_part_of_settings), and the engine's keep
rules apply to them. The bridge keeps the licence keys and the tester record of the live install, and it reloads the
config entry when the answer arrives. The reload starts the engine again, and the engine then reads each store that
the import replaced.

The legacy file keeps the bridge's part: the licence keys and their keep rule, the tester record, and the reload.
"""
from __future__ import annotations

import asyncio
import json
import logging
import shutil
from pathlib import Path
from typing import Any

from . import clock
from .const import (
    DATA_FABRIC,
    DATA_HOUSE3D,
    DATA_MAPS,
    DATA_MODEL,
    DATA_SETTINGS,
    DOMAIN,
    FABRIC_STORE_KEY,
    HOUSE3D_STORE_KEY,
    MAPS_STORE_KEY,
    MODEL_STORE_KEY,
    SETTINGS_STORE_KEY,
)
from .context import Engine
from .quiet_errors import note as _quiet_error
from .storage import stored
from .storage.importer import ImportError_, engine_part_of_settings
from .storage.stored import Store

_LOGGER = logging.getLogger(__name__)


# The source domain — a constant of the PRODUCT, not derived from anything.
# In a generated Bright build this equals DOMAIN and the importer is inert.
BRIGHT_DOMAIN = "padspan_bright"


# The house stores, source suffix → this install's full store key.
HOUSE_STORES: tuple[tuple[str, str], ...] = (
    ("fabric", FABRIC_STORE_KEY),
    ("model", MODEL_STORE_KEY),
    ("maps", MAPS_STORE_KEY),
    ("settings", SETTINGS_STORE_KEY),
    ("house3d", HOUSE3D_STORE_KEY),   # Live Aboard (house3d_store.py); skipped when Bright has none
)


DONE_KEY = "bright_import_done"


def bright_files(engine: Engine) -> dict[str, Path]:
    """The Bright house files that exist on this HA, by suffix. No file while the bridge named no config folder."""
    if BRIGHT_DOMAIN == DOMAIN:
        return {}
    if engine.config_dir is None:
        return {}
    d = engine.config_dir / ".storage"
    out: dict[str, Path] = {}
    for suffix, _ in HOUSE_STORES:
        p = d / f"{BRIGHT_DOMAIN}.{suffix}"
        if p.is_file():
            out[suffix] = p
    return out


def _read_store_file(path: Path) -> Any:
    """The `data` of an HA storage file, or None if it is not one."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return raw.get("data") if isinstance(raw, dict) else None


def target_contents(fabric: dict | None, model: dict | None, maps: dict | None,
                    house3d: dict | None = None) -> list[str]:
    """What this install already holds that an import would collide with —
    empty means the target is empty. Human strings, because the answer is
    shown to the person who has to decide what to do about it. `house3d` is
    Live Aboard's file: its furniture counts too."""
    found: list[str] = []
    fab = fabric or {}
    floors = fab.get("floors") if isinstance(fab.get("floors"), dict) else {}
    rooms = sum(len(f.get("rooms") or {}) for f in floors.values() if isinstance(f, dict))
    if floors:
        found.append(f"{len(floors)} floor{'s' if len(floors) != 1 else ''}")
    if rooms:
        found.append(f"{rooms} room{'s' if rooms != 1 else ''}")
    lights = fab.get("light_positions_m") if isinstance(fab.get("light_positions_m"), dict) else {}
    if lights:
        found.append(f"{len(lights)} placed light{'s' if len(lights) != 1 else ''}")
    walls = fab.get("rf_barriers_m") if isinstance(fab.get("rf_barriers_m"), list) else []
    if walls:
        found.append(f"{len(walls)} wall{'s' if len(walls) != 1 else ''}")
    mdl = model or {}
    geo = mdl.get("room_geometry_m") if isinstance(mdl.get("room_geometry_m"), dict) else {}
    if geo and not rooms:
        found.append(f"{len(geo)} room shape{'s' if len(geo) != 1 else ''} (model)")
    tx = mdl.get("map_transforms") if isinstance(mdl.get("map_transforms"), dict) else {}
    if tx:
        found.append(f"{len(tx)} map transform{'s' if len(tx) != 1 else ''}")
    mp = (maps or {}).get("maps") if isinstance((maps or {}).get("maps"), list) else []
    if mp:
        found.append(f"{len(mp)} map{'s' if len(mp) != 1 else ''}")
    pieces = (house3d or {}).get("pieces")
    if isinstance(pieces, (dict, list)) and pieces:      # a list: a newer PadSpan's file
        found.append(f"{len(pieces)} piece{'s' if len(pieces) != 1 else ''} of furniture")
    return found


def _live(engine: Engine, data_key: str) -> dict | None:
    obj = engine.data.get(DOMAIN, {}).get(data_key)
    d = getattr(obj, "data", None)
    return d if isinstance(d, dict) else None


async def _live_house3d(engine: Engine) -> dict | None:
    """Live Aboard's file as this install holds it: the store in memory once
    something loaded it, else the store's content in the engine's database. Read
    here, never loaded, so an install with the feature off still loads nothing
    (house3d_store.py)."""
    live = _live(engine, DATA_HOUSE3D)
    if live is not None:
        return live
    data = await Store(engine.database, HOUSE3D_STORE_KEY).async_load()
    return data if isinstance(data, dict) else None


async def async_status(engine: Engine) -> dict[str, Any]:
    """What the Health tab shows: is there a Bright house here, has it been
    imported already, and would the target refuse it."""
    files = await asyncio.to_thread(bright_files, engine)
    settings = _live(engine, DATA_SETTINGS) or {}
    out: dict[str, Any] = {
        "available": bool(files),
        "files": sorted(files.keys()),
        "done_at": settings.get(DONE_KEY) or None,
        "target_has": target_contents(_live(engine, DATA_FABRIC), _live(engine, DATA_MODEL), _live(engine, DATA_MAPS),
                                      await _live_house3d(engine)),
        "source": {},
    }
    if files:
        src_fab = await asyncio.to_thread(_read_store_file, files["fabric"]) if "fabric" in files else None
        src_mdl = await asyncio.to_thread(_read_store_file, files["model"]) if "model" in files else None
        src_maps = await asyncio.to_thread(_read_store_file, files["maps"]) if "maps" in files else None
        src_h3 = await asyncio.to_thread(_read_store_file, files["house3d"]) if "house3d" in files else None
        out["source"] = {"has": target_contents(src_fab, src_mdl, src_maps,
                                                src_h3 if isinstance(src_h3, dict) else None)}
    return out


async def async_import(engine: Engine, backup: Any) -> dict[str, Any]:
    """Run the import. `backup(engine, note, store_keys) -> backup_id | None` is
    the ordinary auto-backup (backups._auto_backup), injected so this
    module stays importable without the command layer.

    Returns {"ok": True, ...} or {"ok": False, "error": code, "message": ...}.
    Never raises for the expected refusals.

    The engine reloads nothing. Its answer says "reloading": True, and the bridge
    reloads the config entry when it gets that answer. The reload starts the
    engine again, and the engine then reads each store that the import replaced.
    """
    files = await asyncio.to_thread(bright_files, engine)
    if not files:
        return {"ok": False, "error": "nothing_to_import",
                "message": "No PadSpan Bright data found on this Home Assistant."}

    # 2. Back up first. No snapshot, no import.
    backup_id = await backup(engine, "Before PadSpan Bright import",
                             [key for _, key in HOUSE_STORES])
    if not backup_id:
        return {"ok": False, "error": "backup_failed",
                "message": "Could not take the safety backup — nothing was changed."}

    # 3. Refuse a non-empty target. From the LIVE stores — the truth this
    #    install is running on, not a file that may lag it.
    has = target_contents(_live(engine, DATA_FABRIC), _live(engine, DATA_MODEL), _live(engine, DATA_MAPS),
                          await _live_house3d(engine))
    if has:
        return {"ok": False, "error": "target_not_empty", "target_has": has,
                "message": "This install already holds " + ", ".join(has)
                           + ". Import only runs into an empty house — it never merges."}

    # 4. Store by store, each part into one dict by its store key, then one transaction writes them all.
    imported: list[str] = []
    parts: dict[str, Any] = {}
    live_settings = _live(engine, DATA_SETTINGS) or {}
    for suffix, target_key in HOUSE_STORES:
        src = files.get(suffix)
        if src is None:
            continue
        data = await asyncio.to_thread(_read_store_file, src)
        if not isinstance(data, (dict, list)):
            _LOGGER.warning("Bright import: %s is not a storage file — skipped", src.name)
            continue
        if suffix == "settings" and isinstance(data, dict):
            # The engine's keys alone: each bridge key and each licence key of Bright's file stays out of the engine.
            data = engine_part_of_settings(data)
            if live_settings.get("atlas_default_v1_applied"):
                data["atlas_default_v1_applied"] = True
            if live_settings.get("room_walk_default_v1_applied"):
                data["room_walk_default_v1_applied"] = True
            # The cards' answers, the tips and the version of "what's new", from either
            # side (settings_store.seen_state_kept).
            from .settings_store import live_first_kept, seen_state_kept  # noqa: PLC0415
            data.update(seen_state_kept(live_settings, data))
            data.update(live_first_kept(live_settings, data, from_bright=True))
            data[DONE_KEY] = clock.utcnow().replace(microsecond=0).isoformat()
        if suffix == "house3d":
            # What this house shared to the library stays: its owner tokens
            # are the only way to withdraw it (house3d_library.carried_over).
            from .house3d_library import carried_over as _shared_kept  # noqa: PLC0415
            data = _shared_kept(await _live_house3d(engine), data)
        parts[target_key] = data
        imported.append(suffix)
    # No legacy line: the legacy build wrote each store's file alone. One transaction writes each part here, so a part
    # that a mapper refuses leaves each store as it was. The mapper's text names the store and holds no value from it.
    try:
        stored.replace(engine.database, parts)
    except ImportError_ as err:
        return {"ok": False, "error": "import_failed",
                "message": f"Could not store the PadSpan Bright house, because {err}. Nothing was changed."}

    # Live Aboard's store is loaded on first use and kept in memory, so drop
    # it here and the next use reads the imported store (house3d_store.async_get_store).
    if "house3d" in imported:
        from .const import DATA_HOUSE3D  # noqa: PLC0415
        engine.data.get(DOMAIN, {}).pop(DATA_HOUSE3D, None)

    # The map images: <config>/<domain>/maps from 0.38.143, and under www/
    # before that — a Bright install not yet updated still keeps them there.
    images = 0
    src_dirs = [engine.config_dir / BRIGHT_DOMAIN / "maps",
                engine.config_dir / "www" / BRIGHT_DOMAIN / "maps"]
    from .maps_store import maps_dir_for  # noqa: PLC0415
    dst_dir = maps_dir_for(engine)

    def _copy_images() -> int:
        n = 0
        copied: set[str] = set()
        for src_dir in src_dirs:
            if not src_dir.is_dir():
                continue
            dst_dir.mkdir(parents=True, exist_ok=True)
            for f in src_dir.iterdir():
                # The newer folder is read first and wins a name both have.
                if f.name in copied:
                    continue
                if f.is_file() and f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                    shutil.copy2(f, dst_dir / f.name)
                    copied.add(f.name)
                    n += 1
        return n
    images = await asyncio.to_thread(_copy_images)

    _LOGGER.info("PadSpan Bright import: stores %s, %d map image(s), backup %s — reloading",
                 ", ".join(imported), images, backup_id)
    try:
        from .report import bump as _bump  # noqa: PLC0415
        _bump(engine, "bright_import")
    except Exception:
        _quiet_error("bright_import:import")
        # Opt-in usage counter only — a Bright import that just moved a
        # person's whole house across products must never fail, or even log
        # a scary traceback, because the counter that describes it choked.
        pass

    return {"ok": True, "imported": imported, "images": images,
            "backup_id": backup_id, "reloading": True}
