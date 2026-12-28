# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Tests for the shared TTL cache around snapshot_builder._live_snapshot."""

from __future__ import annotations

from typing import Any

from padspan_engine import snapshot_builder as ws_mod
from padspan_engine.const import DOMAIN


class _FakeHass:
    def __init__(self) -> None:
        self.data: dict[str, Any] = {}


def _patch_builder(monkeypatch):
    """Replace the real pipeline with a counter that returns a fresh dict."""
    calls = {"n": 0}

    async def _fake_build(hass):
        calls["n"] += 1
        return {"source": "live", "build_no": calls["n"]}

    monkeypatch.setattr(ws_mod, "_build_live_snapshot", _fake_build)
    return calls


async def test_second_call_within_ttl_serves_cached(monkeypatch) -> None:
    hass = _FakeHass()
    calls = _patch_builder(monkeypatch)

    first = await ws_mod._live_snapshot(hass)
    second = await ws_mod._live_snapshot(hass)

    assert calls["n"] == 1
    assert first is second  # shared object, not a rebuild


async def test_expired_ttl_rebuilds(monkeypatch) -> None:
    hass = _FakeHass()
    calls = _patch_builder(monkeypatch)

    await ws_mod._live_snapshot(hass)
    # Age the cache entry past the TTL instead of sleeping.
    ts, snap = hass.data[DOMAIN][ws_mod._DATA_SNAPSHOT_CACHE]
    hass.data[DOMAIN][ws_mod._DATA_SNAPSHOT_CACHE] = (
        ts - ws_mod._SNAPSHOT_CACHE_TTL_S - 0.1,
        snap,
    )

    second = await ws_mod._live_snapshot(hass)
    assert calls["n"] == 2
    assert second["build_no"] == 2


async def test_concurrent_callers_share_one_build(monkeypatch) -> None:
    import asyncio

    hass = _FakeHass()
    calls = {"n": 0}

    async def _slow_build(hass_):
        calls["n"] += 1
        await asyncio.sleep(0.05)
        return {"build_no": calls["n"]}

    monkeypatch.setattr(ws_mod, "_build_live_snapshot", _slow_build)

    results = await asyncio.gather(*[ws_mod._live_snapshot(hass) for _ in range(5)])
    assert calls["n"] == 1
    assert all(r is results[0] for r in results)


# ── The solver's poll takes no build twice (_solver_snapshot) ────────────────────────────────────────────────────────
# Each case is new. The legacy poll took the shared build as each screen did, so a poll interval under the cache's
# time gave two polls the same build. The cases put each build's time into the cache by hand, because two builds of a
# test can get the same reading of a coarse clock.

def _set_time(hass, age_s: float) -> None:
    """Gives the cached build the time of `age_s` ago."""
    import time

    _ts, snap = hass.data[DOMAIN][ws_mod._DATA_SNAPSHOT_CACHE]
    hass.data[DOMAIN][ws_mod._DATA_SNAPSHOT_CACHE] = (time.monotonic() - age_s, snap)


async def test_two_polls_inside_the_cache_time_get_two_builds(monkeypatch) -> None:
    hass = _FakeHass()
    calls = _patch_builder(monkeypatch)

    first = await ws_mod._solver_snapshot(hass)
    second = await ws_mod._solver_snapshot(hass)
    third = await ws_mod._solver_snapshot(hass)

    assert [first["build_no"], second["build_no"], third["build_no"]] == [1, 2, 3] and calls["n"] == 3


async def test_a_poll_shares_a_fresh_build_that_another_caller_started_after_the_last_poll(monkeypatch) -> None:
    hass = _FakeHass()
    calls = _patch_builder(monkeypatch)

    await ws_mod._solver_snapshot(hass)
    _set_time(hass, ws_mod._SNAPSHOT_CACHE_TTL_S + 1.0)
    of_a_screen = await ws_mod._live_snapshot(hass)
    _set_time(hass, 0.5)
    assert of_a_screen["build_no"] == 2

    of_the_poll = await ws_mod._solver_snapshot(hass)
    assert of_the_poll is of_a_screen and calls["n"] == 2
    # That build is now the poll's own, so the next poll gets a new one.
    assert (await ws_mod._solver_snapshot(hass))["build_no"] == 3


async def test_another_caller_shares_the_build_of_a_poll(monkeypatch) -> None:
    hass = _FakeHass()
    calls = _patch_builder(monkeypatch)

    of_the_poll = await ws_mod._solver_snapshot(hass)
    assert await ws_mod._live_snapshot(hass) is of_the_poll and calls["n"] == 1


async def test_a_poll_after_the_cache_time_starts_one_build(monkeypatch) -> None:
    hass = _FakeHass()
    calls = _patch_builder(monkeypatch)

    await ws_mod._solver_snapshot(hass)
    _set_time(hass, ws_mod._SNAPSHOT_CACHE_TTL_S + 3.0)
    assert (await ws_mod._solver_snapshot(hass))["build_no"] == 2 and calls["n"] == 2


async def test_a_poll_whose_build_left_the_cache_takes_the_next_shared_build(monkeypatch) -> None:
    """A change of a setting removes the shared build. The build that the next caller starts has another time, so
    the poll shares it."""
    hass = _FakeHass()
    calls = _patch_builder(monkeypatch)

    await ws_mod._solver_snapshot(hass)
    hass.data[DOMAIN].pop(ws_mod._DATA_SNAPSHOT_CACHE)
    of_a_screen = await ws_mod._live_snapshot(hass)
    _set_time(hass, 0.5)
    assert await ws_mod._solver_snapshot(hass) is of_a_screen and calls["n"] == 2
