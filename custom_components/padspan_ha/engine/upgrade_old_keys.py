# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The old keys that Home Assistant and the bridge still hold (docs/07_UPGRADE.md, 7.10).

The pre-engine version built the unique id of an entity from the key of its device, its scanner, its subzone or its light
group. It also sent a device's key in events, in the id of an NFC tag and in one attribute. So the bridge needs each key
in every form that the old version wrote. This part runs last, because every other part can add a key.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .upgrade_device_keys import DeviceKey
from .upgrade_readers import as_dict, dict_of
from .upgrade_run import Run


def create(run: Run) -> None:
    """Creates the rows of `upgrade_bridge_key` and of `upgrade_automation_key`."""
    events: dict[str, int] = {}
    attributes: dict[str, int] = {}
    others: dict[str, int] = {}
    for key, device_id in run.devices.items():
        events |= dict.fromkeys(_in_events(key), device_id)
        if key.kind == "registry":
            attributes[key.value] = device_id
        elif key.kind in ("address", "entity"):
            others[key.value] = device_id
    events |= _shared_beacons(run)
    for key_type, keys in (("event", events), ("attribute", attributes)):
        for text, device_id in keys.items():
            run.add("upgrade_automation_key", key_type=key_type, pre_engine_key=text, device_id=device_id)
    vacuums = {key: vacuum.vacuum_id for key, vacuum in run.vacuums.items()}
    _add_bridge_keys(run, "device", {**others, **attributes, **events})
    _add_bridge_keys(run, "scanner", run.scanners)
    _add_bridge_keys(run, "vacuum", vacuums)
    _add_bridge_keys(run, "subzone", run.subzones)
    _add_bridge_keys(run, "light_group", run.light_groups)


def _add_bridge_keys(run: Run, thing_type: str, keys: Mapping[str, int]) -> None:
    """One row for each key. An empty key names nothing in Home Assistant, so it gets none."""
    for text, thing_id in keys.items():
        if not text:
            continue
        thing: dict[str, Any] = {f"{thing_type}_id": thing_id}
        run.add("upgrade_bridge_key", thing_type=thing_type, pre_engine_key=text, **thing)


def _in_events(key: DeviceKey) -> list[str]:
    """Each form in which the old version wrote a key for the device itself. An event never had the id from the old device
    store. A phone's key can stand there in two byte orders."""
    value = key.value
    if key.kind in ("address", "espresense"):
        return [f"ble:{value}"]
    if key.kind == "irk":
        return [f"irk:{value}", f"irk:{bytes.fromhex(value)[::-1].hex()}"]
    if key.kind == "changing":
        return [f"ibeacon:{value}:changing"]
    return [f"{key.kind}:{value}"] if key.kind in ("ibeacon", "entity") else []


def _shared_beacons(run: Run) -> dict[str, int]:
    """Each sender of an identity that several beacons send. Its key has the identity and the address."""
    found = {}
    for text, record in as_dict(run.stores.data("shared_beacons"), "ids").items():
        for address in as_dict(dict_of(record), "macs"):
            sender = f"{text}:{address}"
            device_id = run.device(sender)
            if device_id is not None:
                found[sender] = device_id
    return found
