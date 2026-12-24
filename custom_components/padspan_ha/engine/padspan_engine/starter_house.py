# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The house's floors in order: the engine's part of the legacy module `starter_house.py`.

The legacy module makes a rough house from Home Assistant's rooms, and that work stays in the integration's file
until its phase. One function of it is a read that the house model's topic needs: the floors as the panel has them.
"""
from __future__ import annotations

from typing import Any

from .const import DATA_MODEL, DEFAULT_FLOOR_ID, DOMAIN
from .context import Engine
from .quiet_errors import note as _quiet_error


def house_floors(engine: Engine) -> list[dict[str, Any]]:
    """The house's floors in order, as the panel has them (padspan_ha/model_get): Home Assistant's floor registry by
    level, else PadSpan's own list, else the main floor. [{id, name, level}]."""
    floors: list[dict[str, Any]] = []
    try:
        from .ha_views import floor_registry as fr_helper  # noqa: PLC0415
        fr = fr_helper.async_get(engine)
        floors = [{"id": f.floor_id, "name": f.name, "level": getattr(f, "level", None)}
                  for f in sorted(fr.async_list_floors(), key=lambda x: (getattr(x, "level", 0) or 0, x.name))]
    except Exception:  # noqa: BLE001
        _quiet_error("websocket:model_get_floors")
    if not floors:
        mdl = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
        floors = mdl.floors() if mdl else [{"id": DEFAULT_FLOOR_ID, "name": "Main Floor"}]
    return floors
