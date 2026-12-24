# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
from __future__ import annotations

"""
Persistent follow-alert configuration store.

Stores per-device alert configs (email, on_room_change, watch_rooms) so they
survive HA restarts.  Previously these lived in session-only hass.data.
"""

import logging
from dataclasses import dataclass
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import ALERTS_STORE_KEY
from .safe_store import async_load_readable

_LOGGER = logging.getLogger(__name__)


@dataclass
class AlertStore:
    hass: HomeAssistant
    store: Store
    data: dict[str, Any]          # {addr_or_key: {email, on_room_change, watch_rooms}}

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.store = Store(hass, 1, ALERTS_STORE_KEY)
        self.data = {}

    async def async_load(self) -> dict[str, Any]:
        loaded = await async_load_readable(self.store, lambda d: isinstance(d, dict))
        if isinstance(loaded, dict):
            self.data = loaded
        else:
            self.data = {}
        return self.data

    async def async_save_config(self, addr: str, config: dict[str, Any],
                               padspan_id: str | None = None) -> None:
        """Save alert config for a single device address/key."""
        if padspan_id:
            config["padspan_id"] = padspan_id
        self.data[addr] = config
        await self.store.async_save(self.data)

    async def async_delete_config(self, addr: str) -> bool:
        """Delete alert config for a device. Returns True if it existed."""
        if addr in self.data:
            del self.data[addr]
            await self.store.async_save(self.data)
            return True
        return False

    def get_config(self, addr: str) -> dict[str, Any] | None:
        """Get alert config for a device, or None."""
        return self.data.get(addr)

    def all(self) -> dict[str, Any]:
        return dict(self.data)

    async def async_move_config(self, old: str, new: str, own: str) -> bool:
        """The bridge's answer to the engine's request `alert_move`: a device's alert goes with the device to another
        key. `own` is the new key's own address. The rule is the legacy rule of shared_beacons._move_alert, which
        wrote this store itself: the new key takes the old key's alert when neither it nor its own address has one,
        and the old key's alert goes when the two are then equal. True when it moved one."""
        from .engine.padspan_engine.alert_rules import moved  # noqa: PLC0415
        after = moved(self.data, old, new, own)
        if after is None:
            return False
        self.data = after
        await self.store.async_save(self.data)
        return True

    def rules(self) -> list[dict[str, Any]]:
        """Each alert's rule for the engine, as the input message `alert_rules` carries it: which moves send the
        alert, and whether it has an address or a target. The address and the target stay here."""
        from .engine.padspan_engine.alert_rules import rules_of  # noqa: PLC0415
        return rules_of(self.data)


def follow_alert_targets(hass: HomeAssistant, limit: int = 5) -> list[tuple[str, str]]:
    """The phones and mail Follow alerts are set to send to: each distinct
    (notify target, email) pair, in order, at most `limit`. A Follow alert with
    neither set auto-picks when it sends, so it adds none. What the notices
    that are not about one device (Vacation Mode turned off, an emergency
    alarm) send to, through presence_coordinator.async_send_follow_notice."""
    from .const import DATA_ALERTS, DOMAIN  # noqa: PLC0415
    store = (hass.data.get(DOMAIN) or {}).get(DATA_ALERTS)
    targets: list[tuple[str, str]] = []
    for cfg in ((store.all() if store else None) or {}).values():
        if not isinstance(cfg, dict):
            continue
        t = (str(cfg.get("notify_service") or "").strip(), str(cfg.get("email") or "").strip())
        if any(t) and t not in targets:
            targets.append(t)
    return targets[:limit]
