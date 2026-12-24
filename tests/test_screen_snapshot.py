# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A screen's poll takes the shared build up to SCREEN_SNAPSHOT_AGE_S old (Projects T0389 A188).

On the owner's house about four screens poll every 5s, and each build blocks Home Assistant's event loop for about
0.4s. At the shared build's 2.0s limit, screens out of step each started a build of their own. A screen now takes a
build up to 4.5s old, so it still gets one newer than its last, and the presence poll, which keeps the 2.0s limit and
builds every few seconds, makes the builds that the screens read.

The case that the screen copy asks for the screen's snapshot is in tests/engine/test_screen_snapshot.py. The case here
keeps only the bridge's part: the connection gets a result.
"""

from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from custom_components.padspan_ha import snapshot_builder as SB
from custom_components.padspan_ha.const import DOMAIN


def _hass(age_s: float | None) -> SimpleNamespace:
    dom = {} if age_s is None else {SB._DATA_SNAPSHOT_CACHE: (time.monotonic() - age_s, {"tag": "shared"})}
    return SimpleNamespace(data={DOMAIN: dom})


def _builds(monkeypatch) -> list:
    made = []

    async def _build(_h):
        made.append(1)
        return {"tag": "new"}

    monkeypatch.setattr(SB, "_build_live_snapshot", _build)
    monkeypatch.setattr(SB, "snapshot_ttl_s", lambda _h: 2.0)
    return made


async def test_the_panel_asks_for_the_screen_s_snapshot() -> None:
    """The bridge's part: the connection gets the screen copy (snapshot_builder.screen_copy)."""
    hass = _hass(None)

    async def _copy(_h):
        return {"objects": {"list": []}, "ble": {"advertisements": []}}

    conn = MagicMock()
    with patch.object(SB, "screen_copy", _copy), \
            patch("custom_components.padspan_ha.perf_sampler.note_snapshot_request", lambda h: None):
        await SB.ws_live_snapshot(hass, conn, {"id": 1})
    assert conn.send_result.called
