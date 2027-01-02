# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The first start in a home with store files from the pre-engine version (docs/07_UPGRADE.md, 7.3).

The engine asks the bridge for the facts about Home Assistant, and it creates the database from the store files. When that
fails, the engine tells the bridge why, and the bridge creates the repair issue. No database exists then, so the next start
begins again.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Awaitable, Callable

from .bridge_calls import BridgeCalls
from .contract import messages
from .storage.database import Database

# The bridge answers after Home Assistant started. Before that, a scanner can be missing, and the upgrade would retire it.
FACTS_TIMEOUT_S = 900.0


class UpgradeFailed(Exception):
    """The upgrade created no database. The bridge knows the reason."""


async def upgrade_when_needed(
    database: Database, bridge: BridgeCalls, init: Callable[[], Awaitable[messages.Init]], now_ms: Callable[[], int]
) -> None:
    """Creates the database from the store files, in a home that has them and no database. `init` waits for the message that
    names the config folder."""
    if not await asyncio.to_thread(database.is_new):
        return
    # Only a home with no database loads the code for the upgrade.
    from . import upgrade, upgrade_run
    from .upgrade_files import UpgradeRefused

    start = await init()
    config_dir, data_dir = Path(start.config_dir), database.path.parent
    if not await asyncio.to_thread(upgrade.is_needed, config_dir, data_dir):
        return
    try:
        answer = await bridge.ask(messages.UPGRADE_FACTS, timeout_s=FACTS_TIMEOUT_S)
        if not answer.ok:
            raise UpgradeRefused(f"the bridge gave no facts about Home Assistant: {answer.error}")
        facts = messages.from_dict(messages.UpgradeFacts, answer.result)
        await asyncio.to_thread(
            upgrade.run_upgrade,
            config_dir,
            data_dir,
            now_ms(),
            facts=upgrade_run.Facts.from_bridge(facts, start.time_zone),
            continue_without=frozenset(facts.continue_without),
        )
    except Exception as error:  # noqa: BLE001 - each fault stops the upgrade, and the bridge must name it
        known = isinstance(error, UpgradeRefused)
        failure = messages.UpgradeFailure(
            store_file_name=error.store if isinstance(error, UpgradeRefused) else "",
            reason=str(error) if known else f"{type(error).__name__}: {error}",
        )
        await bridge.ask(messages.UPGRADE_FAILED, messages.to_dict(failure))
        raise UpgradeFailed(failure.reason) from error
