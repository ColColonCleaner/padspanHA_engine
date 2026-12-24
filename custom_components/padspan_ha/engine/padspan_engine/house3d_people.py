# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Live Aboard: a person deleted in Home Assistant takes their figure along. The engine's part of the legacy module
`house3d_people.py`.

Plan: docs/IDEA_ATLAS_3D_HOUSE.md ("People": deleting the person or the
figure deletes the recipe). Home Assistant's entity registry says when an
entity is deleted ("entity_registry_updated", action "remove"). For a
person.* entity whose figure is in Live Aboard's file, that figure is taken
out: one write, under the store's lock (House3dStore.lock, which every Save
holds), counted only once the file reads back as written. Nothing else in the
file changes, and a file without that figure is not written at all.

Only that event deletes. A person missing from the states (Home Assistant
starting, a restart, the person integration reloading) is never taken for a
deleted one: nothing here reads the states. A rename (an "update" with a new
entity id) moves the figure to the new id, the same way, so deleting the
person later still takes it.

Deleting the person is the owner's own act, and a figure is personal data, so
this holds whatever the Live Aboard switch says (off, or below Pro): the
recipe goes with the person. What the person carried (settings.atlas_3d_carries,
picked in People & devices) follows them too: moved on a rename, gone on a
delete, in one settings write, and only when they had picks. A house that never wrote the file has none to
read, and then nothing is read or written. A file that cannot be read, or a
newer PadSpan's, is left alone (the People screen still offers Remove).

The event is Home Assistant's, so the bridge listens for it (the legacy file's listener). The 3D file and the setting
are the engine's, so the bridge sends each deleted and each renamed person to the engine with a command of its own:
`padspan_ha/house3d_person_removed` and `padspan_ha/house3d_person_renamed`. No websocket handler has those names,
so no client can send them (tools/conversion/tables/commands-added.json).
"""
from __future__ import annotations

import asyncio
import copy
import logging
from typing import Any

from .command_registry import INVALID, CommandError, command, field_of
from .const import DATA_SETTINGS, DOMAIN
from .context import Engine
from .house3d_store import ReadFailed, async_file_exists, async_get_store, writable

_LOGGER = logging.getLogger(__name__)


def _carries(engine: Engine) -> dict:
    """Who carries what (settings.atlas_3d_carries), as it is now."""
    st = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    c = ((st.data if st else None) or {}).get("atlas_3d_carries")
    return c if isinstance(c, dict) else {}


async def async_carries_follow(engine: Engine, old: str, new_id: str | None) -> bool:
    """What `old` carried (settings.atlas_3d_carries, People & devices)
    follows the person: renamed (new_id), it moves to the new id, unless that
    id has picks of its own, which are kept; deleted (None), it goes. One
    settings write of that key alone, only when something changes. True once
    written."""
    carries = _carries(engine)
    if old not in carries:
        return False
    st = engine.data[DOMAIN][DATA_SETTINGS]
    new = {k: list(v) for k, v in carries.items() if k != old}
    moved = bool(new_id) and new_id not in new
    if moved:
        new[new_id] = list(carries[old])
    await st.async_set(atlas_3d_carries=new)
    _LOGGER.info("Live Aboard: what %s carried is %s", old, f"now {new_id}'s" if moved else "forgotten")
    return True


async def async_forget_person(engine: Engine, entity_id: str) -> bool:
    """Take `entity_id`'s figure out of Live Aboard's file. True once the file
    no longer holds it (written and read back); False when it had none, or
    when it could not be taken out (the file unreadable, a newer PadSpan's,
    or the write failed: the figure stays, and Remove still works)."""
    if not await async_file_exists(engine):
        return False                          # never written: no figure, nothing to read
    try:
        store = await async_get_store(engine)
    except ReadFailed:
        _LOGGER.warning("Live Aboard: %s was deleted, but Live Aboard's file could not be read; "
                        "their figure is still in it", entity_id)
        return False
    async with store.lock:
        figures = store.data.get("figures")
        if not isinstance(figures, dict) or entity_id not in figures or not writable(store.data):
            return False
        new = copy.deepcopy(store.data)
        del new["figures"][entity_id]
        if not await store.async_write(new):
            _LOGGER.error("Live Aboard: %s was deleted, but their figure could not be removed "
                          "(the file was not written)", entity_id)
            return False
    _LOGGER.info("Live Aboard: %s was deleted in Home Assistant; their figure is removed", entity_id)
    return True


async def async_rename_person(engine: Engine, old: str, new_id: str) -> bool:
    """Move `old`'s figure to `new_id` (the person's entity id changed). True
    once written and read back; False when there is nothing to move (no file,
    no figure, or `new_id` already has one: that one is kept) or it could not
    be written (the figure stays under the old id)."""
    if not await async_file_exists(engine):
        return False
    try:
        store = await async_get_store(engine)
    except ReadFailed:
        _LOGGER.warning("Live Aboard: %s was renamed %s, but Live Aboard's file could not be read; "
                        "their figure keeps the old name", old, new_id)
        return False
    async with store.lock:
        figures = store.data.get("figures")
        if (not isinstance(figures, dict) or old not in figures or new_id in figures
                or not writable(store.data)):
            return False
        new = copy.deepcopy(store.data)
        new["figures"][new_id] = new["figures"].pop(old)
        if not await store.async_write(new):
            _LOGGER.error("Live Aboard: %s was renamed %s, but their figure could not be moved "
                          "(the file was not written)", old, new_id)
            return False
    _LOGGER.info("Live Aboard: %s was renamed %s in Home Assistant; their figure moved with them", old, new_id)
    return True


# ── The bridge's two commands ─────────────────────────────────────────────────
REMOVED, RENAMED = "padspan_ha/house3d_person_removed", "padspan_ha/house3d_person_renamed"


def _person(data: dict[str, Any], name: str) -> str:
    """A person's entity id from the command's data. The bridge sends an event of a `person.` entity alone. The
    engine checks the id again, because a command is no proof of what the bridge checked."""
    entity_id = field_of(data, name)
    if not entity_id.startswith("person."):
        raise CommandError(INVALID, f"the field {name} is no entity id of a person")
    return entity_id


async def _figure_and_carries(figure: Any, carries: Any) -> dict[str, bool]:
    """Runs the change of the figure and the change of what the person carried, each to its end. The legacy listener
    ran them as two tasks, so a fault of one did not stop the other. A fault of one then fails the command."""
    done = await asyncio.gather(figure, carries, return_exceptions=True)
    for result in done:
        if isinstance(result, BaseException):
            raise result
    return {"figure": bool(done[0]), "carries": bool(done[1])}


@command(REMOVED)
async def house3d_person_removed(engine: Engine, data: dict[str, Any]) -> dict[str, bool]:
    """A person deleted in Home Assistant: their figure goes, and what they carried is forgotten. The result says
    which of the two was written."""
    entity_id = _person(data, "entity_id")
    return await _figure_and_carries(async_forget_person(engine, entity_id), async_carries_follow(engine, entity_id, None))


@command(RENAMED)
async def house3d_person_renamed(engine: Engine, data: dict[str, Any]) -> dict[str, bool]:
    """A person whose entity id changed in Home Assistant: their figure and what they carried move to the new id.
    The result says which of the two was written."""
    old, entity_id = _person(data, "old_entity_id"), _person(data, "entity_id")
    if old == entity_id:
        raise CommandError(INVALID, f"the old entity id and the new entity id are one id, {old}")
    return await _figure_and_carries(async_rename_person(engine, old, entity_id), async_carries_follow(engine, old, entity_id))
