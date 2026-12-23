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
    the input receivers   the scanner list of the snapshot, and the two facts of the bridge's callbacks
    a tick             sets the two clocks, then takes the feed's snapshot

A record of a callback path that carries no content takes the last content of
its path, its address and its source. The table of those contents holds a
content for CONTENT_HOLD_S of the bridge's clock after it arrived.
"""
from __future__ import annotations

from typing import Any

from . import bluetooth_live
from .bluetooth_live import BluetoothLive
from .contract import messages
from .receiver_lists import EMPTY, Content, Receiver, ServiceInfo

SWEEP_S = 30.0
PLACES = 6


class Ingest:
    """Feeds one BluetoothLive from the bridge's messages."""

    def __init__(self, live: BluetoothLive) -> None:
        self.live = live
        self._content: dict[tuple[int, str, str], tuple[Content, float]] = {}
        self._swept = 0.0
        self.counts = {"records": 0, "unknown_paths": 0, "content_missing": 0}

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
        self._sweep(batch.now)

    def receivers(self, data: dict[str, Any]) -> None:
        """The input message of the kind `receivers`."""
        live = self.live
        live.receivers = [Receiver(str(item.get("source") or ""), item) for item in data.get("receivers") or [] if isinstance(item, dict)]
        live.callbacks_held = bool(data.get("callbacks"))
        live._adv_per_address = bool(data.get("per_address"))

    def tick(self, now: float, wall: float, max_ads: int = 1000, max_age_s: int = 900, cache_age_s: float | None = None,
             cache_max_addrs: int | None = None) -> dict[str, Any]:
        """The feed's snapshot at one poll. The two cache bounds come from the settings, as the legacy poll set them."""
        bluetooth_live.time.set(now, wall)
        if cache_age_s is not None:
            self.live.cache_age_s = float(cache_age_s)
        if cache_max_addrs is not None:
            self.live.cache_max_addrs = int(cache_max_addrs)
        return self.live.get_snapshot(max_ads=max_ads, max_age_s=max_age_s)
