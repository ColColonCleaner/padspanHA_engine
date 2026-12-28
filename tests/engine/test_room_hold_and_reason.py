# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""hold_last_room_s and room_reason_attribute: both OFF by default.

hold_last_room_s keeps showing the room a device had before a short signal
gap, in the snapshot only (the vote, smoothing, gate and re-entry reset are
unchanged). room_reason_attribute adds a "why this room" attribute to each
area sensor. With both at their defaults the snapshot and the entity must be
exactly what they were.
"""

from __future__ import annotations

import copy
import time
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

from padspan_engine import live_snapshot, private_ble_resolver
from padspan_engine import snapshot_builder as SB
from padspan_engine.const import DATA_SETTINGS, DOMAIN
from padspan_engine.presence_coordinator import PresenceCoordinator
from padspan_engine.settings_store import DEFAULT_SETTINGS
from padspan_engine.storage.tables_generated import BRIDGE_SETTINGS
from padspan_engine.ws_common import _DATA_SNAPSHOT_CACHE

K = "ble:02:00:00:5A:5A:01"
ADDR = "02:00:00:5A:5A:01"


def test_defaults_are_off():
    assert DEFAULT_SETTINGS["hold_last_room_s"] == 0.0
    # The switch of the attribute is the bridge's key: the bridge's sensor.py reads it.
    assert "room_reason_attribute" not in DEFAULT_SETTINGS and "room_reason_attribute" in BRIDGE_SETTINGS


# ── the solver, through real polls ────────────────────────────────────────────
# The legacy cases took these from tests/test_poll_level.py, which has no engine form. Each is the smallest stand-in
# of its legacy helper: the solver's input is the engine's registered source (live_snapshot.DATA_SOURCE), in place
# of the legacy patch of `websocket._live_snapshot`.

def _make_coordinator(settings: dict[str, Any] | None = None) -> PresenceCoordinator:
    engine = MagicMock()
    st = MagicMock()
    st.data = dict(settings or {})
    engine.data = {DOMAIN: {DATA_SETTINGS: st}}
    coord = PresenceCoordinator(engine)
    coord._pending_room_changes = []
    return coord


async def _run_poll(coord: PresenceCoordinator, objects: list[dict[str, Any]], monkeypatch) -> dict[str, Any]:
    """One real poll over a build of `objects`. Only the source of the build and the address resolver stand in."""
    resolver = MagicMock()
    resolver.has_devices.return_value = False

    async def _source(_engine):
        return {"objects": {"list": objects}, "ble": {"advertisements": [], "radios": []}}

    async def _get_resolver(_engine):
        return resolver

    coord.engine.data[DOMAIN][live_snapshot.DATA_SOURCE] = _source
    monkeypatch.setattr(private_ble_resolver, "get_resolver", _get_resolver)
    return await coord._async_update_data()


def _ble_object(age_s: float) -> dict[str, Any]:
    return {"key": K, "address": ADDR, "kind": "ble", "name": K, "age_s": age_s, "user_label": "Phone"}


async def _pc_with_gap(monkeypatch) -> PresenceCoordinator:
    """A solver whose device had Kitchen, went quiet 90 s and came back."""
    coord = _make_coordinator()
    await _run_poll(coord, [_ble_object(1.0)], monkeypatch)
    coord._confirmed_room[K] = "Kitchen"
    await _run_poll(coord, [_ble_object(90.0)], monkeypatch)
    await _run_poll(coord, [_ble_object(1.0)], monkeypatch)
    coord.data = {}
    return coord


# ── the snapshot side (snapshot_builder.screen_copy) ──────────────────────────

async def _screen_copy(settings: dict, objects: list[dict], pc) -> dict:
    build = {"objects": {"list": copy.deepcopy(objects)}, "ble": {"advertisements": [], "radios": []}}
    engine = SimpleNamespace(data={DOMAIN: {DATA_SETTINGS: SimpleNamespace(data=dict(settings)), "presence_coordinator": pc,
                                            _DATA_SNAPSHOT_CACHE: (time.monotonic(), build)}})
    return await SB.screen_copy(engine)


_OBJS = [{"key": K, "address": ADDR, "kind": "ble", "room": "", "age_s": 5.0}]


async def test_snapshot_unchanged_with_the_hold_off(monkeypatch):
    pc = await _pc_with_gap(monkeypatch)
    off = await _screen_copy({}, _OBJS, pc)
    zero = await _screen_copy({"hold_last_room_s": 0}, _OBJS, pc)
    assert off["objects"] == zero["objects"]
    o = off["objects"]["list"][0]
    assert o["room"] == "" and "room_held" not in o


async def test_snapshot_holds_the_room_when_on(monkeypatch):
    pc = await _pc_with_gap(monkeypatch)
    o = (await _screen_copy({"hold_last_room_s": 120}, _OBJS, pc))["objects"]["list"][0]
    assert o["room"] == "Kitchen" and o["room_held"] is True


async def test_snapshot_never_holds_an_away_device(monkeypatch):
    pc = await _pc_with_gap(monkeypatch)
    objs = [dict(_OBJS[0], age_s=99999.0)]
    o = (await _screen_copy({"hold_last_room_s": 600}, objs, pc))["objects"]["list"][0]
    assert o["room"] == "" and "room_held" not in o
