# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Records what the reference harness feeds the legacy code, and what the legacy feed gives at each poll.

The harness `tests/golden_poll.py` stays as it is. This module wraps four
methods of the legacy classes while a scenario runs:

    BluetoothLive._on_adv                  each reading of Home Assistant's general callback
    BluetoothLive._seed_from_discovered    each read of the receivers' own lists (the reseed)
    BluetoothLive.get_snapshot             each poll's snapshot of the feed
    PresenceCoordinator._async_update_data each poll's input: the device list and the feed's snapshot

From those it makes the parts of a reference set (CONVERSION_PLAN.md, section 13):

    script     the advertisement script: one JSON line for each batch of the contract and for each poll
    feed       the legacy feed's snapshot at each poll, which the engine's ingest must give from the script
    polls      the input of each poll, which the engine's solver takes
    inputs     what stays the same through a scenario: the settings, and what the harness's stand-ins hold and do.
               Those are the house model, the calibration store, the learning store and the resolver of private
               addresses. A replay of the solver makes its own stand-ins from them (solver_replay.py)

A script line is one of four objects:

    {"script": 2, ...}                 the first line: the scenario and the format's version
    {"batch": {...}}                   a batch message of the contract (padspan_engine/contract/messages.py)
    {"input": {"kind": .., "data": ..}}  an input message of the contract. The kind `receivers` comes before the
                                       first poll, and again before a poll at which the scanner list changed
    {"tick": {"now": .., "wall": ..}}  a poll at that reading of the two clocks, with the four bounds that the
                                       legacy poll gave the feed: max_ads, max_age_s, cache_age_s, cache_max_addrs

The module imports nothing of the engine, so the numbers of a record's path and the time after which a callback's
content goes again are written here again.
"""
from __future__ import annotations

import json
import sys
from typing import Any

SCRIPT_VERSION = 2
PATH_CALLBACK, PATH_LIST, PATH_LIST_END = 0, 2, 3
CONTENT_RESEND_S = 60.0
LEGACY = "custom_components.padspan_ha"
MODEL_VALUES = ("get_scanner_mappings", "beacon_positions_m", "room_geometry_m", "room_centroids_m", "scanner_positions_m",
                "scanner_absolute_z_m", "floor_base_elevations_m", "floor_stack_index", "rf_barriers_m", "adjacency")


MODEL_WRITERS = ("async_sync_floors", "async_set_adjacency", "async_prune_non_radio_scanners", "async_sync_from_snapshot",
                 "async_sync_receiver_beacon_pins")
PROBES = ((10.0, 10.0), (20.0, 30.0), (3.7, 0.1), (123.456, 7.25))


def _factor(function: Any, operation: str) -> dict[str, list[float]] | None:
    """A map conversion of the harness's stand-in as one factor for each axis: `{"divide": [dx, dy]}` or
    `{"multiply": [mx, my]}`, or None when the function gives None. The factor comes from the first probe, and the
    function must give that operation's exact result at each other probe. If it does not, the stand-in does
    something that this description cannot hold, and the tool stops."""
    results = [function(x, y, "probe") for x, y in PROBES]
    if all(result is None for result in results):
        return None
    if any(result is None for result in results):
        raise SystemExit(f"the model stand-in's map conversion gives None at some probes alone: {results}")
    (x0, y0), first = PROBES[0], results[0]
    factors = [x0 / first[0], y0 / first[1]] if operation == "divide" else [first[0] / x0, first[1] / y0]
    for (x, y), result in zip(PROBES, results):
        expected = (x / factors[0], y / factors[1]) if operation == "divide" else (x * factors[0], y * factors[1])
        if tuple(result) != expected:
            raise SystemExit(f"the model stand-in's map conversion is no {operation} by {factors}: at {(x, y)} it gives {result}")
    return {operation: factors}


def _hex_by_key(data: Any) -> dict[str, str]:
    """Manufacturer data or service data as an object of hexadecimal text."""
    out = {}
    for key, value in dict(data or {}).items():
        out[str(key)] = bytes(value).hex() if isinstance(value, (bytes, bytearray)) else str(value)
    return out


def _address_type(device: Any) -> dict[str, Any]:
    """What a receiver says of the address's type, from the device's details."""
    details = getattr(device, "details", None)
    if not isinstance(details, dict):
        return {}
    out: dict[str, Any] = {}
    if "address_type" in details:
        out["address_type"] = details["address_type"]
    if isinstance(details.get("props"), dict) and "AddressType" in details["props"]:
        out["bluez_address_type"] = details["props"]["AddressType"]
    if details.get("source"):
        out["details_source"] = str(details["source"])
    return out


def callback_content(service_info: Any) -> dict[str, Any]:
    """The content of a reading from the general callback."""
    content = {"name": getattr(service_info, "name", None) or "",
               "tx_power": getattr(service_info, "tx_power", None),
               "manufacturer_data": _hex_by_key(getattr(service_info, "manufacturer_data", None)),
               "service_data": _hex_by_key(getattr(service_info, "service_data", None)),
               "service_uuids": list(getattr(service_info, "service_uuids", None) or []),
               "connectable": getattr(service_info, "connectable", None)}
    content.update(_address_type(getattr(service_info, "device", None)))
    return content


def list_content(device: Any, advert: Any) -> dict[str, Any]:
    """The content of an entry of a receiver's own list."""
    content = {"name": getattr(device, "name", None) or "",
               "local_name": getattr(advert, "local_name", None) or "",
               "tx_power": getattr(advert, "tx_power", None),
               "manufacturer_data": _hex_by_key(getattr(advert, "manufacturer_data", None)),
               "service_data": _hex_by_key(getattr(advert, "service_data", None)),
               "service_uuids": list(getattr(advert, "service_uuids", None) or [])}
    content.update(_address_type(device))
    return content


class Capture:
    """The four wrappers and what they recorded for the scenario in work."""

    def __init__(self, tools: Any) -> None:
        self.tools = tools
        self.feed_module = sys.modules[f"{LEGACY}.bluetooth_live"]
        self.solver_module = sys.modules[f"{LEGACY}.presence_coordinator"]
        self.commands_module = sys.modules[f"{LEGACY}.websocket"]
        self.const = sys.modules[f"{LEGACY}.const"]
        self.start("")
        self._install()

    def start(self, scenario: str) -> None:
        """Forgets the last scenario."""
        self.script: list[str] = [json.dumps({"script": SCRIPT_VERSION, "scenario": scenario}, separators=(",", ":"))]
        self.feed: list[str] = []
        self.polls: list[str] = []
        self.inputs: dict[str, Any] | None = None
        self._listed: dict[tuple[str, str], tuple] = {}
        self._sent: dict[tuple[int, str, str], tuple[str, float]] = {}
        self._receivers: str | None = None

    def _clocks(self) -> dict[str, float]:
        clock = self.feed_module.time
        return {"now": clock.monotonic(), "wall": clock.time()}

    def _data(self, path: int, address: str, source: str, content: dict[str, Any]) -> dict[str, Any] | None:
        """A callback's content, or None when it equals the last one and that one went less than 60s before."""
        text, now = json.dumps(content, sort_keys=True), self.feed_module.time.monotonic()
        last = self._sent.get((path, address, source))
        if last is not None and last[0] == text and now - last[1] < CONTENT_RESEND_S:
            return None
        self._sent[(path, address, source)] = (text, now)
        return content

    def _line(self, kind: str, value: dict[str, Any]) -> None:
        self.script.append(json.dumps({kind: value}, separators=(",", ":")))

    def _receivers_input(self, live: Any) -> None:
        """Writes the input `receivers` when the scanner list that the legacy snapshot reads changed."""
        feed, receivers = self.feed_module, []
        try:
            from homeassistant.components import bluetooth  # type: ignore
            scanners = bluetooth.async_current_scanners(live.hass)
            for scanner in (scanners.values() if isinstance(scanners, dict) else scanners):
                source = feed._coerce_source(getattr(scanner, "source", None)) or ""
                connectable, scanning = getattr(scanner, "connectable", None), getattr(scanner, "scanning", None)
                adapter = getattr(scanner, "adapter", None)
                receivers.append({"source": source, "name": str(getattr(scanner, "name", None) or ""),
                                  "connectable": bool(connectable) if connectable is not None else None,
                                  "scanning": bool(scanning) if scanning is not None else None,
                                  "scan_mode": feed._scanning_mode(scanner, "current_mode"),
                                  "requested_scan_mode": feed._scanning_mode(scanner, "requested_mode"),
                                  "adapter": str(adapter) if adapter is not None else None,
                                  "class_name": type(scanner).__name__,
                                  "esphome_version": feed.esphome_version(live.hass, source)})
        except Exception:  # noqa: BLE001 - the harness's stand-in has no scanner list, and the legacy snapshot then lists none
            receivers = []
        data = {"receivers": receivers, "callbacks": bool(live._unsubs), "per_address": bool(live._adv_per_address)}
        text = json.dumps(data, sort_keys=True)
        if text != self._receivers:
            self._receivers = text
            self._line("input", {"kind": "receivers", "data": data})

    def _install(self) -> None:
        feed, solver, capture = self.feed_module.BluetoothLive, self.solver_module.PresenceCoordinator, self
        on_adv, reseed, snapshot, update = feed._on_adv, feed._seed_from_discovered, feed.get_snapshot, solver._async_update_data

        def _on_adv(live: Any, service_info: Any, change: Any = None) -> None:
            address = getattr(service_info, "address", None) or ""
            source = str(getattr(service_info, "source", None) or "")
            record = [PATH_CALLBACK, address, source, getattr(service_info, "rssi", None), getattr(service_info, "time", None),
                      capture._data(PATH_CALLBACK, address, source, callback_content(service_info))]
            capture._line("batch", {**capture._clocks(), "records": [record]})
            return on_adv(live, service_info, change)

        def _reseed(live: Any) -> None:
            manager = sys.modules["habluetooth"].get_manager()
            records, here, sources = [], set(), []
            for scanner in manager.async_current_scanners():
                source = str(scanner.source)
                sources.append(source)
                stamps = getattr(scanner, "discovered_device_timestamps", None) or {}
                for device, advert in scanner.discovered_devices_and_advertisement_data.values():
                    address = device.address
                    here.add((source, address))
                    content = list_content(device, advert)
                    state = (stamps.get(address), advert.rssi, json.dumps(content, sort_keys=True))
                    last = capture._listed.get((source, address))
                    if last == state:
                        continue
                    capture._listed[(source, address)] = state
                    # The content goes with a new entry and with a changed content. The harness's manager gives
                    # no last advertisement, so an entry's time is the receiver's own stamp alone.
                    data = content if last is None or last[2] != state[2] else None
                    records.append([PATH_LIST, address, source, advert.rssi, stamps.get(address), data])
            for source, address in sorted(set(capture._listed) - here):
                del capture._listed[(source, address)]
                records.append([PATH_LIST_END, address, source])
            capture._line("batch", {**capture._clocks(), "records": records, "lists_read": sources})
            return reseed(live)

        def _snapshot(live: Any, max_ads: int = 1000, max_age_s: int = 900) -> dict[str, Any]:
            capture._receivers_input(live)
            bounds = {"max_ads": max_ads, "max_age_s": max_age_s, "cache_age_s": live.cache_age_s,
                      "cache_max_addrs": live.cache_max_addrs}
            result = snapshot(live, max_ads=max_ads, max_age_s=max_age_s)
            capture._line("tick", {**capture._clocks(), **bounds})
            capture.feed.append(capture.tools.line(result))
            return result

        async def _update(coordinator: Any) -> Any:
            given = await capture.commands_module._live_snapshot(coordinator.hass)
            capture.polls.append(capture.tools.line(given))
            if capture.inputs is None:
                capture.inputs = capture._inputs(coordinator.hass)
                stand_in = await sys.modules[f"{LEGACY}.private_ble_resolver"].get_resolver(coordinator.hass)
                capture.inputs["resolver"] = capture.tools.plain(capture.resolver(stand_in))
            return await update(coordinator)

        feed._on_adv, feed._seed_from_discovered, feed.get_snapshot, solver._async_update_data = _on_adv, _reseed, _snapshot, _update

    def _inputs(self, hass: Any) -> dict[str, Any]:
        """What stays the same through a scenario, read at its first poll."""
        held = hass.data.get(self.const.DOMAIN, {})
        settings = held.get(self.const.DATA_SETTINGS)
        model = held.get(self.const.DATA_MODEL)
        calibration = held.get(self.const.DATA_CALIBRATION)
        out: dict[str, Any] = {"settings": self.tools.plain(dict(getattr(settings, "data", None) or {})), "model": None,
                               "calibration": None}
        if model is not None:
            values: dict[str, Any] = {}
            for name in MODEL_VALUES:
                value = getattr(model, name, None)
                values[name] = self.tools.plain(value() if callable(value) else value)
            sync_mode = getattr(model, "sync_mode", None)
            values["sync_mode"] = self.tools.plain(sync_mode() if callable(sync_mode) else sync_mode)
            values.update(self._model_stand_in(model))
            out["model"] = values
        if calibration is not None:
            out["calibration"] = self.tools.plain(getattr(calibration, "data", None))
        adaptive = held.get(self.const.DATA_ADAPTIVE)
        out["adaptive"] = self.tools.plain(getattr(adaptive, "data", None)) if adaptive is not None else None
        return out

    def _model_stand_in(self, model: Any) -> dict[str, Any]:
        """What the harness's stand-in for the house model does beside the values of MODEL_VALUES, so that a replay
        can make a stand-in that does the same."""
        fabric = getattr(model, "fabric", None)
        room_meta = getattr(model, "room_meta", None)
        to_frac, to_metres = getattr(model, "metres_to_map_frac", None), getattr(model, "map_frac_to_metres", None)
        return {"data": self.tools.plain(getattr(model, "data", None)),
                "floors_status": self.tools.plain(fabric.floors_status()) if fabric is not None else None,
                "room_meta": self.tools.plain(room_meta()) if room_meta is not None else None,
                "metres_to_map_frac": _factor(to_frac, "divide") if to_frac is not None else "absent",
                "map_frac_to_metres": _factor(to_metres, "multiply") if to_metres is not None else "absent",
                "writers": [name for name in MODEL_WRITERS if hasattr(model, name)]}

    @staticmethod
    def resolver(stand_in: Any) -> dict[str, Any]:
        """What the harness's resolver of private addresses knows: whether it has a device, and for the harness's
        own class each address with the answer that it gives for one."""
        if not stand_in.has_devices():
            return {"has_devices": False, "addresses": [], "answer": None}
        addresses = sorted(stand_in._known)
        return {"has_devices": True, "addresses": addresses, "answer": stand_in.resolve_address(addresses[0])}

    def files(self) -> dict[str, str]:
        """Each file of the reference set but the records, by its name."""
        inputs = self.tools.indented(self.inputs) + "\n" if self.inputs is not None else "null\n"
        return {"script.jsonl": "".join(line + "\n" for line in self.script),
                "feed.jsonl": "".join(line + "\n" for line in self.feed),
                "polls.jsonl": "".join(line + "\n" for line in self.polls),
                "inputs.json": inputs}
