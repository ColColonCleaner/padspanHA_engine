# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The base class of the engine's poll keeps the rules of Home Assistant's DataUpdateCoordinator
(update_coordinator.py)."""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

import pytest

from padspan_engine.update_coordinator import DataUpdateCoordinator, UpdateFailed

_LOGGER = logging.getLogger("padspan_engine.test_poll")


class Poll(DataUpdateCoordinator[dict[str, Any]]):
    """A poll whose next result a test sets: a value, or an exception to raise."""

    def __init__(self, engine: Any) -> None:
        super().__init__(engine, _LOGGER, name="Example Poll", update_interval=timedelta(seconds=10))
        self.next: Any = {"n": 1}

    async def _async_update_data(self) -> dict[str, Any]:
        if isinstance(self.next, BaseException):
            raise self.next
        return self.next


def test_the_class_takes_the_legacy_constructor_and_gives_the_names_that_the_solver_reads() -> None:
    engine = object()
    poll = Poll(engine)
    assert poll.engine is engine and poll.name == "Example Poll" and poll.logger is _LOGGER
    assert poll.update_interval.total_seconds() == 10.0 and poll.data is None and poll.last_update_success is True
    poll.update_interval = timedelta(seconds=5)                 # the solver changes its interval with a setting
    assert poll.update_interval.total_seconds() == 5.0
    with pytest.raises(NotImplementedError):
        asyncio.run(DataUpdateCoordinator(engine, _LOGGER, name="No update").async_refresh())


def test_a_refresh_sets_the_data_and_tells_each_listener_and_a_listener_that_raises_stops_no_other(caplog) -> None:
    poll = Poll(object())
    heard: list[Any] = []

    def broken() -> None:
        raise RuntimeError("a listener's own fault")

    poll.async_add_listener(broken)
    end = poll.async_add_listener(lambda: heard.append(poll.data))
    with caplog.at_level(logging.ERROR):
        asyncio.run(poll.async_refresh())
    assert poll.data == {"n": 1} and heard == [{"n": 1}] and poll.last_update_success
    assert "Unexpected error updating listener" in caplog.text and "Example Poll" in caplog.text
    end()
    end()                                                       # a second end changes nothing
    poll.next = {"n": 2}
    asyncio.run(poll.async_refresh())
    assert poll.data == {"n": 2} and heard == [{"n": 1}], "a listener heard after it ended"


def test_a_known_failure_is_logged_once_and_the_data_stays_until_the_poll_recovers(caplog) -> None:
    poll = Poll(object())
    calls: list[bool] = []
    poll.async_add_listener(lambda: calls.append(poll.last_update_success))
    asyncio.run(poll.async_refresh())
    poll.next = UpdateFailed("PadSpan snapshot error: no snapshot")
    with caplog.at_level(logging.INFO):
        asyncio.run(poll.async_refresh())
        asyncio.run(poll.async_refresh())
        assert caplog.text.count("Error fetching Example Poll data: PadSpan snapshot error: no snapshot") == 1
        assert poll.data == {"n": 1} and poll.last_update_success is False and isinstance(poll.last_exception, UpdateFailed)
        # The listeners heard of the first failure, and not of the failure that followed a failure.
        assert calls == [True, False]
        poll.next = {"n": 3}
        asyncio.run(poll.async_refresh())
    assert "Fetching Example Poll data recovered" in caplog.text
    assert poll.data == {"n": 3} and calls == [True, False, True]


def test_another_exception_is_logged_with_its_trace_at_each_failure_and_never_leaves_the_refresh(caplog) -> None:
    poll = Poll(object())
    poll.next = ValueError("a fault in the solver")
    with caplog.at_level(logging.ERROR):
        asyncio.run(poll.async_refresh())
        asyncio.run(poll.async_refresh())
    assert caplog.text.count("Unexpected error fetching Example Poll data") == 2 and "a fault in the solver" in caplog.text
    assert poll.last_update_success is False and poll.data is None


def test_a_result_of_another_path_becomes_the_data_and_the_listeners_hear() -> None:
    poll = Poll(object())
    poll.next = UpdateFailed("no snapshot")
    asyncio.run(poll.async_refresh())
    heard: list[Any] = []
    poll.async_add_listener(lambda: heard.append(poll.data))
    poll.async_set_updated_data({"n": 9})
    assert poll.data == {"n": 9} and heard == [{"n": 9}] and poll.last_update_success is True
