# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
from __future__ import annotations

"""
REPO LOGIC NOTES

Persistent store for user-assigned object labels.
Maps MAC address (uppercase) → { label, tagged_at }

Used by the Objects / Bluetooth / Devices views to let the user
assign a human-readable label to any raw BLE advertisement address.
"""

import logging
import re
from typing import Any

from . import clock
from .const import OBJECT_STORE_KEY
from .context import Engine
from .storage.stored import Store, async_load_readable

_LOGGER = logging.getLogger(__name__)

_ADDRESS_RE = re.compile(r"^(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")


def is_address_label(label: Any) -> bool:
    """Whether a label is only a Bluetooth address. Such a label names nothing,
    and it hid the Home Assistant name of each device that held one, so neither
    label store saves it (ObjectStore.async_set, DeviceRegistry.async_set_label)."""
    return isinstance(label, str) and bool(_ADDRESS_RE.match(label.strip()))


_GENERIC_BEACON_RE = re.compile(r"^iBeacon [0-9a-f]{8}$")


def is_generic_beacon_label(label: Any) -> bool:
    """Whether a label is the name PadSpan makes for an iBeacon from its UUID's first 8 digits, `iBeacon fde3b150`.
    Every beacon of one UUID gets the same such name, so it names no device: two devices that hold it are not one
    device (device_registry's backfill, Projects T0389 A228), and a better name wins over it (device_detail)."""
    return isinstance(label, str) and bool(_GENERIC_BEACON_RE.match(label.strip()))


class ObjectStore:
    """Persistent store for user-assigned BLE object labels."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self._store: Store = Store(engine.database, OBJECT_STORE_KEY)
        self._data: dict[str, dict[str, Any]] = {}

    async def async_load(self) -> None:
        """Load the stored labels from the engine's database."""
        loaded = await async_load_readable(self._store, lambda d: isinstance(d, dict))
        if isinstance(loaded, dict):
            self._data = loaded
        else:
            self._data = {}
        _LOGGER.debug("ObjectStore loaded (%d labels)", len(self._data))

    async def async_set(self, mac: str, label: str) -> None:
        """Assign a label to a MAC address and persist. A label that is only an
        address is skipped with no error, and the old label stays."""
        if is_address_label(label):
            return
        self._data[mac.upper()] = {
            "label": label,
            "tagged_at": clock.utcnow().isoformat(),
        }
        await self._store.async_save(self._data)

    async def async_delete(self, mac: str) -> None:
        """Remove a label for a MAC address and persist."""
        self._data.pop(mac.upper(), None)
        await self._store.async_save(self._data)

    def get(self, mac: str) -> dict[str, Any] | None:
        """Return the label entry for a MAC address, or None."""
        return self._data.get(mac.upper())

    def get_label(self, mac: str) -> str | None:
        """Return just the label string for a MAC address, or None."""
        entry = self._data.get(mac.upper())
        return entry.get("label") if entry else None

    def all(self) -> dict[str, dict[str, Any]]:
        """Return a copy of all label entries."""
        return dict(self._data)
