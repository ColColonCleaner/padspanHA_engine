"""Tasmota BLE over MQTT, for PadSpan HA (EXPERIMENTAL).

Tasmota on an ESP32 (a Sonoff Dual R3, a smart plug) scans for Bluetooth and
publishes what it hears over MQTT. Switched on, PadSpan reads that the way it
reads ESPresense: each Tasmota device is a scanner, each address it lists is
a reading. Output matches bluetooth_live.py, so it merges into the live
snapshot. Off by default - Settings → Manage → Tasmota BLE.

Default Tasmota topics (FullTopic %prefix%/%topic%/):
  stat/<topic>/BLE   {"Time": ..., "BLEDevices": {"total": 2,
                       "4A9EBAAAAAAA": {"i": 0, "r": -87},
                       "D0C24BBBBBBB": {"i": 1, "n": "Some TV", "r": -76}}}
  tele/<topic>/BLE   {"Time": ..., "BLE": {"scans": .., "adverts": .., "devices": 2, ..}}

The device list comes every TelePeriod (300 s by default), on tele/ (and
stat/ when asked). A tester found it stopped after a reboot until
`cmnd/<topic>/BLEDevices` was sent, so when a device reports its scan counts
but no list, PadSpan sends that (at most once every 15 minutes per device).

A reading is as old as the message it came in, and Tasmota keeps listing a
device for BLEMaxAge (600 s by default) after it was last heard, with its
last RSSI. For room presence, on each Tasmota:
  TelePeriod 10      positioning ignores readings older than 3 polls (15 s)
  BLEMaxAge 30       a device that left stops being listed within 30 s
  BLEAddrFilter 1    the default drops random addresses: phones, AirTags, tags

The engine package's tasmota_ble.py holds the cache, the message handler and
the snapshot, and this file keeps the subscription. Phase 3 changes the
callbacks so that each message goes into the bridge's batch.
"""

from __future__ import annotations

import datetime as dt
import logging
from typing import Callable

from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN
from .quiet_errors import note as _quiet_error

_LOGGER = logging.getLogger(__name__)

# The key of this feed in the object table is in the engine package's const.py, because the snapshot build reads it.
from .engine.padspan_engine.const import DATA_TASMOTA_BLE  # noqa: E402, F401
# The engine's part of this module (the engine package's tasmota_ble.py). Each name stays importable from here, for
# this file's own code and for the bridge's other files.
from .engine.padspan_engine.tasmota_ble import (  # noqa: E402, F401
    _REQUEST_EVERY_S,
    _Scanner,
    _mac,
)
from .engine.padspan_engine.tasmota_ble import TasmotaBle as _EngineTasmotaBle  # noqa: E402


class TasmotaBle(_EngineTasmotaBle):
    """Subscribe to Tasmota BLE topics and cache readings."""

    def __init__(self, hass: HomeAssistant) -> None:
        super().__init__(hass)
        self.hass = hass
        self._unsubs: list[Callable] = []

    async def async_start(self) -> None:
        try:
            from homeassistant.components.mqtt import async_subscribe  # type: ignore
        except ImportError:
            _LOGGER.warning("MQTT integration not available — Tasmota BLE disabled")
            return
        for topic in ("stat/+/BLE", "tele/+/BLE"):
            try:
                self._unsubs.append(await async_subscribe(self.hass, topic, self._on_message, qos=0))
                _LOGGER.info("Tasmota BLE: subscribed to %s", topic)
            except Exception as err:  # noqa: BLE001
                _LOGGER.error("Tasmota BLE: subscribe failed for %s: %s", topic, err)

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            try:
                unsub()
            except Exception:  # noqa: BLE001
                _quiet_error("tasmota_ble:stop")
                pass
        self._unsubs.clear()
        await super().async_stop()

    # ── MQTT (on the event loop: @callback, as ESPresense) ───────────────

    @callback
    def _on_message(self, msg) -> None:
        super()._on_message(msg)

    def _maybe_request(self, sc: _Scanner, now: dt.datetime) -> None:
        if sc.last_list is not None and (now - sc.last_list).total_seconds() < _REQUEST_EVERY_S:
            return
        if sc.last_request is not None and (now - sc.last_request).total_seconds() < _REQUEST_EVERY_S:
            return
        sc.last_request = now
        try:
            from homeassistant.components.mqtt import async_publish  # type: ignore
            self.hass.async_create_task(async_publish(self.hass, f"cmnd/{sc.topic}/BLEDevices", ""))
            _LOGGER.debug("Tasmota BLE: asked %s for its device list", sc.topic)
        except Exception as err:  # noqa: BLE001
            _quiet_error("tasmota_ble:maybe_request")
            _LOGGER.debug("Tasmota BLE: could not ask %s for its list: %s", sc.topic, err)


async def async_setup_tasmota_ble(hass: HomeAssistant) -> TasmotaBle:
    tb = TasmotaBle(hass)
    await tb.async_start()
    # Switched off while it was subscribing: nothing to register.
    from .const import DATA_SETTINGS  # noqa: PLC0415
    st = hass.data.get(DOMAIN, {}).get(DATA_SETTINGS)
    if st is not None and not (st.data or {}).get("tasmota_ble_enabled"):
        await tb.async_stop()
        return tb
    hass.data.setdefault(DOMAIN, {})[DATA_TASMOTA_BLE] = tb
    return tb
