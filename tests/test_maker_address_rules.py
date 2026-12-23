# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""What a radio says about an address, which decides what the built-in maker
list may say about it.

A radio must confirm an address is public (ESPHome proxies from firmware 2022.12
and Home Assistant's own Bluetooth say so; Shelly, ESPresense and Tasmota don't)
before the list counts as fact; a confirmed public address is kept in .storage,
through prunes and restarts; a random report wins and is never downgraded. With
no word from a radio, a match is only "probably".

Carried over from the online lookup's privacy tests: the same recording, now
deciding a label instead of what is sent.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from custom_components.padspan_ha import ble_enrichment as BE
from custom_components.padspan_ha import device_tables as DT
from custom_components.padspan_ha.const import DOMAIN

RANDOM_STATIC = "C4:11:22:33:44:55"  # 0xC4: bits 0x01 and 0x02 clear, so the bits would let it through
PUBLIC = "F0:18:98:12:34:56"
PROXY = "AA:BB:CC:00:00:01"  # an ESPHome proxy's scanner source: its Bluetooth MAC


@pytest.fixture(autouse=True)
def _every_address_in_a_block(monkeypatch):
    """So only the rule decides, not whether a test address happens to be listed."""
    monkeypatch.setattr(DT, "address_maker", lambda address: "Maker")


def _label(bl, mac, said=None):
    """What the snapshot's maker pass makes of this address: (fact, probably)."""
    o = {"company_name": None}
    kinds = (said, bl.known_type(mac))
    BE.apply_address_maker(o, mac, "random" if "random" in kinds else "public" if "public" in kinds else None)
    return o["company_name"], o.get("maker_guess")


class _Store:
    """Stand-in for HA's Store: what was saved is what loads."""

    def __init__(self, data=None) -> None:
        self.data = data
        self.saves = 0

    async def async_load(self):
        return self.data

    def async_delay_save(self, func, delay) -> None:
        self.data = func()
        self.saves += 1
        self.delays = getattr(self, "delays", []) + [delay]

    async def async_save(self, data) -> None:
        self.data = data
        self.saved_at_once = getattr(self, "saved_at_once", 0) + 1

    async def async_remove(self) -> None:
        self.data = None
        self.removed = True


def _bluez(addr, address_type=None):
    """HA's own adapter's BLEDevice: from BlueZ's cache (with AddressType) or
    from the mgmt side channel (the path only)."""
    props = {"Adapter": "/org/bluez/hci0"}
    if address_type:
        props["AddressType"] = address_type
    return SimpleNamespace(address=addr, name=None,
                           details={"path": "/org/bluez/hci0/dev_" + addr.replace(":", "_"), "props": props})


def _esphome(addr, address_type, source=PROXY):
    return SimpleNamespace(address=addr, name=None, details={"source": source, "address_type": address_type})


def _shelly(addr):
    return SimpleNamespace(address=addr, name=None, details={"source": "shelly"})


def _advert(addr, device, source="hci0"):
    return SimpleNamespace(address=addr, name=None, source=source, rssi=-60, time=0, device=device,
                           manufacturer_data={}, service_data={}, service_uuids=[], tx_power=None,
                           connectable=True)


def _stack(monkeypatch, cached=None, esphome_version="2024.6.0"):
    """A real BluetoothLive. `cached`: what the reseed reads from scanner hci0
    ({addr: BLEDevice}). `esphome_version`: the firmware of the ESPHome proxy
    PROXY, kept as bleak-esphome keeps it (None: not known)."""
    import functools
    import sys
    import time
    from custom_components.padspan_ha import bluetooth_live as BL

    adv = SimpleNamespace(rssi=-60, local_name=None, manufacturer_data={}, service_data={},
                          service_uuids=[], tx_power=None)
    cached = cached or {}
    scanner = SimpleNamespace(
        source="hci0",
        discovered_devices_and_advertisement_data={a: (d, adv) for a, d in cached.items()},
        discovered_device_timestamps={a: time.monotonic() for a in cached})
    client_data = SimpleNamespace(device_info=SimpleNamespace(esphome_version=esphome_version))
    proxy = SimpleNamespace(
        source=PROXY, discovered_devices_and_advertisement_data={}, discovered_device_timestamps={},
        connector=SimpleNamespace(client=functools.partial(object, client_data=client_data)))
    manager = SimpleNamespace(async_current_scanners=lambda: [scanner, proxy])
    monkeypatch.setitem(sys.modules, "habluetooth", SimpleNamespace(get_manager=lambda: manager))
    return BL, BL.BluetoothLive(SimpleNamespace(data={DOMAIN: {}}))


def _age(bl, addr, seconds):
    import datetime as dt

    for rec in bl._seen_by_source[addr].values():
        rec.seen = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=seconds)


def _prune(bl, addr):
    _age(bl, addr, 5 * 3600)
    bl.cache_age_s = 4 * 3600.0
    bl.get_snapshot(max_ads=100, max_age_s=4 * 3600)
    assert addr not in bl._seen_by_source


@pytest.mark.asyncio
async def test_setup_reads_the_kept_addresses_and_removes_the_old_lookups_answers(monkeypatch) -> None:
    import homeassistant.helpers.storage as hs
    from custom_components.padspan_ha import bluetooth_live as BL
    from custom_components.padspan_ha.const import PUBLIC_ADDRESSES_STORE_KEY, VENDOR_CACHE_STORE_KEY

    opened = {}

    def _store(hass, version, key):
        opened[key] = _Store({"rule": BL.PUBLIC_STORE_RULE, "addresses": {PUBLIC: 1761900000}})
        return opened[key]

    monkeypatch.setattr(hs, "Store", _store)
    bl = await BL.async_setup_bluetooth_live(SimpleNamespace(data={DOMAIN: {}}))
    assert bl._public == {PUBLIC: 1761900000}
    assert opened[VENDOR_CACHE_STORE_KEY].removed is True
    assert not getattr(opened[PUBLIC_ADDRESSES_STORE_KEY], "removed", False)


def test_the_proxy_version_is_read_from_its_scanner_or_its_config_entry(monkeypatch) -> None:
    BL, bl = _stack(monkeypatch, esphome_version="2024.6.0")
    assert BL.esphome_version(SimpleNamespace(), PROXY.lower()) == "2024.6.0"
    # No scanner holds it: HA's ESPHome config entry (runtime_data.device_info).
    BL, bl = _stack(monkeypatch, esphome_version=None)
    di = SimpleNamespace(mac_address="AA:BB:CC:00:00:00", bluetooth_mac_address=PROXY, esphome_version="2022.11.5")
    entries = [SimpleNamespace(runtime_data=None), SimpleNamespace(runtime_data=SimpleNamespace(device_info=di))]
    ha = SimpleNamespace(config_entries=SimpleNamespace(async_entries=lambda domain: entries if domain == "esphome" else []))
    assert BL.esphome_version(ha, PROXY) == "2022.11.5"
    assert BL.esphome_version(ha, "AA:BB:CC:00:00:00") == "2022.11.5"   # the network MAC as the source
    assert BL.esphome_version(ha, "AA:BB:CC:00:00:09") is None
    assert BL.esphome_version(SimpleNamespace(), PROXY) is None
    for v, ok in (("2022.11.5", False), ("2022.12.0", True), ("2022.12.0-dev", False), ("2024.6.0", True),
                  ("", False), (None, False), ("garbage", False)):
        assert BL.esphome_sends_address_type(v) is ok, v
