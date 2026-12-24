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
filled at setup and kept up to date by the same events.

This file is the bridge's part: the listener for Home Assistant's event, and the names by area_id. The stores that
hold a room's name are the engine's, so the engine's file of the same name (engine/padspan_engine/area_rename.py)
holds the rename in each store, with its backup and its log line. The listener sends each rename to the engine, with
a command that only the bridge sends. The Follow alerts' settings stay with the bridge, and the engine asks the bridge
to rename the room in them, with the request `alert_rooms_rename`, whose rule is `rename_in_alerts`.
"""

from __future__ import annotations

import functools
import logging

from homeassistant.core import Event, HomeAssistant, callback as ha_callback

from .const import DOMAIN
from .engine_forward import send
# The engine's part of this module (the engine package's area_rename.py). Each name stays importable from here, for
# the bridge's other files.
from .engine.padspan_engine.area_rename import RENAMED, rename_in_alerts  # noqa: F401
from .quiet_errors import note as _quiet_error

_LOGGER = logging.getLogger(__name__)

_DATA_NAMES = "_area_rename_names"     # {area_id: name}
_DATA_UNSUB = "_area_rename_unsub"


def _area_name(hass: HomeAssistant, area_id: str) -> str | None:
    from homeassistant.helpers import area_registry as ar  # noqa: PLC0415
    area = ar.async_get(hass).async_get_area(area_id)
    return str(area.name) if area is not None else None


@ha_callback
def _on_area_updated(hass: HomeAssistant, event: Event) -> None:
    names = (hass.data.get(DOMAIN) or {}).get(_DATA_NAMES)
    if names is None:
        return
    action, area_id = event.data.get("action"), event.data.get("area_id")
    if not area_id:
        return
    if action == "remove":
        names.pop(area_id, None)
        return
    try:
        new = _area_name(hass, area_id)
    except Exception:  # noqa: BLE001
        _quiet_error("area_rename:lookup")
        return
    if new is None:
        return
    old = names.get(area_id)
    names[area_id] = new
    if action == "update" and old and old != new:
        hass.async_create_task(send(hass, RENAMED, {"old": old, "new": new}))


def async_setup_area_rename(hass: HomeAssistant) -> None:
    """Idempotent across reloads (flood_latch.py's shape: functools.partial
    of an @callback function, so Home Assistant runs it on the loop)."""
    dom = hass.data.setdefault(DOMAIN, {})
    if dom.get(_DATA_UNSUB):
        return
    from homeassistant.helpers import area_registry as ar  # noqa: PLC0415
    dom[_DATA_NAMES] = {a.id: str(a.name) for a in ar.async_get(hass).async_list_areas()}
    dom[_DATA_UNSUB] = hass.bus.async_listen("area_registry_updated", functools.partial(_on_area_updated, hass))


def async_stop_area_rename(hass: HomeAssistant) -> None:
    dom = hass.data.get(DOMAIN) or {}
    unsub = dom.pop(_DATA_UNSUB, None)
    dom.pop(_DATA_NAMES, None)
    if unsub:
        unsub()
