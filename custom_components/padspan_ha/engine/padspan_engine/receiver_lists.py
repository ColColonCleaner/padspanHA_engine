# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's copy of each receiver's own list, and the objects that stand for Home Assistant's own.

The legacy feed (bluetooth_live.py) reads four kinds of object from Home
Assistant, and each rule of it reads their attributes by name. The engine gets
the same facts in the contract's messages. The classes below carry those facts
under the attribute names that the legacy rules read, so the rules stay as they
are:

    ServiceInfo   a reading of a callback, as Home Assistant's BluetoothServiceInfoBleak
    Device        the device of a reading, as bleak's BLEDevice
    Advert        the content of a list entry, as bleak's AdvertisementData
    Receiver      a scanner, as habluetooth's BaseHaScanner, with its own list of heard devices

ReceiverLists stands where habluetooth's manager stood for the reseed. It
holds one Receiver for each source of the last whole read, in the bridge's
order, and each one's list in the order in which the entries arrived. An entry
that left a list and came back stands at the list's end, as it does in a
scanner's own table.

The bridge works out the time of a list entry. It is the receiver's own time
stamp for the address. For a receiver that keeps no stamp, it is the time of
the manager's last advertisement for the address when that receiver heard it,
which is the legacy rule for such a receiver. So `async_last_service_info`
gives nothing here, and the legacy branch that calls it keeps an entry's age.
"""
from __future__ import annotations

from typing import Any, Iterable


def _bytes_by_key(data: Any, numbers: bool) -> dict[Any, Any]:
    """Manufacturer data or service data with each value as bytes. The contract carries hexadecimal text."""
    out: dict[Any, Any] = {}
    for key, value in dict(data or {}).items():
        if numbers:
            try:
                key = int(key)
            except (TypeError, ValueError):
                pass
        try:
            out[key] = bytes.fromhex(value) if isinstance(value, str) else value
        except ValueError:
            out[key] = value
    return out


class Content:
    """The content of one advertisement, read once from the contract's object."""

    __slots__ = ("name", "local_name", "tx_power", "manufacturer_data", "service_data", "service_uuids", "connectable", "details")

    def __init__(self, data: dict[str, Any]) -> None:
        self.name = data.get("name") or ""
        self.local_name = data.get("local_name") or ""
        self.tx_power = data.get("tx_power")
        self.manufacturer_data = _bytes_by_key(data.get("manufacturer_data"), numbers=True)
        self.service_data = _bytes_by_key(data.get("service_data"), numbers=False)
        self.service_uuids = list(data.get("service_uuids") or [])
        self.connectable = data.get("connectable")
        details: dict[str, Any] = {}
        if "address_type" in data:
            details["address_type"] = data["address_type"]
        if "bluez_address_type" in data:
            details["props"] = {"AddressType": data["bluez_address_type"]}
        if data.get("details_source"):
            details["source"] = str(data["details_source"])
        self.details = details


EMPTY = Content({})


class Device:
    """The attributes of bleak's BLEDevice that the legacy rules read."""

    __slots__ = ("address", "name", "details")

    def __init__(self, address: str, content: Content) -> None:
        self.address = address
        self.name = content.name
        self.details = content.details


class Advert:
    """The attributes of bleak's AdvertisementData that the legacy rules read."""

    __slots__ = ("local_name", "manufacturer_data", "service_data", "service_uuids", "tx_power", "rssi")

    def __init__(self, rssi: Any, content: Content) -> None:
        self.local_name = content.local_name
        self.manufacturer_data = content.manufacturer_data
        self.service_data = content.service_data
        self.service_uuids = content.service_uuids
        self.tx_power = content.tx_power
        self.rssi = rssi


class ServiceInfo:
    """The attributes of Home Assistant's BluetoothServiceInfoBleak that the legacy rules read."""

    __slots__ = ("address", "name", "source", "rssi", "time", "manufacturer_data", "service_data", "service_uuids", "tx_power",
                 "connectable", "device")

    def __init__(self, address: str, source: str, rssi: Any, time: Any, content: Content) -> None:
        self.address = address
        self.name = content.name
        self.source = source
        self.rssi = rssi
        self.time = time
        self.manufacturer_data = content.manufacturer_data
        self.service_data = content.service_data
        self.service_uuids = content.service_uuids
        self.tx_power = content.tx_power
        self.connectable = content.connectable
        self.device = Device(address, content)


class Receiver:
    """A scanner: what the input message `receivers` says of it, and its own list of heard devices."""

    def __init__(self, source: str, facts: dict[str, Any] | None = None) -> None:
        facts = facts or {}
        self.source = source
        self.name = facts.get("name")
        self.connectable = facts.get("connectable")
        self.scanning = facts.get("scanning")
        self.adapter = facts.get("adapter")
        # The legacy rule reads a scanner's two modes under these names (bluetooth_live._scanning_mode).
        self.current_mode = facts.get("scan_mode")
        self.requested_mode = facts.get("requested_scan_mode")
        self.class_name = facts.get("class_name")
        self.esphome_version = facts.get("esphome_version")
        self.discovered_devices_and_advertisement_data: dict[str, tuple[Device, Advert]] = {}
        self.discovered_device_timestamps: dict[str, float] = {}


class ReceiverLists:
    """Each receiver's own list, as the bridge last read it."""

    def __init__(self) -> None:
        self._receivers: dict[str, Receiver] = {}
        self._content: dict[tuple[str, str], Content] = {}

    def entry(self, address: str, source: str, rssi: Any, time: Any, data: dict[str, Any] | None) -> None:
        """An entry of a receiver's list that is new or changed. No `data` means the entry's last content."""
        receiver = self._receivers.get(source)
        if receiver is None:
            receiver = self._receivers[source] = Receiver(source)
        if data is not None:
            self._content[(source, address)] = Content(data)
        content = self._content.get((source, address), EMPTY)
        receiver.discovered_devices_and_advertisement_data[address] = (Device(address, content), Advert(rssi, content))
        if time is None:
            receiver.discovered_device_timestamps.pop(address, None)
        else:
            receiver.discovered_device_timestamps[address] = time

    def entry_left(self, address: str, source: str) -> None:
        """An entry that left a receiver's list."""
        receiver = self._receivers.get(source)
        if receiver is None:
            return
        receiver.discovered_devices_and_advertisement_data.pop(address, None)
        receiver.discovered_device_timestamps.pop(address, None)
        self._content.pop((source, address), None)

    def whole_read(self, sources: Iterable[str]) -> None:
        """The bridge read each list to its end: `sources` names each receiver that it read, in its order.

        A receiver with an empty list stays in the copy, because the legacy reseed counts it. A receiver that the
        read no longer names leaves the copy with its list.
        """
        ordered: dict[str, Receiver] = {}
        for source in sources:
            source = str(source)
            ordered[source] = self._receivers.get(source) or Receiver(source)
        for source in set(self._receivers) - set(ordered):
            for key in [key for key in self._content if key[0] == source]:
                del self._content[key]
        self._receivers = ordered

    def async_current_scanners(self) -> list[Receiver]:
        return list(self._receivers.values())

    def async_last_service_info(self, address: str, connectable: bool) -> None:
        """Nothing: the bridge already put that time into the entry (this module's docstring)."""
        return None
