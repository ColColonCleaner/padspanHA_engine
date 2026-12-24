# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""Live Aboard: a person deleted in Home Assistant takes their figure along.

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

This file is the bridge's part: the listener for Home Assistant's event. The 3D file and the setting are the
engine's, so the engine's file of the same name (engine/padspan_engine/house3d_people.py) holds each rule above. The
listener sends each deleted and each renamed person to the engine, with a command that only the bridge sends.
"""

from __future__ import annotations

import functools
import logging
from typing import Any

from homeassistant.core import HomeAssistant, callback as ha_callback

from .const import DOMAIN
from .engine_forward import send
# The engine's part of this module (the engine package's house3d_people.py). Each name stays importable from here,
# for the bridge's other files.
from .engine.padspan_engine.house3d_people import (  # noqa: F401
    REMOVED,
    RENAMED,
    _carries,
    async_carries_follow,
    async_forget_person,
    async_rename_person,
)

_LOGGER = logging.getLogger(__name__)

_UNSUB = "house3d_people_unsub"     # hass.data[DOMAIN]: the registry listener


@ha_callback
def _on_entity_registry_updated(hass: HomeAssistant, event: Any) -> None:
    """A person deleted in Home Assistant: their figure goes; renamed: it
    moves to the new id (off the loop). The engine does both, for the figure
    and for what the person carried."""
    data = getattr(event, "data", None) or {}
    entity_id, old = data.get("entity_id"), data.get("old_entity_id")
    if not isinstance(entity_id, str) or not entity_id.startswith("person."):
        return
    if data.get("action") == "remove":
        hass.async_create_task(send(hass, REMOVED, {"entity_id": entity_id}))
    elif data.get("action") == "update" and isinstance(old, str) and old.startswith("person.") and old != entity_id:
        hass.async_create_task(send(hass, RENAMED, {"old_entity_id": old, "entity_id": entity_id}))



def async_setup_house3d_people(hass: HomeAssistant) -> None:
    """Idempotent across config-entry reloads (flood_latch.py's shape):
    functools.partial, so Home Assistant finds the @callback and runs the
    listener on the loop."""
    dom = hass.data.setdefault(DOMAIN, {})
    if dom.get(_UNSUB):
        return
    dom[_UNSUB] = hass.bus.async_listen(
        "entity_registry_updated", functools.partial(_on_entity_registry_updated, hass)
    )


def async_stop_house3d_people(hass: HomeAssistant) -> None:
    unsub = (hass.data.get(DOMAIN) or {}).pop(_UNSUB, None)
    if unsub:
        unsub()
