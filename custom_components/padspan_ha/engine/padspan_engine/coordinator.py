# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
from __future__ import annotations

"""
PadSpan HA — Coordinator (dataclass)
=====================================
Lightweight in-memory state holder for the integration's config-entry data.
Lives in ``engine.data[DOMAIN]["coordinator"]``.

This is NOT a HomeAssistant DataUpdateCoordinator — the BLE polling is handled
by ``PresenceCoordinator`` instead.  This class exists solely to hold config
values (cloud toggle, room_tag_map, scan interval) and bookkeeping timestamps
so that the command handlers and the snapshot build can read them without
coupling to the config entry directly.

The holder is in the engine, because the one fact that it holds beside the
config entry's values is the saved room list, `room_tag_map`, which is a
setting of the engine. The engine's start makes it and restores that list
(start.py). The config entry is Home Assistant's, so the bridge sends its
three values in the input `bridge_settings` (inputs.py). The config entry
also holds a key for the cloud hub. That key is a credential, so it stays
with the bridge, and this class has no field for it. The topic `status`
gives `as_dict()` (topics.py).
"""


import time
from dataclasses import dataclass, field
from typing import Any

from .const import DATA_COORDINATOR, DEFAULT_SCAN_INTERVAL, DOMAIN

# The object table's key of the last input `bridge_settings`. The bridge can send it before the engine's start made
# the holder, so the start reads it from here.
BRIDGE_SETTINGS = "_bridge_settings"


@dataclass
class PadSpanCoordinator:
    """Holds config-entry values and integration health timestamps."""

    # ── Config-entry values ───────────────────────────────────────────────
    scan_interval: int = DEFAULT_SCAN_INTERVAL
    enable_cloud: bool = False
    hub_url: str = ""

    # ── Runtime state ─────────────────────────────────────────────────────
    status: str = "local_only"           # "local_only" | "cloud_connected"
    cloud_reachable: bool = False
    devices: list[dict[str, Any]] = field(default_factory=list)
    room_tag_map: dict[str, list[str]] = field(default_factory=dict)
    test_presence: bool = False          # when True, sensors emit sample data

    # ── Health bookkeeping ────────────────────────────────────────────────
    last_success: str | None = None      # ISO timestamp of last successful refresh
    last_error: str | None = None        # most recent error message, cleared on success

    def ensure_defaults(self) -> None:
        """Guarantee room_tag_map is never None (simplifies downstream code)."""
        if not self.room_tag_map:
            self.room_tag_map = {}

    def mark_success(self) -> None:
        """Record a successful poll/refresh and clear any prior error."""
        self.last_success = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self.last_error = None

    def mark_error(self, err: str) -> None:
        """Record the most recent failure reason (displayed in diagnostics)."""
        self.last_error = err

    def as_dict(self) -> dict[str, Any]:
        """Serialise to a plain dict for the diagnostics WS endpoint."""
        return {
            "status": self.status,
            "cloud_enabled": self.enable_cloud,
            "cloud_reachable": self.cloud_reachable,
            "hub_url": self.hub_url,
            "scan_interval": self.scan_interval,
            "devices": self.devices,
            "room_tag_map": self.room_tag_map,
            "test_presence": self.test_presence,
            "last_success": self.last_success,
            "last_error": self.last_error,
        }

    def take_config(self, data: dict[str, Any]) -> None:
        """The config entry's three values, as the legacy setup of the config entry copied them: the cloud toggle
        as a truth value, the hub's address as text and the scan interval as a whole number. A key that the message
        does not hold keeps its value, and so does a scan interval that is no number."""
        if "enable_cloud" in data:
            self.enable_cloud = bool(data["enable_cloud"])
        if "hub_url" in data:
            self.hub_url = str(data["hub_url"] or "")
        if "scan_interval" in data:
            try:
                self.scan_interval = int(data["scan_interval"])
            except (TypeError, ValueError):
                pass


def take_input(engine: Any, data: Any) -> None:
    """An input message of the kind `bridge_settings`: the config entry's values, which only the bridge can read. The
    holder takes them at once where the engine's start made it, and the start takes the held message where it did
    not."""
    values = dict(data) if isinstance(data, dict) else {}
    held = engine.data.setdefault(DOMAIN, {})
    held[BRIDGE_SETTINGS] = values
    coord = held.get(DATA_COORDINATOR)
    if coord is not None:
        coord.take_config(values)


def status_get(engine: Any) -> dict[str, Any]:
    """Return the coordinator's current state dict for the Manage → Health tab: the body of the legacy read
    `status`, which the topic `status` gives (topics.py)."""
    coord = engine.data.get(DOMAIN, {}).get(DATA_COORDINATOR)
    entries = []
    if coord:
        entries.append(coord.as_dict())
    return {"entries": entries}
