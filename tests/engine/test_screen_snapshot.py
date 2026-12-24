# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A screen's poll takes the shared build up to SCREEN_SNAPSHOT_AGE_S old (Projects T0389 A188).

On the owner's house about four screens poll every 5s, and each build blocks Home Assistant's event loop for about
0.4s. At the shared build's 2.0s limit, screens out of step each started a build of their own. A screen now takes a
build up to 4.5s old, so it still gets one newer than its last, and the presence poll, which keeps the 2.0s limit and
builds every few seconds, makes the builds that the screens read.
"""

from __future__ import annotations

import time
from types import SimpleNamespace

from padspan_engine import snapshot_builder as SB
from padspan_engine.const import DOMAIN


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


async def test_the_panel_asks_for_the_screen_s_snapshot(monkeypatch) -> None:
    engine = _hass(None)
    asked = []

    async def _screen(h):
        asked.append(h)
        return {"objects": {"list": []}, "ble": {"advertisements": []}}

    monkeypatch.setattr(SB, "_screen_snapshot", _screen)
    await SB.screen_copy(engine)
    assert asked == [engine]


async def test_a_screen_takes_a_shared_build_under_4_5s_old(monkeypatch) -> None:
    made = _builds(monkeypatch)
    assert SB.SCREEN_SNAPSHOT_AGE_S == 4.5
    assert (await SB._screen_snapshot(_hass(3.0)))["tag"] == "shared" and made == []
    assert (await SB._screen_snapshot(_hass(4.6)))["tag"] == "new" and made == [1]
    assert (await SB._screen_snapshot(_hass(None)))["tag"] == "new" and made == [1, 1]


async def test_the_presence_poll_keeps_its_2s_limit(monkeypatch) -> None:
    made = _builds(monkeypatch)
    assert (await SB._live_snapshot(_hass(1.0)))["tag"] == "shared" and made == []
    assert (await SB._live_snapshot(_hass(3.0)))["tag"] == "new" and made == [1]


async def test_a_longer_limit_from_the_settings_still_holds_for_a_screen(monkeypatch) -> None:
    made = _builds(monkeypatch)
    monkeypatch.setattr(SB, "snapshot_ttl_s", lambda _h: 6.0)
    assert (await SB._screen_snapshot(_hass(5.0)))["tag"] == "shared" and made == []


async def test_a_screen_takes_a_build_one_presence_poll_old(monkeypatch) -> None:
    """At a 10 s presence poll, a build 8 s old still shows the poll's positions, so a screen takes it; one 11.5 s
    old is past the next poll, and a screen builds."""
    from datetime import timedelta
    made = _builds(monkeypatch)
    hass = _hass(8.0)
    hass.data[DOMAIN]["presence_coordinator"] = SimpleNamespace(update_interval=timedelta(seconds=10))
    assert SB.screen_snapshot_age_s(hass) == 11.0
    assert (await SB._screen_snapshot(hass))["tag"] == "shared" and made == []
    hass = _hass(11.5)
    hass.data[DOMAIN]["presence_coordinator"] = SimpleNamespace(update_interval=timedelta(seconds=10))
    assert (await SB._screen_snapshot(hass))["tag"] == "new" and made == [1]
    hass = _hass(3.0)
    hass.data[DOMAIN]["presence_coordinator"] = SimpleNamespace(update_interval=timedelta(seconds=2))
    assert SB.screen_snapshot_age_s(hass) == 4.5      # a short poll keeps the screen's own limit
