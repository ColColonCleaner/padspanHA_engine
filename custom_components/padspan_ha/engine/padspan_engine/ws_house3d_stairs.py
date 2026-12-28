# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The floor plans that the stair finder can read: the engine's part of the legacy module `ws_house3d_stairs.py`.

The legacy module asks an AI Task for the staircases on a floor plan, and the engine makes no AI call. So the
module stays with the bridge, and this file holds what reads the engine's own state: the four gates that both
legacy commands share, and the list of the placed floor plans.

One command. house3d_stairs_plans: {"plans": [{map_id, name, floor_id}]}, after the gates. The legacy answer holds
three more fields, `ai_ready`, `message` and `local`, from the state of the AI Task in Home Assistant. The bridge
adds them to this command's result. The legacy file imports each name of this file that it reads, so both sides
read one definition.
"""
from __future__ import annotations

from typing import Any

from .command_registry import CommandError, command
from .const import DATA_MAPS, DATA_MODEL, DATA_SETTINGS, DOMAIN
from .context import Engine
from .house3d_store import enabled
from .licence import hass_addon_allowed
from .ws_house3d import OFF_CODE, OFF_MESSAGE, PRO_MESSAGE

# The master switch over every AI map-building feature (Settings → AI → AI
# map-building research, experimental, 2026-11): off hides the stair finder too.
PLANS_OFF_CODE = "ai_plans_off"
PLANS_OFF_MESSAGE = "AI map-building research is off: turn it on in Settings → AI to read plans."
STAIRS_OFF_CODE = "ai_stairs_off"
STAIRS_OFF_MESSAGE = "Reading stairs off the plans is off: turn on Stairs from your floor plans in Settings → AI."


def _plans(engine: Engine) -> list[dict[str, Any]]:
    """The floor plans that can be read: placed on their floor, with an image."""
    maps = engine.data.get(DOMAIN, {}).get(DATA_MAPS)
    model = engine.data.get(DOMAIN, {}).get(DATA_MODEL)
    if maps is None or model is None:
        return []
    out = []
    for m in maps.list_maps():
        mid = str(m.get("id") or "")
        if not mid or not (m.get("image") or {}).get("filename"):
            continue
        if model.map_frac_to_metres(0.5, 0.5, mid) is None:
            continue
        out.append({"map_id": mid, "name": str(m.get("name") or "")[:80], "floor_id": str(m.get("floor_id") or "")})
    return out


def _gates(engine: Engine) -> None:
    """The gates that both legacy commands share, in the legacy order: the first one that is shut refuses."""
    if not enabled(engine):
        raise CommandError(OFF_CODE, OFF_MESSAGE)
    if not hass_addon_allowed(engine, "maps"):          # PadSpan Pro or Advanced map creation: AI plan reading
        raise CommandError(OFF_CODE, PRO_MESSAGE)
    st = engine.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    if ((st.data if st else {}) or {}).get("ai_plans_enabled") is not True:
        raise CommandError(PLANS_OFF_CODE, PLANS_OFF_MESSAGE)
    if ((st.data if st else {}) or {}).get("ai_stairs_enabled") is not True:
        raise CommandError(STAIRS_OFF_CODE, STAIRS_OFF_MESSAGE)


@command("padspan_ha/house3d_stairs_plans")
async def house3d_stairs_plans(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    _gates(engine)
    return {"plans": _plans(engine)}
