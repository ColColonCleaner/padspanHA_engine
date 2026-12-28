"""ESPresense MQTT ingestion for PadSpan HA (EXPERIMENTAL).

Subscribes to ESPresense MQTT topics and maintains an in-memory cache of
BLE advertisements from ESPresense scanner nodes.  Output format matches
bluetooth_live.py so data merges seamlessly into the live snapshot pipeline.

Off by default — enable via Settings → Manage → ESPresense MQTT.

ESPresense MQTT topic structure (prefix default: "espresense"):
  espresense/devices/{device_id}/{node_id}    — per-device, per-scanner reading
  espresense/rooms/{node_id}/status           — online/offline (LWT, retained)
  espresense/rooms/{node_id}/telemetry        — IP, firmware, uptime (non-retained, every 15s)
  espresense/rooms/{node_id}/name             — human-readable room name (retained)

CRITICAL: each ESPresense node publishes to a DIFFERENT topic for the same device.
  espresense/devices/irk:abc123/living-room   ← from living-room scanner
  espresense/devices/irk:abc123/bedroom       ← from bedroom scanner
The node_id (scanner identity) is ONLY in the topic path, NOT in the JSON payload.

ESPresense encodes rssi, distance, var as JSON STRINGS ("−72.35"), not numbers.
MAC addresses are lowercase 12-char hex without separators ("aabbccddeeff").

The engine package's espresense_mqtt.py holds the cache, the message handlers
and the snapshot, and this file keeps the subscription. Phase 3 changes the
callbacks so that each message goes into the bridge's batch.
"""

from __future__ import annotations

import logging
from typing import Callable

from homeassistant.core import HomeAssistant, callback

from .const import DATA_ESPRESENSE_MQTT, DOMAIN
from .quiet_errors import note as _quiet_error
# The engine's part of this module (the engine package's espresense_mqtt.py). Each name stays importable from here,
# for this file's own code and for the bridge's other files.
from .engine.padspan_engine.espresense_mqtt import (  # noqa: F401
    RANDOM_KIND_IDS,
    _normalize_mac,
    _now,
    random_kind_id,
)
from .engine.padspan_engine.espresense_mqtt import EspresenseMqtt as _EngineEspresenseMqtt

_LOGGER = logging.getLogger(__name__)


class EspresenseMqtt(_EngineEspresenseMqtt):
    """Subscribe to ESPresense MQTT topics and cache BLE advertisements."""

    def __init__(self, hass: HomeAssistant) -> None:
        super().__init__(hass)
        self.hass = hass
        self._unsubs: list[Callable] = []

    async def async_start(self, topic_prefix: str = "espresense") -> None:
        """Subscribe to ESPresense MQTT topics."""
        self._prefix = topic_prefix.strip().rstrip("/")
        try:
            from homeassistant.components.mqtt import async_subscribe  # type: ignore
        except ImportError:
            _LOGGER.warning("MQTT integration not available — ESPresense ingestion disabled")
            return

        # espresense/devices/{device_id}/{node_id} — BLE advertisement data
        await self._sub(async_subscribe, f"{self._prefix}/devices/#", self._on_device_message)
        # espresense/rooms/{node_id}/# — status, telemetry, name, settings
        await self._sub(async_subscribe, f"{self._prefix}/rooms/#", self._on_room_message)

    async def _sub(self, subscribe_fn, topic, callback) -> None:
        """Subscribe to a topic with error handling."""
        try:
            unsub = await subscribe_fn(self.hass, topic, callback, qos=0)
            self._unsubs.append(unsub)
            _LOGGER.info("ESPresense MQTT: subscribed to %s", topic)
        except Exception as e:
            _LOGGER.error("ESPresense MQTT: subscribe failed for %s: %s", topic, e)

    async def async_stop(self) -> None:
        """Unsubscribe from all MQTT topics."""
        for unsub in self._unsubs:
            try:
                unsub()
            except Exception:
                _quiet_error("espresense_mqtt:stop")
                pass
        self._unsubs.clear()
        await super().async_stop()

    # @callback: on the event loop. Without it HA's MQTT client runs a
    # subscriber in a worker thread, and these inserts raced the snapshot
    # iterating the same dicts ("dictionary changed size during
    # iteration", swallowed: that build had no ESPresense at all).
    @callback
    def _on_device_message(self, msg) -> None:
        super()._on_device_message(msg)

    @callback
    def _on_room_message(self, msg) -> None:
        super()._on_room_message(msg)


async def async_setup_espresense_mqtt(hass: HomeAssistant, topic_prefix: str = "espresense") -> EspresenseMqtt:
    """Create and start the ESPresense MQTT subscriber."""
    esp = EspresenseMqtt(hass)
    await esp.async_start(topic_prefix)
    hass.data.setdefault(DOMAIN, {})[DATA_ESPRESENSE_MQTT] = esp
    return esp
