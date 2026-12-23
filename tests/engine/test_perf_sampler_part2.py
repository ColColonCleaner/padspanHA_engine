"""The load sampler behind the opt-in report's env.hw / health.perf
(perf_sampler.py).

2026-09-29: "Add load numbers and CPU info to opt-in for this type of
decision in future", "need to watch the pi installs for max outs". A sampler
that measures load must not BE load, must not outlive its integration, must
not stack a second timer on a reload, must never raise into Home Assistant,
and must keep working — with fewer numbers — where there is no /proc or no
getloadavg. These tests hold it to each of those, the math it reports, and
the summary that reads it on the server.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from padspan_engine import perf_sampler as ps
from padspan_engine.const import DATA_SETTINGS, DOMAIN


def test_presence_polls_are_timed_and_otherwise_unchanged(monkeypatch):
    from padspan_engine.presence_coordinator import PresenceCoordinator
    hass = MagicMock()
    hass.data = {DOMAIN: {DATA_SETTINGS: SimpleNamespace(data={"telemetry_enabled": True})}}
    coord = PresenceCoordinator(hass)
    result = {"obj": {"room": "x"}}

    async def _poll():
        return result

    monkeypatch.setattr(coord, "_async_poll", _poll)
    assert asyncio.run(coord._async_update_data()) is result
    assert ps.window(hass).hists["cycle"].n == 1

    async def _fails():
        raise ValueError("poll failed")

    monkeypatch.setattr(coord, "_async_poll", _fails)
    with pytest.raises(ValueError, match="poll failed"):
        asyncio.run(coord._async_update_data())
    assert ps.window(hass).hists["cycle"].n == 2
