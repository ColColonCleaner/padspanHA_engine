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

from padspan_engine import device_registry as dr_mod
from padspan_engine.device_registry import DeviceRegistry
from padspan_engine.receiver_beacons import RECEIVER_BEACON_UUID, is_receiver_beacon_key

RX = [f"ibeacon:{RECEIVER_BEACON_UUID}:{major}:{minor}" for major, minor in ((298, 63040), (333, 14194), (461, 65286))]
GENERIC = "iBeacon fde3b150"


def _registry(devices: dict | None = None) -> DeviceRegistry:
    r = DeviceRegistry.__new__(DeviceRegistry)
    r.engine = MagicMock()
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


@pytest.mark.asyncio
async def test_the_backfill_never_joins_receiver_beacons_or_a_generic_name():
    reg = _registry()
    objects = _Objects({
        RX[0]: {"label": GENERIC, "tagged_at": "2026-12-16T10:00:00+00:00"},
        RX[1]: {"label": GENERIC, "tagged_at": "2026-12-16T10:00:00+00:00"},
        RX[2]: {"label": GENERIC, "tagged_at": "2026-12-16T10:00:00+00:00"},
        "ibeacon:5e5e5e5e-0000-4000-8000-000000000003:100:1": {"label": "iBeacon 97d29f81"},
        "ibeacon:5e5e5e5e-0000-4000-8000-000000000003:100:2": {"label": "iBeacon 97d29f81"},
        # The same tag under two keys, as the label set cross-stores it: one device, as before.
        "ble:AA:BB:CC:DD:EE:01": {"label": "Keys"},
        "irk:0011223344556653a85a5a5a0addeeff": {"label": "Keys"},
    })
    await reg.async_migrate_from_object_store(objects)
    pids = {k: reg.resolve(k) for k in objects.entries}
    assert len({pids[k] for k in RX}) == 3, "each receiver's beacon is a device of its own"
    assert pids["ibeacon:5e5e5e5e-0000-4000-8000-000000000003:100:1"] != pids["ibeacon:5e5e5e5e-0000-4000-8000-000000000003:100:2"]
    assert pids["ble:AA:BB:CC:DD:EE:01"] == pids["irk:0011223344556653a85a5a5a0addeeff"]
    assert all(reg._devices[pids[k]]["label"] is None for k in RX), "a generic beacon name is no device's label"
    assert reg._devices[pids["ble:AA:BB:CC:DD:EE:01"]]["label"] == "Keys"


@pytest.mark.asyncio
async def test_the_load_splits_the_device_that_one_label_joined(monkeypatch):
    joined = {"ps_2ad52d0f70b3": {"padspan_id": "ps_2ad52d0f70b3", "created_at": "2026-12-16T10:00:00+00:00",
                                  "label": GENERIC, "labeled_at": "2026-12-16T10:00:00+00:00", "device_type": "unknown",
                                  "identities": [{"kind": "ibeacon", "value": k} for k in RX],
                                  "merged_from": [], "meta": {}},
              "ps_000000000001": {"padspan_id": "ps_000000000001", "label": "Keys", "identities": [
                  {"kind": "mac", "value": "ble:AA:BB:CC:DD:EE:01"}], "merged_from": [], "meta": {}}}
    monkeypatch.setattr(dr_mod, "async_load_readable", AsyncMock(return_value={"devices": joined}))
    reg = _registry()
    await reg.async_load()
    pids = [reg.resolve(k) for k in RX]
    assert pids[0] == "ps_2ad52d0f70b3", "the first key keeps the device, so its Home Assistant device stays"
    assert len(set(pids)) == 3
    assert all(reg._devices[p]["label"] is None and len(reg._devices[p]["identities"]) == 1 for p in pids)
    assert reg._devices["ps_000000000001"]["label"] == "Keys"
    assert reg._store.async_save.await_count == 1
    # The next start finds nothing to change and saves nothing.
    monkeypatch.setattr(dr_mod, "async_load_readable", AsyncMock(return_value={"devices": reg._devices}))
    again = _registry()
    await again.async_load()
    assert again._store.async_save.await_count == 0


@pytest.mark.asyncio
async def test_a_receiver_beacon_the_owner_named_keeps_its_name(monkeypatch):
    named = {"ps_1": {"padspan_id": "ps_1", "label": "Kitchen kiosk", "identities": [{"kind": "ibeacon", "value": RX[0]}],
                      "merged_from": [], "meta": {}}}
    monkeypatch.setattr(dr_mod, "async_load_readable", AsyncMock(return_value={"devices": named}))
    reg = _registry()
    await reg.async_load()
    assert reg._devices["ps_1"]["label"] == "Kitchen kiosk" and reg._store.async_save.await_count == 0
