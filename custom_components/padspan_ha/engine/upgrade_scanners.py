# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the scanners are upgraded (docs/07_UPGRADE.md, 7.6).

The pre-engine version had no list of its scanners. A scanner was a key, and each store that said something about one used
that key. So this part collects the scanners from all of these stores. Where a scanner is in the house comes with the part for the
objects.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .upgrade_device_keys import names_scanner
from .upgrade_readers import as_dict, as_list, as_number, dict_of, seconds_ms, time_ms
from .upgrade_run import Run

SETTINGS = "padspan_ha.settings"
MODEL = "padspan_ha.model"
LARGEST_OFFSET_DB = 20.0
WEAKEST_RSSI_DBM, STRONGEST_RSSI_DBM = -110.0, -30.0


def create(run: Run) -> None:
    """Creates the row of each scanner, and the rooms' ids in ESPresense Companion."""
    settings, model = run.stores.data("settings"), run.stores.data("model")
    rooms = as_dict(model, "scanners")
    offsets, weakest = as_dict(settings, "scanner_offsets"), as_dict(settings, "scanner_min_rssi")
    lost, disabled = as_dict(settings, "lost_radios"), as_dict(settings, "disabled_radios")
    excluded = {str(key): as_dict(as_dict(settings, "excluded_since"), str(key)) for key in _excluded(settings)}
    devices = {str(scanner["source"]): scanner for scanner in run.facts.scanners}
    looks = as_dict(run.stores.data("house3d"), "devices").items()
    with_look = [key for key, look in looks if as_dict(dict_of(look), "recipe") and names_scanner(key)]
    known = [as_dict(run.stores.data("fabric"), "scanner_positions_m"), rooms, offsets, weakest, with_look]
    named = {key for places in (*known, lost, disabled, excluded) for key in places}
    cleared = as_dict(run.stores.data("calibration"), "cleared")
    aside = as_dict(as_dict(run.stores.data("vacuum"), "cleanup"), "aside")
    if "" in named:
        run.notes.add(SETTINGS, "scanner", "scanner_without_key")
    for key in sorted(named - {""}):
        device = devices.get(key, {})
        retired_ms = time_ms(as_dict(lost, key).get("marked_at")) or run.now_ms if key in lost else None
        since = [
            seconds_ms(excluded.get(key, {}).get("since")),
            time_ms(as_dict(disabled, key).get("marked_at")),
        ]
        is_disabled = (key in excluded or key in disabled) and retired_ms is None
        run.scanners[key] = run.add(
            "scanner",
            home_assistant_device_id=device.get("device_id"),
            room_id=_room(run, key, as_dict(rooms, key), device),
            **_feed(key),
            rssi_offset_db=_offset(run, key, offsets.get(key)),
            weakest_accepted_rssi_dbm=_weakest(run, key, weakest.get(key)),
            disabled_since_ms=min((time for time in since if time), default=run.now_ms) if is_disabled else None,
            disabled_notice_dismissed=int(is_disabled and excluded.get(key, {}).get("keep_off") is True),
            # A person deleted the scanner's calibration then, or said that somebody had moved the scanner.
            calibration_start_ms=max(
                filter(None, (time_ms(cleared.get(key)), time_ms(as_dict(aside, key).get("before")))), default=None
            ),
            retired_ms=retired_ms,
        )
    _add_espresense_rooms(run, as_dict(settings, "espresense_room_map"))


def scanner_of_the_past(run: Run, key: str) -> int:
    """The `id` of a scanner that a record from the past names. Where no other store names it, the first call creates its row.
    One that Home Assistant no longer has is retired. For a node of ESPresense or Tasmota, nothing says that it is gone.
    """
    if key not in run.scanners:
        device = next((scanner for scanner in run.facts.scanners if scanner["source"] == key), None)
        feed = _feed(key)
        is_gone = device is None and feed["feed_type"] == "home_assistant"
        run.scanners[key] = run.add(
            "scanner",
            home_assistant_device_id=device["device_id"] if device else None,
            **feed,
            retired_ms=run.now_ms if is_gone else None,
        )
    return run.scanners[key]


def _excluded(settings: Mapping[str, Any]) -> list[Any]:
    return [key for key in as_list(settings, "excluded_scanners") if key]


def _feed(key: str) -> dict[str, Any]:
    """The feed and the id in it. A scanner of Home Assistant has no first part, and its id is its Bluetooth address."""
    for feed in ("espresense", "tasmota"):
        first, _, rest = key.partition("_")
        if first == feed and rest:
            return {"feed_type": feed, "feed_source_id": rest}
    return {"feed_type": "home_assistant", "feed_source_id": key}


def _room(run: Run, key: str, stored: Mapping[str, Any], device: Mapping[str, Any]) -> int | None:
    """The room of a scanner with no device in Home Assistant. With a device, the area gives the room, and a note names the
    room that a person chose in PadSpan when it is another one."""
    name = str(stored.get("room") or "")
    if not name:
        return None
    if not device.get("device_id"):
        return run.house.room_of_the_past(run, name)
    area = next((area["name"] for area in run.facts.areas if area["area_id"] == device.get("area_id")), None)
    if stored.get("source_type") == "manual" and area != name:
        run.notes.add(MODEL, "scanner", "scanner_room_from_home_assistant", key, old_value=name, new_value=area)
    return None


def _offset(run: Run, key: str, stored: Any) -> float:
    offset = as_number(stored) or 0.0
    kept = min(max(offset, -LARGEST_OFFSET_DB), LARGEST_OFFSET_DB)
    if kept != offset:
        run.notes.add(SETTINGS, "scanner", "offset_out_of_range", key, old_value=offset, new_value=kept)
    return kept


def _weakest(run: Run, key: str, stored: Any) -> float | None:
    """The limit for weak signals. The old version ignored a limit outside its range, so such a one is none."""
    limit = as_number(stored)
    if limit is not None and not WEAKEST_RSSI_DBM <= limit <= STRONGEST_RSSI_DBM:
        run.notes.add(SETTINGS, "scanner", "weakest_signal_out_of_range", key, old_value=limit)
        return None
    return limit


def _add_espresense_rooms(run: Run, rooms: Mapping[str, Any]) -> None:
    """The id that each room has in ESPresense Companion. A room here can represent one room there."""
    taken: dict[str, str] = {}
    for espresense_id, name in rooms.items():
        if not espresense_id or str(name) not in run.house.rooms:
            run.notes.add(SETTINGS, "room", "espresense_room_of_no_room", espresense_id, name=str(name))
        elif str(name) in taken:
            run.notes.add(
                SETTINGS, "room", "second_espresense_room", espresense_id, name=str(name), new_value=taken[str(name)]
            )
        else:
            taken[str(name)] = espresense_id
            run.db.execute(
                "UPDATE room SET espresense_room_id = ? WHERE id = ?", (espresense_id, run.house.rooms[str(name)])
            )
