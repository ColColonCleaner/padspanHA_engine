"""The rules that make a room change show quickly without a still device
flickering, one at a time (tests/test_room_speed.py measures them together on
a walk). Every clock is explicit: polls are 5 s apart because the test says
so, never because of how fast it runs."""

from __future__ import annotations

import datetime as dt
import sys
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from custom_components.padspan_ha import bluetooth_live as BL
from custom_components.padspan_ha.const import DATA_SETTINGS, DOMAIN
from custom_components.padspan_ha.presence_coordinator import PresenceCoordinator
from custom_components.padspan_ha.settings_store import DEFAULT_SETTINGS, SettingsStore
from tests.test_poll_level import ble_object, run_poll, snapshot

S2A = {"sa": "A", "sb": "B"}
ROOMS = {"A", "B"}


def _coord(settings: dict | None = None) -> PresenceCoordinator:
    hass = MagicMock()
    st = MagicMock()
    st.data = {**DEFAULT_SETTINGS, **(settings or {})}
    hass.data = {DOMAIN: {DATA_SETTINGS: st}}
    c = PresenceCoordinator(hass)
    c.update_interval = timedelta(seconds=5)
    c._pending_room_changes = []
    return c


class _Walk:
    """One device, polled every 5 s of explicit time."""

    def __init__(self, coord: PresenceCoordinator) -> None:
        self.c = coord
        self.t = 1000.0

    def poll(self, readings: dict[str, float]) -> str | None:
        self.t += 5.0
        return self.c._smooth_room("dev", "D", {"D": dict(readings)}, S2A, 4, 3, {}, ROOMS, self.t)

    def settle(self, readings: dict[str, float], polls: int = 30) -> str | None:
        room = None
        for _ in range(polls):
            room = self.poll(readings)
        return room

    @property
    def ema(self) -> dict[str, float]:
        return self.c._ema_rssi["D"]

    @property
    def votes(self) -> list[str]:
        return list(self.c._room_votes["dev"])


# ── Each advert once ─────────────────────────────────────────────────────────

def test_an_advert_already_used_is_not_used_again() -> None:
    from tests.test_poll_level import make_coordinator

    coord = make_coordinator(dict(DEFAULT_SETTINGS))
    addr = "AA:BB:CC:00:00:01"

    def ad(rssi: float, seen: str) -> dict:
        return {"address": addr, "source": "sa", "rssi": rssi, "age_s": 1.0, "last_seen": seen}

    obj = ble_object("k1", addr, age_s=1.0, identified=True)
    run_poll(coord, snapshot([obj], [ad(-60.0, "2026-11-18T10:00:00+00:00")]))
    run_poll(coord, snapshot([obj], [ad(-60.0, "2026-11-18T10:00:00+00:00")]))
    assert coord._silence_miss[addr].get("sa") == 1         # nothing new from sa
    run_poll(coord, snapshot([obj], [ad(-62.0, "2026-11-18T10:00:05+00:00")]))
    assert coord._silence_miss[addr].get("sa") is None       # a new advert
    assert coord._ema_rssi[addr]["sa"] < -60.0


# ── Reading every scanner every poll ─────────────────────────────────────────

class _Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def monotonic(self) -> float:
        return 5000.0 + self.t

    def time(self) -> float:
        return 1_790_000_000.0 + self.t

    def now(self) -> dt.datetime:
        return dt.datetime.fromtimestamp(self.time(), tz=dt.timezone.utc)


@pytest.fixture
def scanner_stack(monkeypatch):
    clock = _Clock()
    monkeypatch.setattr(BL, "_now", clock.now)
    monkeypatch.setattr(BL, "time", clock)
    dev = SimpleNamespace(address="C0:00:00:00:00:01", name="", details={})
    sc = SimpleNamespace(source="sa", discovered_devices_and_advertisement_data={},
                         discovered_device_timestamps={})

    def hear(rssi: int, payload: bytes = b"\x01\x02") -> None:
        adv = SimpleNamespace(rssi=rssi, local_name="", tx_power=None, service_uuids=[],
                              service_data={}, manufacturer_data={0xFFFF: payload})
        sc.discovered_devices_and_advertisement_data[dev.address] = (dev, adv)
        sc.discovered_device_timestamps[dev.address] = clock.monotonic()

    manager = SimpleNamespace(async_current_scanners=lambda: [sc],
                              async_last_service_info=lambda a, c: None)
    monkeypatch.setitem(sys.modules, "habluetooth", SimpleNamespace(get_manager=lambda: manager))
    st = MagicMock()
    st.data = dict(DEFAULT_SETTINGS)
    bl = BL.BluetoothLive(SimpleNamespace(data={DOMAIN: {DATA_SETTINGS: st}}))
    return SimpleNamespace(bl=bl, clock=clock, hear=hear, addr=dev.address)


def test_every_scanner_is_read_on_every_5_s_poll(scanner_stack) -> None:
    s = scanner_stack
    s.hear(-60)
    assert s.bl.get_snapshot()["diag"]["seeded"] is True
    for _ in range(4):
        s.clock.t += 5.0
        assert s.bl.get_snapshot()["diag"]["seeded"] is True


# ── Installs on the old defaults ─────────────────────────────────────────────

class _Store:
    def __init__(self, data):
        self._data = data

    async def async_load(self):
        return self._data

    async def async_save(self, data):
        self._data = data


async def _load(stored: dict) -> dict:
    ss = SettingsStore.__new__(SettingsStore)
    ss.hass = MagicMock()
    ss.store = _Store(stored)
    ss.data = dict(DEFAULT_SETTINGS)
    return await ss.async_load()


# ── A replay keeps the recording's time ──────────────────────────────────────

def test_a_replay_runs_on_the_recorded_clock(monkeypatch) -> None:
    from custom_components.padspan_ha import capture_replay

    seen: list = []
    real = PresenceCoordinator._smooth_room

    def spy(self, *a, **k):
        seen.append(a[8] if len(a) > 8 else k.get("now"))
        return real(self, *a, **k)

    monkeypatch.setattr(PresenceCoordinator, "_smooth_room", spy)
    frames = [{"ts": 100.0 + 5 * i, "o": [{"k": "x", "a": "X", "v": {"sa": -60}, "w": {}}]}
              for i in range(3)]
    capture_replay.replay({"set": {}, "s2a": S2A}, frames)
    assert seen == [105.0, 110.0]
