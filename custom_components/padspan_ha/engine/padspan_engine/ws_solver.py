# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The solver's two commands, from the legacy module `websocket.py`.

The module table gives the legacy `websocket.py` to the bridge, so the engine has no file of its name. This file
holds the bodies of the two commands that act on the solver (presence_coordinator.py).

- suspend_databases / unsuspend_databases: the solver leaves each learned database out for some minutes, and takes
  them again.

Each handler is the body of the legacy websocket handler of the same command (commands.py). The legacy file keeps
each command's schema and access rule.
"""

from __future__ import annotations

from typing import Any

from .command_registry import command
from .const import DOMAIN
from .context import Engine


@command("padspan_ha/suspend_databases")
async def suspend_databases(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """Suspend all learned databases — raw radio + spatial centroid only."""
    coord = engine.data.get(DOMAIN, {}).get("presence_coordinator")
    minutes = data.get("minutes", 60)
    if coord:
        coord.suspend_databases(minutes)
        return {"ok": True, "minutes": minutes, "suspended": True}
    return {"ok": False, "error": "Coordinator not ready"}


@command("padspan_ha/unsuspend_databases")
async def unsuspend_databases(engine: Engine, data: dict[str, Any]) -> dict[str, Any]:
    """End database suspension early — resume full pipeline."""
    coord = engine.data.get(DOMAIN, {}).get("presence_coordinator")
    if coord:
        coord.unsuspend_databases()
        return {"ok": True, "suspended": False}
    return {"ok": False, "error": "Coordinator not ready"}
