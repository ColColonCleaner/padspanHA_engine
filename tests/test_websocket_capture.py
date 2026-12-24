# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The capture handlers, against hass.data shaped the way __init__ shapes it.

These exist because the first version of `capture_start` reached for
`DATA_COORDINATOR` and got the PadSpanCoordinator — a different object from the
PresenceCoordinator that owns every piece of state a capture records. It raised
AttributeError on the first real click, and nothing in 649 tests noticed,
because nothing called the handler.

The store's own tests can't catch that: they hand `record_frame` its inputs
directly. Only a test that goes in through the websocket, from a hass.data
assembled the way the integration assembles it, ever touches the wiring.

The cases of the commands of the engine's side are in tests/engine/test_ws_capture.py. This file keeps the read
`capture_status`, which the topic `capture` replaces, and the registration of each handler.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from custom_components.padspan_ha import websocket as ws
from custom_components.padspan_ha.capture_store import CaptureStore
from custom_components.padspan_ha.const import DATA_CAPTURE, DATA_MODEL, DATA_SETTINGS, DOMAIN

from tests.conftest import MockHass, MockStore

# The two objects that are easy to confuse, and the reason this file exists.
PRESENCE_KEY = "presence_coordinator"


class FakePresenceCoordinator:
    """A PresenceCoordinator's shape, as capture_start actually uses it."""

    def __init__(self) -> None:
        from datetime import timedelta

        self.update_interval = timedelta(seconds=5)
        self._scanner_positions = {"S1": (1.0, 2.0, "main"), "S2": (4.0, 2.0, "main")}
        self._room_centroids = {"Office": (2.0, 2.0)}
        self._floor_bounds = {"main": [0, 0, 10, 10]}
        self._scanner_abs_z = {"S1": 2.4}
        self._floor_bases = {"main": 0.0}
        self._floor_stack_idx = {"main": 0}
        self._rf_barriers: list = []
        self._use_metres = True
        self._pl_fits: dict = {}
        self._ema_rssi: dict = {}
        self._kalman_p: dict = {}
        self._silence_miss: dict = {}
        self._room_votes: dict = {}
        self._confirmed_room: dict = {}
        self._espresense_dist: dict = {}
        # DataUpdateCoordinator sets .data after its first successful poll;
        # None means nothing has run yet.
        self.data: dict | None = {"objects": {}}


class FakeOtherCoordinator:
    """The PadSpanCoordinator: no update_interval, no positioning state.

    Present so a handler that grabs the wrong one fails the way it failed live.
    """

    scan_interval = 10


def _hass(tmp_path, *, enabled: bool = True) -> MagicMock:
    settings = SimpleNamespace(data={
        "rssi_capture_enabled": enabled,
        "rssi_capture_retention_days": 14,
        "room_change_delay_s": 20.0,
        "kalman_q": 0.125, "kalman_r": 8.0, "data_mode": "live",
    })
    model = MagicMock()
    model.get_scanner_mappings.return_value = ({"S1": "Office", "S2": "Office"},
                                               {"S1": "main", "S2": "main"})
    model.room_geometry_m.return_value = {"Office": {}}

    cap = CaptureStore(MockHass(tmp_path))
    cap.store = MockStore()

    hass = MagicMock()
    hass.data = {DOMAIN: {
        DATA_SETTINGS: settings,
        DATA_MODEL: model,
        DATA_CAPTURE: cap,
        PRESENCE_KEY: FakePresenceCoordinator(),
        # The decoy, under the key the broken version reached for.
        "coordinator": FakeOtherCoordinator(),
    }}
    hass.async_add_executor_job = AsyncMock(side_effect=lambda f, *a: f(*a))
    return hass


def _conn() -> MagicMock:
    c = MagicMock()
    c.send_result = MagicMock()
    c.send_error = MagicMock()
    return c


def _result(conn: MagicMock) -> dict:
    assert conn.send_result.called, (
        f"handler sent no result; errors={conn.send_error.call_args_list}")
    return conn.send_result.call_args[0][1]


async def test_status_is_answerable_before_anything_has_been_recorded(tmp_path) -> None:
    """The panel polls this on every Health render, including the first."""
    hass, conn = _hass(tmp_path, enabled=False), _conn()
    await hass.data[DOMAIN][DATA_CAPTURE].async_load()

    await ws.ws_capture_status(hass, conn, {"id": 1})

    res = _result(conn)
    assert res["recording"] is False
    assert res["enabled"] is False


async def test_every_capture_command_is_registered(tmp_path) -> None:
    """websocket.py has no auto-discovery — a handler nobody registered is dead.

    The failure mode is a button that does nothing and a log line nobody reads,
    which is precisely how this feature's first bug reached a live click.
    """
    import inspect

    handlers = {n for n, _ in inspect.getmembers(ws, inspect.isfunction)
                if n.startswith("ws_capture_")}
    src = inspect.getsource(ws.async_register_websockets)
    missing = sorted(h for h in handlers if h not in src)
    assert not missing, f"defined but never registered: {missing}"
