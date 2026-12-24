# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The commands that write Live Aboard's file (house3d_store.py): the engine's part of the legacy module
`ws_house3d.py`.

- house3d_clear: admin only, refused while the feature is off and below Pro
  (as if off), and takes an automatic backup of the file first. No backup, no
  clear. A file that was never written has nothing to clear: no backup, no
  write. With only="pieces" it is "Remove all furniture" (P2): every piece
  goes and every other section stays; no furniture, nothing to remove.
- house3d_edit: the 3D editor's Save (P1 part C, P2 Furnish): its whole
  draft — doors and windows drawn on walls, a barrier's hinge, swing, sill
  and head, 3D-only heights of lights and other devices, and furniture —
  checked, then written in one
  store write, or not at all. The light-placement gate (ws_fabric: any user,
  no admin, at the paid tier), inside the Pro-only feature: refused while off
  and below Pro, as if off. The first Save creates the file; from then on
  backups carry it. heights_set names the devices whose height the Save
  writes here because they have no placement record (live_aboard_draft.js
  splitSave): the newest height each has, so one a removed record had made
  out of date in this file (fabric_store "light_heights_gone") counts again
  once the file holds it, and the answer says which are still out of date.

A file that is there but cannot be read is never shown as empty or written
over: the commands answer read_failed until a read succeeds. The two that
write leave a newer PadSpan's file alone (house3d_newer). A write counts only
once the file reads back as written (save_failed otherwise, with nothing
changed), and the writes take turns (House3dStore.lock).

Each handler is the body of the legacy websocket handler of the same command (commands.py). The legacy file keeps
what the bridge needs: each command's schema and its access rule. It also keeps the read house3d_get, which the
topic `house3d` replaces.
"""

from __future__ import annotations

from typing import Any

from .backups import _auto_backup
from .command_registry import CommandError, command
from .const import DATA_FABRIC, DATA_MODEL, DOMAIN, HOUSE3D_STORE_KEY
from .context import Engine
from .house3d_library import carried_over, without_tokens
from .house3d_store import (EDIT_SECTIONS, NEWER_MESSAGE, EditError, House3dStore, NewerFile, ReadFailed,
                            apply_edit, async_get_store, empty, enabled, without_pieces, writable)
from .licence import hass_addon_allowed, hass_tier_at_least

OFF_CODE = "house3d_off"
OFF_MESSAGE = "Live Aboard is off. Turn it on in Settings → Atlas → Live Aboard."
# Below Pro the 3D house is as if off, whatever the switch says; the message
# says what would bring it back (editions.js: a gate is never a dead end).
PRO_MESSAGE = ("Live Aboard (experimental) needs PadSpan Pro. Enter a key in Settings → Features "
               "→ PadSpan licence, or get one at https://padspan.traks.ca/#pro")
READ_CODE = "read_failed"
READ_MESSAGE = "Could not read Live Aboard's file. Nothing was changed; try again."
NEWER_CODE = "house3d_newer"


async def _loaded_store(engine: Engine) -> House3dStore:
    """The store. A file that cannot be read refuses the command with read_failed."""
    try:
        return await async_get_store(engine)
    except ReadFailed:
        raise CommandError(READ_CODE, READ_MESSAGE) from None


# What Advanced map creation (the maps add-on) saves into the 3D house without PadSpan Pro: what a scan's import
# (live_aboard_import.js: its doors, windows, doorways, furniture and stairs, origin "import"; the stairs read off a
# plan the same) and a photo read (origin "photo": a piece, or a person's figure) bring. Everything else in the 3D
# house is PadSpan Pro's.
MAPS_ORIGINS = ("import", "photo")


def _maps_edit(data: dict, msg: dict) -> bool:
    """Whether a house3d_edit message only saves Advanced map creation's work (MAPS_ORIGINS): openings, and pieces and
    figures that come from a scan or a photo, or remove one that did. Nothing else is in it."""
    if set(k for k in (*EDIT_SECTIONS, "heights_set", "rails_chosen") if k in msg) - {"openings", "pieces", "figures"}:
        return False
    for section in ("pieces", "figures"):
        stored = data.get(section) if isinstance(data.get(section), dict) else {}
        for key, entry in (msg.get(section) or {}).items():
            was = stored.get(key) if isinstance(stored.get(key), dict) else None
            if entry is None:
                if was is not None and was.get("origin") not in MAPS_ORIGINS:
                    return False
            elif not isinstance(entry, dict) or entry.get("origin") not in MAPS_ORIGINS \
                    or (was is not None and was.get("origin") not in MAPS_ORIGINS):
                return False
    return True


@command("padspan_ha/house3d_clear")
async def house3d_clear(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    furniture = msg.get("only") == "pieces"      # "Remove all furniture": the other sections stay
    if not enabled(engine):
        raise CommandError(OFF_CODE, OFF_MESSAGE)
    # Removing all furniture undoes a scan's import too: Advanced map creation's as well as Pro's. The whole house, Pro's.
    if not (hass_tier_at_least(engine, "pro") or (furniture and hass_addon_allowed(engine, "maps"))):
        raise CommandError(OFF_CODE, PRO_MESSAGE)
    store = await _loaded_store(engine)
    async with store.lock:
        if not writable(store.data):
            raise CommandError(NEWER_CODE, NEWER_MESSAGE)
        from .house3d_store import async_file_exists  # noqa: PLC0415
        if (furniture and not store.data["pieces"]) or not await async_file_exists(engine):
            # Never written, or no furniture to remove: nothing to remove. No
            # backup (an empty one would push a real safety backup out of the
            # three kept) and no new file.
            store.data = {**store.data, "pieces": {}} if furniture else empty()   # a cleared house is a new one (its rails chosen)
            return {"cleared": True, "backup_id": None}
        backup_id = await _auto_backup(engine, "Before removing all furniture in Live Aboard" if furniture
                                       else "Before removing everything in Live Aboard", [HOUSE3D_STORE_KEY])
        if not backup_id:
            raise CommandError("backup_failed",
                               "Could not take the safety backup — nothing was removed.")
        # What this house shared to the library stays: the owner tokens are
        # the only way to withdraw it (house3d_library.carried_over).
        # A strip run on a piece stays where it was (without_pieces).
        if not await store.async_write(without_pieces(store.data) if furniture
                                       else carried_over(store.data, empty())):
            raise CommandError("save_failed",
                               "Could not empty Live Aboard's file. Nothing was removed; the safety backup is kept.")
        return {"cleared": True, "backup_id": backup_id}


@command("padspan_ha/house3d_edit")
async def house3d_edit(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Save the 3D editor's draft: {openings, lights, devices, pieces, figures, rooms, floors}, each
    {key: entry to set | None to remove}, and heights_set (see above). Returns
    the whole file."""
    if not enabled(engine):
        raise CommandError(OFF_CODE, OFF_MESSAGE)
    pro = hass_tier_at_least(engine, "pro")
    if not pro and not hass_addon_allowed(engine, "maps"):
        raise CommandError(OFF_CODE, PRO_MESSAGE)
    store = await _loaded_store(engine)
    # Advanced map creation without Pro saves only its own work (a scan's import, a photo read: _maps_edit).
    if not pro and not _maps_edit(store.data, msg):
        raise CommandError(OFF_CODE, PRO_MESSAGE)
    if "figures" in msg:                 # FIGURE's lists (house3d_builders), read off the loop
        from .house3d_builders import async_data  # noqa: PLC0415
        await async_data(engine)
    async with store.lock:
        try:
            new = apply_edit(store.data, {k: msg[k] for k in (*EDIT_SECTIONS, "rails_chosen") if k in msg})
        except NewerFile as err:
            raise CommandError(NEWER_CODE, str(err)) from None
        except EditError as err:
            raise CommandError("invalid", str(err)) from None
        if not await store.async_write(new):
            raise CommandError("save_failed", "Could not save Live Aboard. Nothing was changed.")
        answer = {"data": without_tokens(store.data), "counts": store.counts()}
        if "heights_set" in msg:
            # The file holds them now: only then are they taken off the list.
            answer["light_heights_gone"] = await _heights_back(engine, msg["heights_set"])
        return answer


async def _heights_back(engine: Engine, eids: list[str]) -> list[str]:
    """Take the devices Live Aboard just wrote a height for in its file off
    fabric_store's light_heights_gone (one fabric write, only when one was
    on it); returns the list as it is now."""
    dom = engine.data.get(DOMAIN, {})
    fab = getattr(dom.get(DATA_MODEL), "fabric", None) or dom.get(DATA_FABRIC)
    if fab is None:
        return []
    back = sorted(set(eids) & set(fab.light_heights_gone()))
    if back:
        await fab.async_spatial_update(file_heights_set=back, op="house3d_heights")
    return fab.light_heights_gone()
