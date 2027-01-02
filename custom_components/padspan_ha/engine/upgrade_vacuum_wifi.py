# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the Wi-Fi signal strengths that the vacuums measured are upgraded (docs/07_UPGRADE.md, 7.8.1)."""

from __future__ import annotations

import re
from typing import Any

from .upgrade_readers import as_dict, as_list, as_number, dict_of, seconds_ms
from .upgrade_run import Run
from .upgrade_vacuum_maps import line_up_at
from .upgrade_vacuums import Vacuum

BSSID = re.compile(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}")


def create(run: Run, vacuum: Vacuum) -> None:
    """One row for each signal strength: at a target of a room location run, or while the vacuum drove."""
    wifi = as_dict(vacuum.data, "wifi")
    times: set[int] = set()
    targets = {standstill_id: span for *span, standstill_id in vacuum.targets}
    lost = 0
    for stored in map(dict_of, [*as_list(wifi, "readings"), *as_list(wifi, "moving")]):
        at_ms, place = seconds_ms(stored.get("ts")), None
        if at_ms is None or at_ms in times:
            lost += 1
            continue
        if stored.get("kind") == "moving":
            place = _place(vacuum, stored, at_ms)
        else:
            # Each target has one signal strength, from the middle of its span.
            found = next((key for key, (start_ms, end_ms) in targets.items() if start_ms <= at_ms <= end_ms), None)
            if found is not None:
                del targets[found]
                place = {"vacuum_standstill_id": found}
        if place is None:
            lost += 1
            continue
        times.add(at_ms)
        signal, bssid = as_number(stored.get("signal")), str(stored.get("bssid") or "").upper()
        run.add(
            "vacuum_wifi_signal_strength",
            at_ms=at_ms,
            vacuum_id=vacuum.vacuum_id,
            measured_ms=at_ms,
            **place,
            connection_state=stored.get("state") if stored.get("state") in ("connected", "not_connected") else None,
            rssi_dbm=signal if signal is not None and -127 <= signal <= 20 else None,
            access_point_bssid=bssid if BSSID.fullmatch(bssid) else None,
            frequency_band=stored.get("frequency") if stored.get("frequency") in ("2.4ghz", "5ghz") else None,
        )
    if lost:
        run.notes.add(vacuum.store, "vacuum_wifi", "wifi_without_place", old_value=lost)


def _place(vacuum: Vacuum, stored: dict[str, Any], at_ms: int) -> dict[str, Any] | None:
    """The place on the map that the vacuum had at that time."""
    line_up = line_up_at(vacuum.line_ups, at_ms)
    x, y = as_number(stored.get("x_m")), as_number(stored.get("y_m"))
    if line_up is None or x is None or y is None:
        return None
    map_x_m, map_y_m = line_up.place_on_map(x, y)
    return {"vacuum_map_id": line_up.map_id, "map_x_m": map_x_m, "map_y_m": map_y_m}
