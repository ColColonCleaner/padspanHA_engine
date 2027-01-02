# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine asks the bridge for an action in Home Assistant, and it waits for the answer (CONVERSION_PLAN.md, section 7).

The engine decides, and the bridge acts, because only the bridge holds Home
Assistant's objects. A rule of the engine that needs an action's result
asks for it:

    result = await bridge.ask("<type>", {...})

The request waits in `outbox` until the engine's process sends it as a REQUEST
frame with its number. The bridge's RESULT frame with the same number ends the
wait. A request with no answer after the contract's REQUEST_TIMEOUT_S counts
as not done, and the rule continues.

A replay and a test have no bridge. They set `handler`, a function that takes
the type and the data and gives the result at once, and `asked` holds each
request in its order as the record of what the rules asked. With no `handler`,
`asked` stays empty, so a running engine keeps no record that grows.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from .contract import messages


class BridgeCalls:
    """The engine's requests to the bridge: the ones that wait to go, and the ones that wait for a result."""

    def __init__(self) -> None:
        self.outbox: list[tuple[int, messages.Request]] = []
        self.asked: list[messages.Request] = []
        self.handler: Callable[[str, dict[str, Any]], messages.Result] | None = None
        self.counts = {"asked": 0, "refused": 0, "timeouts": 0, "late": 0}
        # The engine's process sets it, so a request goes out at once and does not wait for the next frame from the bridge.
        self.on_waiting: Callable[[], None] | None = None
        self._pending: dict[int, asyncio.Future[messages.Result]] = {}
        self._number = 0

    async def ask(
        self, request_type: str, data: dict[str, Any] | None = None, timeout_s: float | None = None
    ) -> messages.Result:
        """One action by the bridge, and its result. Never raises: a type that the contract does not name, a wait that
        ran out and a handler that failed each give a result that is not ok, with the reason in `error`."""
        if request_type not in messages.BRIDGE_REQUESTS:
            self.counts["refused"] += 1
            return messages.Result(ok=False, error=f"the contract names no request {request_type}")
        request = messages.Request(type=request_type, data=dict(data or {}))
        self.counts["asked"] += 1
        if self.handler is not None:
            self.asked.append(request)
            try:
                return self.handler(request.type, request.data)
            except Exception as err:  # noqa: BLE001 - a stand-in's fault counts as an action that failed
                return messages.Result(ok=False, error=f"{type(err).__name__}: {err}")
        self._number += 1
        number = self._number
        waiting: asyncio.Future[messages.Result] = asyncio.get_running_loop().create_future()
        self._pending[number] = waiting
        self.outbox.append((number, request))
        if self.on_waiting is not None:
            self.on_waiting()
        try:
            return await asyncio.wait_for(waiting, messages.REQUEST_TIMEOUT_S if timeout_s is None else timeout_s)
        except TimeoutError:
            self.counts["timeouts"] += 1
            return messages.Result(ok=False, error="the bridge gave no result in time")
        finally:
            self._pending.pop(number, None)

    def take(self) -> list[tuple[int, messages.Request]]:
        """Each request that waits to go, with its number. The outbox is empty after the call."""
        waiting, self.outbox = self.outbox, []
        return waiting

    def answer(self, number: int, result: messages.Result) -> bool:
        """The bridge's result for one request. False when no rule waits for that number any more."""
        waiting = self._pending.get(number)
        if waiting is None or waiting.done():
            self.counts["late"] += 1
            return False
        waiting.set_result(result)
        return True
