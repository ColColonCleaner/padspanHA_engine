# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's ingest: each batch and each input of the bridge reaches the legacy feed (CONVERSION_PLAN.md, section 7).

The legacy feed, bluetooth_live.py, keeps its rules. This module stands where
Home Assistant stood for it:

    a batch            sets the feed's two clocks, then hands each record to the path that it names
    PATH_CALLBACK      BluetoothLive._on_adv, as Home Assistant's general callback did
    PATH_SAMPLE        BluetoothLive._on_adv_sample, as the callback for one address did, and then each listener for
                       that address (BluetoothLive.listen), as a legacy module's own callback for it did
    PATH_LIST          the engine's copy of that receiver's own list (receiver_lists.py)
    PATH_LIST_END      the same copy: the entry left the list
    lists_read         the copy takes the bridge's order of the receivers, and the reseed is due at the next poll
    mqtt               after the records, each message goes to its feed's object in the object table: ESPresense
                       (espresense_mqtt.py) or Tasmota (tasmota_ble.py), at the clock of the message's time
    the input receivers   the scanner list of the snapshot, the two facts of the bridge's callbacks, and which feed
                       over MQTT is on
    a tick             sets the two clocks, then takes the feed's snapshot

A record of a callback path that carries no content takes the last content of
its path, its address and its source. The table of those contents holds a
content for CONTENT_HOLD_S of the bridge's clock after it arrived.

A message over MQTT sets the feed's clocks to its own time before its handler
runs, so a reading is as old as its message. After the last message the clocks
take the batch's time again.
"""
from __future__ import annotations

import math
from typing import Any

from . import bluetooth_live
from .bluetooth_live import BluetoothLive
from .const import DATA_ESPRESENSE_MQTT, DATA_TASMOTA_BLE, DOMAIN
from .contract import messages
from .espresense_mqtt import EspresenseMqtt
from .quiet_errors import note as _quiet_error
from .receiver_lists import EMPTY, Content, Receiver, ServiceInfo
from .tasmota_ble import TasmotaBle

SWEEP_S = 30.0
PLACES = 6
MQTT_PLACES = 4
# The key of each feed's object in the object table, by the feed's name in a message.
MQTT_KEYS = {messages.MQTT_ESPRESENSE: DATA_ESPRESENSE_MQTT, messages.MQTT_TASMOTA: DATA_TASMOTA_BLE}
# The first word of a topic that the legacy subscription of Tasmota's BLE messages took: stat/+/BLE and tele/+/BLE.
TASMOTA_KINDS = ("stat", "tele")


class MqttMessage:
    """One message over MQTT as a feed's handler reads it: the attributes of Home Assistant's message object."""

    __slots__ = ("topic", "payload")

    def __init__(self, topic: str, payload: Any) -> None:
        self.topic = topic
        self.payload = payload


def _tasmota_topic(topic: str) -> bool:
    """Whether the legacy subscription of Tasmota's BLE messages took the topic: stat/+/BLE or tele/+/BLE."""
    parts = topic.split("/")
    return len(parts) == 3 and parts[0] in TASMOTA_KINDS and parts[2] == "BLE"


def _time_of(at: Any, now: float) -> float:
    """A message's time on the clock of `now`. A message with no time, or with a time that is no finite number,
    arrived at the batch's time."""
    if isinstance(at, bool) or not isinstance(at, (int, float)):
        return now
    try:
        at = float(at)
    except OverflowError:
        return now
    return at if math.isfinite(at) else now


def _stop(feed: Any) -> None:
    """Runs the first step of the feed's `async_stop`, which clears its caches and awaits nothing. A stop that
    awaits is closed at that await."""
    step = feed.async_stop()
    try:
        step.send(None)
    except StopIteration:
        return
    step.close()


class Ingest:
    """Feeds one BluetoothLive from the bridge's messages, and the engine's two feeds over MQTT."""

    def __init__(self, live: BluetoothLive, engine: Any = None) -> None:
        self.live = live
        self.engine = engine
        self._content: dict[tuple[int, str, str], tuple[Content, float]] = {}
        self._swept = 0.0
        self.counts = {"records": 0, "unknown_paths": 0, "content_missing": 0, "mqtt": 0, "mqtt_off": 0, "mqtt_unknown": 0}

    def _content_of(self, path: int, address: str, source: str, data: Any, now: float) -> Content:
        key = (path, address, source)
        if isinstance(data, dict):
            content = Content(data)
            self._content[key] = (content, now)
            return content
        held = self._content.get(key)
        if held is None:
            self.counts["content_missing"] += 1
            return EMPTY
        return held[0]

    def _sweep(self, now: float) -> None:
        """Drops each content that arrived more than CONTENT_HOLD_S before, at most once in SWEEP_S."""
        if 0.0 <= now - self._swept < SWEEP_S:
            return
        self._swept = now
        for key in [key for key, (_content, arrived) in self._content.items() if now - arrived > messages.CONTENT_HOLD_S]:
            del self._content[key]

    def apply(self, batch: messages.Batch) -> None:
        """One batch of the bridge."""
        bluetooth_live.time.set(batch.now, batch.wall)
        live = self.live
        for record in batch.records:
            path, address, source, rssi, stamp, data = (list(record) + [None] * PLACES)[:PLACES]
            self.counts["records"] += 1
            address, source = str(address or ""), str(source or "")
            if path == messages.PATH_LIST:
                live.lists.entry(address, source, rssi, stamp, data if isinstance(data, dict) else None)
            elif path == messages.PATH_LIST_END:
                live.lists.entry_left(address, source)
            elif path == messages.PATH_CALLBACK:
                live._on_adv(ServiceInfo(address, source, rssi, stamp, self._content_of(path, address, source, data, batch.now)))
            elif path == messages.PATH_SAMPLE:
                sample = ServiceInfo(address, source, rssi, stamp, self._content_of(path, address, source, data, batch.now))
                live._on_adv_sample(sample)
                live.tell_listeners(sample)
            else:
                self.counts["unknown_paths"] += 1
        if batch.lists_read is not None:
            live.lists.whole_read(batch.lists_read)
            live._reseed_due = True
        if batch.mqtt:
            self._mqtt(batch)
        self._sweep(batch.now)

    def _feed(self, name: str) -> Any:
        """The object of one feed over MQTT in the object table, or None."""
        if self.engine is None:
            return None
        return self.engine.data.get(DOMAIN, {}).get(MQTT_KEYS[name])

    def _mqtt(self, batch: messages.Batch) -> None:
        """Each message of the batch's field `mqtt`, in its order, to the handler of its feed's object."""
        if not isinstance(batch.mqtt, (list, tuple)):
            self.counts["mqtt_unknown"] += 1
            return
        for message in batch.mqtt:
            if not isinstance(message, (list, tuple)) or len(message) < 3:
                self.counts["mqtt_unknown"] += 1
                continue
            name, topic, payload, at = (list(message) + [None])[:MQTT_PLACES]
            # A feed name that is no text, such as a list, cannot be a key of the table.
            if not isinstance(name, str) or name not in MQTT_KEYS:
                self.counts["mqtt_unknown"] += 1
                continue
            feed = self._feed(name)
            if feed is None:
                self.counts["mqtt_off"] += 1
                continue
            topic = str(topic or "")
            if name == messages.MQTT_ESPRESENSE:
                if topic.startswith(f"{feed._prefix}/devices/"):
                    handler = feed._on_device_message
                elif topic.startswith(f"{feed._prefix}/rooms/"):
                    handler = feed._on_room_message
                else:
                    self.counts["mqtt_unknown"] += 1
                    continue
            elif _tasmota_topic(topic):
                handler = feed._on_message
            else:
                self.counts["mqtt_unknown"] += 1
                continue
            at = _time_of(at, batch.now)
            bluetooth_live.time.set(at, batch.wall - (batch.now - at))
            self.counts["mqtt"] += 1
            try:
                handler(MqttMessage(topic, payload))
            except Exception:  # noqa: BLE001 - one message never stops the batch
                _quiet_error("ingest:mqtt_message")
        bluetooth_live.time.set(batch.now, batch.wall)

    def receivers(self, data: dict[str, Any]) -> None:
        """The input message of the kind `receivers`. With an engine, the keys `espresense_prefix` and `tasmota` also
        make or remove each feed's object over MQTT in the object table. A key that the message does not hold
        changes nothing."""
        live = self.live
        live.receivers = [Receiver(str(item.get("source") or ""), item) for item in data.get("receivers") or [] if isinstance(item, dict)]
        live.callbacks_held = bool(data.get("callbacks"))
        live._adv_per_address = bool(data.get("per_address"))
        if self.engine is None:
            return
        held = self.engine.data.setdefault(DOMAIN, {})
        if "espresense_prefix" in data:
            prefix = data.get("espresense_prefix")
            current = held.get(DATA_ESPRESENSE_MQTT)
            made = None
            if isinstance(prefix, str):
                made = EspresenseMqtt(self.engine)
                made.set_prefix(prefix)
            # A text that leaves no prefix, such as spaces or a slash alone, is off, as null is.
            if made is not None and made._prefix:
                if current is None or current._prefix != made._prefix:
                    held[DATA_ESPRESENSE_MQTT] = made
            elif current is not None:
                _stop(current)
                held.pop(DATA_ESPRESENSE_MQTT, None)
        if "tasmota" in data:
            current = held.get(DATA_TASMOTA_BLE)
            if data.get("tasmota") is True:
                if current is None:
                    held[DATA_TASMOTA_BLE] = TasmotaBle(self.engine)
            elif current is not None:
                _stop(current)
                held.pop(DATA_TASMOTA_BLE, None)

    def tick(self, now: float, wall: float, max_ads: int = 1000, max_age_s: int = 900, cache_age_s: float | None = None,
             cache_max_addrs: int | None = None) -> dict[str, Any]:
        """The feed's snapshot at one poll. The two cache bounds come from the settings, as the legacy poll set them."""
        bluetooth_live.time.set(now, wall)
        if cache_age_s is not None:
            self.live.cache_age_s = float(cache_age_s)
        if cache_max_addrs is not None:
            self.live.cache_max_addrs = int(cache_max_addrs)
        return self.live.get_snapshot(max_ads=max_ads, max_age_s=max_age_s)
