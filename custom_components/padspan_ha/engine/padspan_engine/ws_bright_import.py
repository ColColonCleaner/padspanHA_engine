# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The two commands of the PadSpan Bright import: the engine's part of the legacy module `ws_bright_import.py`.

- bright_import_status: a read. Is there a Bright house here, was it imported, and would the target refuse it.
- bright_import: the safety backup, the refusal of a target that is not empty, and the copy of the house
  (bright_import.async_import). A refusal is a CommandError with the legacy code and sentence.

The rules live in bright_import.py. Each handler is the body of the legacy websocket handler of the same command
(commands.py). The legacy file keeps what the bridge needs: each command's schema and its access rule. The bridge
reloads the config entry when the import's answer arrives.
"""

from __future__ import annotations

from typing import Any

from .backups import _auto_backup
from .bright_import import async_import, async_status
from .command_registry import CommandError, command
from .context import Engine


@command("padspan_ha/bright_import_status")
async def bright_import_status(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Is there a Bright house on this HA, was it imported, would we refuse it."""
    return await async_status(engine)


@command("padspan_ha/bright_import")
async def bright_import(engine: Engine, msg: dict[str, Any]) -> dict[str, Any]:
    """Back up, refuse a non-empty target, copy the house. The bridge reloads the config entry on the answer."""
    # Its safety backup records Live Aboard's file as "there was none" when
    # there was none, so restoring it takes away the one the import made.
    async def _backup(h, note, keys):
        return await _auto_backup(h, note, keys, mark_absent=True)
    res = await async_import(engine, _backup)
    if res.get("ok"):
        return res
    raise CommandError(res.get("error", "import_failed"), res.get("message", "Import failed"))
