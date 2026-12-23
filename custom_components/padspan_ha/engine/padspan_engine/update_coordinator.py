# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The base class of the engine's poll, under the names of Home Assistant's `update_coordinator` helper.

The legacy solver, `PresenceCoordinator`, is a `DataUpdateCoordinator` of Home
Assistant. It takes five things from that base: its object for Home Assistant,
its logger, its name, `update_interval` and `data`, and it raises
`UpdateFailed`. This module gives those under the same names, so the moved
class changes one import line.

The rules of a refresh follow `homeassistant/helpers/update_coordinator.py` of
Home Assistant 2026.12.2:

    a good update      sets `data`, and says so in the log when the update before it failed
    UpdateFailed       is logged as an error once, at the first failure after a good update
    another exception  is logged with its trace at each failure
    the listeners      hear of each refresh, except a failure that follows a failure

What this class does not have: a timer. In Home Assistant the base class starts
each update at `update_interval`. In the engine the process starts a poll at
its tick, and a replay starts one at each tick line of its script, so the
clock of a poll is the script's. `update_interval` stays, because the solver's
rules read it as the length of a poll.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any, Callable, Generic, TypeVar

_DataT = TypeVar("_DataT")


class UpdateFailed(Exception):
    """An update that failed for a reason that its code knows, such as a snapshot that could not be read."""


class DataUpdateCoordinator(Generic[_DataT]):
    """One poll's owner: its data, its interval and the listeners for a new result."""

    def __init__(self, engine: Any, logger: logging.Logger, *, name: str, update_interval: timedelta | None = None) -> None:
        self.engine = engine
        self.logger = logger
        self.name = name
        self.update_interval = update_interval
        self.data: _DataT = None  # type: ignore[assignment]
        self.last_update_success = True
        self.last_exception: BaseException | None = None
        self._listeners: dict[int, Callable[[], None]] = {}
        self._last_listener_id = 0

    async def _async_update_data(self) -> _DataT:
        """One update. The class that takes this base writes it."""
        raise NotImplementedError("Update method not implemented")

    def async_add_listener(self, update_callback: Callable[[], None]) -> Callable[[], None]:
        """Listen for each new result. Returns the function that ends it."""
        self._last_listener_id += 1
        listener_id = self._last_listener_id
        self._listeners[listener_id] = update_callback
        return lambda: self._listeners.pop(listener_id, None) and None

    def async_update_listeners(self) -> None:
        """Tells each listener. A listener that raises is logged, and the others still hear."""
        for update_callback in list(self._listeners.values()):
            try:
                update_callback()
            except Exception:  # noqa: BLE001
                self.logger.exception("Unexpected error updating listener %s for %s", id(update_callback), self.name)

    async def async_refresh(self) -> None:
        """One update with the base class's rules for its result and its log."""
        previous_update_success = self.last_update_success
        try:
            self.data = await self._async_update_data()
        except UpdateFailed as err:
            self.last_exception = err
            if self.last_update_success:
                self.logger.error("Error fetching %s data: %s", self.name, err)
                self.logger.debug("Full error:", exc_info=True)
                self.last_update_success = False
        except NotImplementedError as err:
            self.last_exception = err
            self.last_update_success = False
            raise
        except asyncio.CancelledError as err:
            self.last_exception = err
            self.last_update_success = False
            if (task := asyncio.current_task()) and task.cancelling() > 0:
                raise
        except Exception as err:  # noqa: BLE001
            self.last_exception = err
            self.last_update_success = False
            self.logger.exception("Unexpected error fetching %s data", self.name)
        else:
            if not self.last_update_success:
                self.last_update_success = True
                self.logger.info("Fetching %s data recovered", self.name)
        if not self.last_update_success and not previous_update_success:
            return
        self.async_update_listeners()

    def async_set_updated_data(self, data: _DataT) -> None:
        """A result that another path made. The listeners hear of it."""
        self.data = data
        self.last_update_success = True
        self.logger.debug("Manually updated %s data", self.name)
        self.async_update_listeners()
