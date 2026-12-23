# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Guest tags (0.38.178): a tag lent to a guest, and the stay it is lent for.
Off until chosen in Settings; with it off nothing runs and nothing is written."""

from __future__ import annotations

import asyncio
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.padspan_ha import guest_tags as G
from custom_components.padspan_ha.const import DATA_SETTINGS, DOMAIN

T0 = 2_000_000_000.0
AT = datetime(2026, 11, 3, 15, 0)


def _session(**opts):
    s = {"id": "gs_1", "pid": "ps_1", "name": "Anna", "start": T0, "end_planned": None, "ended": None,
         "opts": G.clean_opts(opts), "summary": G._empty_summary(), "live": {}}
    return s


def _hass(on=True, **settings):
    st = SimpleNamespace(data={"guest_tags_enabled": on, "guest_retention_days": 30, **settings})
    h = MagicMock()
    h.data = {DOMAIN: {DATA_SETTINGS: st}}
    h.bus = SimpleNamespace(async_fire=MagicMock())
    return h


def _store(h):
    gs = G.GuestStore.__new__(G.GuestStore)
    gs.hass = h
    gs._store = MagicMock()
    gs._store.async_save = AsyncMock()
    gs.data = {"tags": {}, "sessions": {}}
    gs.loaded = True
    h.data[DOMAIN][G.DATA_GUESTS] = gs
    return gs


def test_the_commands_refuse_while_off_and_changes_are_admin_only():
    from custom_components.padspan_ha import ws_guests as W
    src = __import__("inspect").getsource(W)
    for name in ("ws_guest_tag_mark", "ws_guest_tag_unmark", "ws_guest_session_start", "ws_guest_session_update",
                 "ws_guest_session_end", "ws_guest_session_forget"):
        head = src.split(f"async def {name}(", 1)[0].rsplit("@websocket_api.websocket_command", 1)[1]
        assert "@websocket_api.require_admin" in head, name
    h = _hass(on=False)
    conn = MagicMock()
    fn = W.ws_guest_session_start
    while hasattr(fn, "__wrapped__"):
        fn = fn.__wrapped__
    asyncio.new_event_loop().run_until_complete(fn(h, conn, {"id": 1, "pid": "ps_1", "name": "A"}))
    conn.send_error.assert_called_once()
    assert conn.send_error.call_args.args[1] == W.OFF_CODE
