# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The automatic backup before a risky change, as an engine command asks for it (CONVERSION_PLAN.md, section 8).

The legacy build made an automatic backup before a destructive operation, such as the clearing of the calibration
points, with `ws_backup._auto_backup(hass, note, store_keys)`. The backup went into PadSpan's own backup list, which
the Backup and Restore screen shows. That list is the bridge's: a backup also holds stores of the bridge, and the
bridge keeps the 3 newest automatic backups.

So the engine's `_auto_backup` keeps the legacy name and arguments, and it asks the bridge for the backup with the
request `auto_backup` (contract/messages.py). It gives the backup's id, or None when no backup is there. The legacy
rule holds for each caller: a safety net that did not happen stops the operation.
"""
from __future__ import annotations

import logging

from .context import Engine
from .contract import messages

_LOGGER = logging.getLogger(__name__)
REQUEST = "auto_backup"


async def _auto_backup(engine: Engine, note: str, store_keys: list[str], *, mark_absent: bool = False,
                       slot: str | None = None, exact: bool = False, slot_keep: int = 1) -> str | None:
    """Asks the bridge for a backup of the named stores in the normal backup list before a destructive operation,
    and returns the backup's id.

    `store_keys`: the legacy name of each store. `mark_absent`, `slot`, `exact` and `slot_keep` are the legacy
    options, and the bridge applies them. None when the bridge made no backup, when its answer holds no id, and
    when no answer came in time.
    """
    data = {"note": str(note)[:200], "store_keys": [str(key) for key in store_keys], "mark_absent": bool(mark_absent),
            "slot": slot, "exact": bool(exact), "slot_keep": int(slot_keep)}
    result = await engine.bridge.ask(REQUEST, data, timeout_s=messages.AUTO_BACKUP_TIMEOUT_S)
    if result.ok and isinstance(result.result, str) and result.result:
        return result.result
    _LOGGER.error("The automatic backup (%s) was not made: %s", note, result.error or "the bridge's answer holds no id")
    return None
