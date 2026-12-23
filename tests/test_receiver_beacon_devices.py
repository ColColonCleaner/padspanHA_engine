# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Each receiver's own beacon is a device of its own (Projects T0389 A228).

The device registry's backfill from the object store joined every key of one label into one device. The kiosks'
beacons all carried the generic label `iBeacon fde3b150`, so nine receivers' beacons became one device, and Home
Assistant's entities, which take the registry's padspan_id as their identity, became one set for all nine. A label
now joins keys only when it can name one device, the load splits a device that holds several receiver beacons, and a
generic beacon label loses to the receiver's name."""

from __future__ import annotations

from collections import OrderedDict
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.padspan_ha import device_registry as dr_mod
from custom_components.padspan_ha.device_detail import own_device_name
from custom_components.padspan_ha.device_registry import DeviceRegistry
from custom_components.padspan_ha.object_store import is_generic_beacon_label
from custom_components.padspan_ha.receiver_beacons import RECEIVER_BEACON_UUID, is_receiver_beacon_key

RX = [f"ibeacon:{RECEIVER_BEACON_UUID}:{major}:{minor}" for major, minor in ((298, 63040), (333, 14194), (461, 65286))]
GENERIC = "iBeacon fde3b150"


def _registry(devices: dict | None = None) -> DeviceRegistry:
    r = DeviceRegistry.__new__(DeviceRegistry)
    r.hass = MagicMock()
    r._store = AsyncMock()
    r._store.async_save = AsyncMock()
    r._devices = dict(devices or {})
    r._index = {}
    r._ephemeral = OrderedDict()
    r._dirty = False
    return r


class _Objects:
    def __init__(self, entries: dict) -> None:
        self.entries = entries

    def all(self):
        return dict(self.entries)


def test_a_receiver_beacon_makes_no_home_assistant_entity():
    """The operator's choice in A228: `No entities`. The label stays (the capture and the traceback read it)."""
    from custom_components.padspan_ha.device_tracker import _labelled
    from custom_components.padspan_ha.sensor import _should_track
    kiosk = {"kind": "ibeacon", "user_label": GENERIC}
    tag = {"kind": "ibeacon", "user_label": "Keys"}
    assert not _should_track(kiosk, RX[1]) and not _labelled(RX[1], kiosk)
    assert not _should_track({**kiosk, "key": RX[0]}), "the object's own key counts where the caller gives none"
    other = "ibeacon:426c7565-4368-6172-6d42-6561636f6e73:3838:4949"
    assert _should_track(tag, other) and _labelled(other, tag)
    assert not _should_track({"kind": "ibeacon"}, other) and not _labelled(other, {"kind": "ibeacon"})


def test_a_receiver_beacons_old_device_can_be_deleted():
    """It makes no entities any more, so its label does not hold its old device: the owner's Delete passes. A
    labelled device that still makes entities is still refused."""
    import asyncio

    import custom_components.padspan_ha as pkg
    from custom_components.padspan_ha.const import DOMAIN
    coord = MagicMock()
    coord.data = {RX[1]: {"kind": "ibeacon", "user_label": GENERIC, "padspan_id": "ps_ccdc2e58a921"},
                  "ble:AA:BB:CC:DD:EE:01": {"kind": "ble", "user_label": "Keys", "padspan_id": "ps_live"}}
    hass = MagicMock()
    hass.data = {DOMAIN: {"presence_coordinator": coord}}
    dev = lambda uid: MagicMock(identifiers={(DOMAIN, uid)})  # noqa: E731
    assert asyncio.run(pkg.async_remove_config_entry_device(hass, MagicMock(), dev("ps_ccdc2e58a921"))) is True
    assert asyncio.run(pkg.async_remove_config_entry_device(hass, MagicMock(), dev("ps_live"))) is False
