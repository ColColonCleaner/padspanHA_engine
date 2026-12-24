# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Tests for the shared TTL cache around snapshot_builder._live_snapshot."""

from __future__ import annotations

from typing import Any

from custom_components.padspan_ha import snapshot_builder as ws_mod
from custom_components.padspan_ha.const import DOMAIN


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


async def test_invalidate_forces_rebuild(monkeypatch) -> None:
    hass = _FakeHass()
    calls = _patch_builder(monkeypatch)

    await ws_mod._live_snapshot(hass)
    ws_mod._invalidate_snapshot_cache(hass)
    second = await ws_mod._live_snapshot(hass)

    assert calls["n"] == 2
    assert second["build_no"] == 2
