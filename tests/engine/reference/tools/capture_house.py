# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Records the house that the snapshot harness gives the legacy snapshot build.

The harness `tests/golden_snapshot.py` stays as it is. It makes one fixed house:
stand-ins for Home Assistant's areas, devices, entities, states and config
entries, and PadSpan's own stores with their content. This module wraps the
legacy function `snapshot_builder._build_live_snapshot`, and it reads that house
once, before the first build runs.

What it reads becomes the file `inputs.json` of the reference set:

    clock                 the two readings of the harness's simulated clock at its second 0
    settings              the settings store's data
    home                  what the harness's stand-in for `hass.config` holds
    areas, devices,       Home Assistant's side, each list in the order of the harness's stand-in, with the keys of
    entities, states,     the contract's input messages. A device's connections and identifiers are sorted lists
    config_entries        of pairs, because the harness holds them as sets
    labels                the object store's data: each label by its key
    device_registry       the registry of device identities: each device by its id
    calibration           the calibration store's data
    model                 the house model's pinned beacons
    object_history_file   what the history's file holds when the first build loads it
    coordinator_data      the solver's last result, of which the build reads the receivers' health
    phone_keys            each phone key of the resolver of private addresses, with its key as hexadecimal text

The module imports nothing of the engine. capture.py, beside this file, records
the advertisements of the same run as a script.
"""
from __future__ import annotations

import sys
from typing import Any

LEGACY = "custom_components.padspan_ha"
DEVICE_KEYS = ("id", "name", "name_by_user", "area_id", "via_device_id", "manufacturer", "model", "sw_version", "config_entry_id")
ENTITY_KEYS = ("entity_id", "device_id", "area_id", "platform", "config_entry_id", "unique_id", "disabled_by")
HOME_KEYS = ("country", "latitude", "longitude", "time_zone")


def _pairs(value: Any) -> list[list[str]]:
    return sorted([str(item) for item in pair] for pair in (value or ()))


class HouseCapture:
    """The wrapper on the legacy build, and the house that it read."""

    def __init__(self, tools: Any) -> None:
        self.tools = tools
        self.house: dict[str, Any] | None = None
        self.builder = sys.modules[f"{LEGACY}.snapshot_builder"]
        self.const = sys.modules[f"{LEGACY}.const"]
        build, capture = self.builder._build_live_snapshot, self

        async def _build(hass: Any) -> Any:
            if capture.house is None:
                capture.house = await capture._read(hass)
            return await build(hass)

        self.builder._build_live_snapshot = _build

    def start(self) -> None:
        """Forgets the last run's house."""
        self.house = None

    async def _read(self, hass: Any) -> dict[str, Any]:
        builder, const, plain = self.builder, self.const, self.tools.plain
        held = hass.data[const.DOMAIN]
        devices = []
        for device in builder.device_registry.async_get(hass).devices.values():
            row = {key: getattr(device, key, None) for key in DEVICE_KEYS}
            row["identifiers"], row["connections"] = _pairs(device.identifiers), _pairs(device.connections)
            row["config_entries"] = sorted(str(entry) for entry in (device.config_entries or ()))
            devices.append(row)
        states = [{"entity_id": state.entity_id, "state": state.state, "attributes": plain(dict(state.attributes)),
                   "name": getattr(state, "name", None)} for state in hass.states.async_all()]
        resolver = await builder._get_ble_resolver(hass)
        clock = builder.time            # the harness's simulated clock, in the place of the `time` module
        return {
            "clock": {"monotonic_at_0": type(clock).MONO0, "wall_at_0": type(clock).EPOCH0},
            "settings": plain(dict(held[const.DATA_SETTINGS].data)),
            "home": {key: getattr(hass.config, key, None) for key in HOME_KEYS},
            "areas": [{"id": area.id, "name": area.name, "floor_id": area.floor_id}
                      for area in builder.area_registry.async_get(hass).async_list_areas()],
            "devices": devices,
            "entities": [{key: getattr(entity, key, None) for key in ENTITY_KEYS}
                         for entity in builder.entity_registry.async_get(hass).entities.values()],
            "states": states,
            "config_entries": [{"entry_id": entry.entry_id, "domain": entry.domain} for entry in hass.config_entries.async_entries()],
            "labels": plain(held[const.DATA_OBJECTS]._data),
            "device_registry": plain(held[const.DATA_DEVICE_REGISTRY]._devices),
            "calibration": plain(held[const.DATA_CALIBRATION].data),
            "model": {"beacon_positions_m": plain(held[const.DATA_MODEL].beacon_positions_m())},
            "object_history_file": plain(held["_obj_hist_store"].saved),
            "coordinator_data": plain(held["presence_coordinator"].data),
            "phone_keys": [{"canonical_id": device["canonical_id"], "name": device["name"], "irk": bytes(device["irk_bytes"]).hex()}
                           for device in resolver._devices],
        }
