# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A real engine feed for the tests that came from the legacy suite, and two fake receivers that report over MQTT.

A legacy test of the Bluetooth feed made a `BluetoothLive` with a stand-in for
Home Assistant, put a fake of habluetooth's manager into `sys.modules`, and
ran on this machine's clocks. `live_feed` gives the same three things in the
engine's form, so such a test keeps its fakes and its assertions:

    the clocks     the feed's module reads the module `time`, so a test can patch `time.monotonic` as before
    the manager    the reseed reads the test's fake manager in place of the engine's copy of the receivers' lists
    the receivers  the receiver list that the input message `receivers` gives the engine

The two fake receivers over MQTT make the messages that a real node sends, at
the times that a real node sends them, on the clock of a batch's `now`. No
fake sleeps. Each message carries its time, and `batches_until` puts the
messages into the bridge's batches of 100ms:

    FakeEspresenseNode   an ESPresense node: a report of each device it hears, and its room messages
    FakeTasmota          a Tasmota device that lists what it hears at each TelePeriod. After a reboot it sends its
                         scan counts alone until it gets the list request, so it answers only after a request
"""
from __future__ import annotations

import json
import math
import time
from types import SimpleNamespace
from typing import Any, Callable, Iterable


def live_feed(monkeypatch, manager: Any = None, receivers: Iterable[Any] = (), settings: dict[str, Any] | None = None):
    """The feed's module and a BluetoothLive of it."""
    from padspan_engine import bluetooth_live as BL
    from padspan_engine.const import DATA_SETTINGS, DOMAIN

    monkeypatch.setattr(BL, "time", time)
    counts: dict[str, int] = {}

    def bump(event: str, n: int = 1) -> None:
        counts[event] = counts.get(event, 0) + n

    data = {DOMAIN: {DATA_SETTINGS: SimpleNamespace(data=dict(settings))} if settings is not None else {}}
    bl = BL.BluetoothLive(SimpleNamespace(data=data, counts=counts, bump=bump))
    if manager is not None:
        bl.lists = manager
    bl.receivers = list(receivers)
    return BL, bl


# ── Receivers over MQTT ──────────────────────────────────────────────────────

# The bridge's ingest window (contract/messages.py, Batch).
WINDOW_S = 0.1
# The bridge's two clocks at the fakes' second 0, as in the reference sets.
MONO0, WALL0 = 10_000.0, 1_790_000_000.0

# The figures of an ESPresense node come from the firmware's source, the tag v5.0.1 of ESPresense/ESPresense. The
# repository holds no copy of that source.
# main/defaults.h, DEFAULT_SKIP_MS 5000: a node reports a device once in each interval of this length while the device
# stays in place.
ESPRESENSE_SKIP_MS = 5000
# main/defaults.h, DEFAULT_SKIP_DISTANCE 0.5: a device that moved at least this far, in metres, since its last report
# can get a report before the interval's end.
ESPRESENSE_SKIP_DISTANCE_M = 0.5
# main/defaults.h, DEFAULT_MAX_DIVISOR 10: an early report goes only in the last part of the interval, which is the
# interval divided by a number from 2 to this one. A longer movement gives the smaller number.
ESPRESENSE_MAX_DIVISOR = 10
# main/defaults.h, MAX_TIME_SLOTS 64: a device's first report waits for the slot of its id in the interval.
ESPRESENSE_TIME_SLOTS = 64
# main/main.cpp, sendTelemetry: a node sends its telemetry at most once in 15000ms. The legacy module's docstring
# (custom_components/padspan_ha/espresense_mqtt.py) says every 15s.
ESPRESENSE_TELEMETRY_S = 15.0
# The fake's own figure: the node's clock at the fakes' second 0, in ms. A real node's loop does not run on the
# millisecond of an interval's end, and this figure keeps the fake's steps of 100ms off it.
ESPRESENSE_CLOCK_MS = 37
# The calibrated signal at 1m of the legacy tests' payloads (the key rssi@1m).
ESPRESENSE_RSSI_AT_1M = -59

# The legacy module's docstring (custom_components/padspan_ha/tasmota_ble.py) is the one source of both figures:
# the device list comes every TelePeriod, 300s by default, and its advice for room presence is TelePeriod 10.
TASMOTA_TELE_PERIOD_S = 300.0
TASMOTA_TELE_PERIOD_PRESENCE_S = 10.0
# The fake's own time from the list request to its answer on stat/<topic>/BLE. It is no measured figure.
TASMOTA_ANSWER_S = 0.5


def _tick(seconds: float) -> int:
    """A time in seconds as a count of the fakes' 100ms steps."""
    return int(round(seconds / WINDOW_S))


class FakeEspresenseNode:
    """An ESPresense node over MQTT: its status and its name at its start, its telemetry every
    ESPRESENSE_TELEMETRY_S, and a report of each device that it hears.

    The report times follow the firmware's rule (main/BleFingerprint.cpp, the function report). A device's first
    report waits for the slot of its id in the interval of skip_ms that is in work. After a report, the next one
    is due at the interval's end. Before a report is due, it goes only when the device moved at least
    skip_distance since its last report, and only in the interval's last part: skip_ms divided by a number from 2
    to max_divisor, which is smaller for a longer movement. The payload holds the keys that the engine's handler
    reads: rssi and distance as text, the bare hexadecimal MAC, the id, the name and rssi@1m. `distance(t)` gives
    the device's distance in metres at the fake's second t, or None while the node does not hear it.
    """

    def __init__(self, node: str = "node_den", room: str = "Den", prefix: str = "espresense", skip_ms: int = ESPRESENSE_SKIP_MS,
                 skip_distance: float = ESPRESENSE_SKIP_DISTANCE_M, max_divisor: int = ESPRESENSE_MAX_DIVISOR,
                 clock_ms: int = ESPRESENSE_CLOCK_MS) -> None:
        self.node, self.room, self.prefix = node, room, prefix
        self.skip_ms, self.skip_distance, self.max_divisor, self.clock_ms = int(skip_ms), skip_distance, max_divisor, clock_ms
        self.devices: dict[str, dict[str, Any]] = {}
        self.sent: list[list[Any]] = []
        self._step = -1

    def track(self, device_id: str, mac: str, distance: Callable[[float], float | None], name: str = "") -> None:
        self.devices[device_id] = {"mac": mac.replace(":", "").lower(), "distance": distance, "name": name,
                                   "next_ms": None, "last_distance": 0.0}

    @staticmethod
    def slot(device_id: str) -> int:
        """The slot of a device's id in a report interval: the djb2 hash of the id in 32 bits, modulo the slot count."""
        value = 5381
        for byte in device_id.encode("utf-8"):
            value = (value * 33 + byte) & 0xFFFFFFFF
        return value % ESPRESENSE_TIME_SLOTS

    def _message(self, topic: str, payload: Any, second: float) -> list[Any]:
        text = payload if isinstance(payload, str) else json.dumps(payload)
        message = ["espresense", f"{self.prefix}/{topic}", text, MONO0 + second]
        self.sent.append(message)
        return message

    def _report_due(self, device_id: str, device: dict[str, Any], now_ms: int, distance: float) -> bool:
        if device["next_ms"] is None:
            # The first report of an id: the start of the interval in work, and the id's slot in it.
            device["next_ms"] = now_ms // self.skip_ms * self.skip_ms + self.slot(device_id) * (self.skip_ms // ESPRESENSE_TIME_SLOTS)
        if now_ms >= device["next_ms"]:
            return True
        moved = abs(distance - device["last_distance"])
        if self.skip_distance <= 0 or moved < self.skip_distance:
            return False
        # The whole doublings of skip_distance in the movement lower the divisor, so a longer movement reports sooner.
        doublings = int(math.log2(math.floor(2.0 ** min(moved / self.skip_distance, 60.0) + 0.5)))
        early_ms = self.skip_ms // max(2, min(self.max_divisor, self.max_divisor - doublings))
        return now_ms >= device["next_ms"] - early_ms

    def messages_until(self, second: float) -> list[list[Any]]:
        """Each message from the last call to the fake's second `second`, in the order in which the node sends it."""
        out: list[list[Any]] = []
        for step in range(self._step + 1, _tick(second) + 1):
            at = step * WINDOW_S
            if step == 0:
                out.append(self._message(f"rooms/{self.node}/status", "online", at))
                out.append(self._message(f"rooms/{self.node}/name", self.room, at))
            heard = 0
            for device_id, device in self.devices.items():
                distance = device["distance"](at)
                if distance is None:
                    continue
                heard += 1
                now_ms = int(round(at * 1000)) + self.clock_ms
                if not self._report_due(device_id, device, now_ms, distance):
                    continue
                # The next report is due at the end of the interval in work.
                device["next_ms"] = now_ms + (self.skip_ms - now_ms % self.skip_ms) % self.skip_ms
                device["last_distance"] = distance
                rssi = ESPRESENSE_RSSI_AT_1M - 20.0 * math.log10(max(distance, 0.1))
                payload = {"id": device_id, "mac": device["mac"], "rssi@1m": ESPRESENSE_RSSI_AT_1M,
                           "rssi": f"{rssi:.2f}", "distance": f"{distance:.2f}"}
                if device["name"]:
                    payload["name"] = device["name"]
                out.append(self._message(f"devices/{device_id}/{self.node}", payload, at))
            if step % _tick(ESPRESENSE_TELEMETRY_S) == 0:
                out.append(self._message(f"rooms/{self.node}/telemetry",
                                         {"ip": "203.0.113.21", "ver": "v5.0.1", "uptime": int(at), "count": heard}, at))
        self._step = max(self._step, _tick(second))
        return out


class FakeTasmota:
    """A Tasmota device that scans for Bluetooth: a message on tele/<topic>/BLE at each TelePeriod.

    It lists each device that it hears (`devices`: the 12-hexadecimal key and its RSSI). After a reboot it sends
    its scan counts alone, `{"BLE": {...}}`, until it gets the list request. TASMOTA_ANSWER_S after the request it
    answers with its list on stat/<topic>/BLE, and it lists at each TelePeriod after that.
    """

    def __init__(self, topic: str = "plug_den", devices: dict[str, int] | None = None,
                 tele_period_s: float = TASMOTA_TELE_PERIOD_S, rebooted: bool = True) -> None:
        self.topic = topic
        self.devices = dict(devices or {})
        self.tele_period_s = tele_period_s
        self.listing = not rebooted
        self.requests: list[float] = []
        self.sent: list[list[Any]] = []
        self._answer_at: int | None = None
        self._step = -1

    def request(self, topic: str, second: float) -> bool:
        """The bridge publishes cmnd/<topic>/BLEDevices at the fake's second `second`."""
        if topic != self.topic:
            return False
        self.requests.append(second)
        self._answer_at = _tick(second + TASMOTA_ANSWER_S)
        return True

    def _list(self) -> dict[str, Any]:
        devices: dict[str, Any] = {"total": len(self.devices)}
        for index, (key, rssi) in enumerate(self.devices.items()):
            devices[key] = {"i": index, "r": rssi}
        return {"Time": "2026-01-01T00:00:00", "BLEDevices": devices}

    def _message(self, kind: str, payload: dict[str, Any], step: int) -> list[Any]:
        message = ["tasmota", f"{kind}/{self.topic}/BLE", json.dumps(payload), MONO0 + step * WINDOW_S]
        self.sent.append(message)
        return message

    def messages_until(self, second: float) -> list[list[Any]]:
        """Each message from the last call to the fake's second `second`, in the order in which the device sends it."""
        out: list[list[Any]] = []
        period = _tick(self.tele_period_s)
        for step in range(self._step + 1, _tick(second) + 1):
            if self._answer_at is not None and step >= self._answer_at:
                self._answer_at = None
                self.listing = True
                out.append(self._message("stat", self._list(), step))
            if step % period == 0:
                if self.listing:
                    out.append(self._message("tele", self._list(), step))
                else:
                    counts = {"scans": 10 * step, "adverts": 40 * step, "devices": len(self.devices), "resets": 0}
                    out.append(self._message("tele", {"Time": "2026-01-01T00:00:00", "BLE": counts}, step))
        self._step = max(self._step, _tick(second))
        return out


def mqtt_batch(second: float, messages: list[list[Any]]) -> Any:
    """The bridge's batch at the end of the window that ends at the fakes' second `second`."""
    from padspan_engine.contract.messages import Batch

    return Batch(now=MONO0 + second, wall=WALL0 + second, mqtt=sorted(messages, key=lambda m: m[3]))


def batches_until(fakes: Iterable[Any], start: float, end: float) -> Iterable[tuple[float, Any]]:
    """Each window of WINDOW_S from `start` to `end` that holds a message of a fake, as (second, batch)."""
    fakes = list(fakes)
    for step in range(_tick(start) + 1, _tick(end) + 1):
        second = step * WINDOW_S
        messages = [message for fake in fakes for message in fake.messages_until(second)]
        if messages:
            yield second, mqtt_batch(second, messages)
