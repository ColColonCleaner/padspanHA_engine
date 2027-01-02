# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the calibration points, their walks and senders, and the radio model's type are upgraded (docs/07_UPGRADE.md, 7.8)."""

from __future__ import annotations

import statistics
from collections.abc import Mapping
from typing import Any

from .upgrade_device_keys import parse
from .upgrade_readers import as_dict, as_list, as_number, as_word, dict_of, seconds_ms, time_ms
from .upgrade_run import Run
from .upgrade_scanners import scanner_of_the_past

STORE = "padspan_ha.calibration"
# The word at the start of a label says what made the point. It stays when a person exports the points and imports them
# again, and the key `source` does not.
METHOD_BY_LABEL = {
    "[auto]": "stationary_beacon",
    "[robot]": "vacuum",
    "[vacuum]": "vacuum",
    "[walk]": "room",
    "[AR walk]": "camera",
}
METHOD_BY_SOURCE = {"beacon_tune": "beacon_tune", "room_walk": "room", "ar_walk": "camera"}
WALKS = ("room", "camera")
# The radio model's type, by its old word.
MODELS = {
    "default": "default",
    "lines": "lines",
    "visits": "visits",
    "visits_robot": "visits_vacuum",
    "scale": "scale",
    "pins": "stationary_beacons",
}
# No input has this hash, so the engine runs the test at its first start.
NO_INPUT = "0" * 64
USUAL_HEIGHT_M = 1.0


# The place of a point whose standstill has it.
OF_STANDSTILL = {"floor_id": None, "x_m": None, "y_m": None, "z_m": None, "z_is_provisional": 0}


def create(run: Run) -> None:
    radio = as_dict(run.stores.data("calibration"), "radio")
    kind = as_word(radio.get("kind"))
    if kind in MODELS:
        run.add(
            "calibration_radio_model",
            at_ms=seconds_ms(radio.get("made")),
            radio_model_type=MODELS[kind],
            test_outcome="too_few_spots",
            input_sha256=NO_INPUT,
            # The new solver answers differently, so an earlier answer teaches no room offset.
            locations_changed_since_ms=run.now_ms,
        )
    points = _Points(run)
    for stored in as_list(run.stores.data("calibration"), "points"):
        points.add(dict_of(stored))


def _signals(point: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """What each scanner measured at a point, by the scanner's key. The first record of a scanner counts."""
    found: dict[str, dict[str, Any]] = {}
    for stored in map(dict_of, as_list(point, "scanner_readings")):
        key = str(stored.get("source") or "")
        samples = [number for sample in as_list(stored, "rssi_samples") if (number := as_number(sample)) is not None]
        # The old `mean_rssi` is the median. After a change of an antenna it is the mean, so the samples come first.
        median = statistics.median(samples) if samples else as_number(stored.get("mean_rssi"))
        if not key or median is None or key in found:
            continue
        spread = (
            statistics.stdev(samples) if len(samples) > 1 else 0.0 if samples else as_number(stored.get("std_rssi"))
        )
        found[key] = {
            "median_rssi_dbm": median,
            "mean_rssi_dbm": statistics.fmean(samples) if samples else median,
            "rssi_standard_deviation_db": max(spread or 0.0, 0.0),
            # The old file holds at most 200 samples of a scanner, and the count of all.
            "sample_count": max(int(as_number(stored.get("sample_count")) or 0), len(samples), 1),
        }
    return found


class _Points:
    """The old store's points, with the senders and the walks that they share."""

    def __init__(self, run: Run) -> None:
        self.run = run
        self.senders: dict[object, int] = {}
        self.walks: dict[tuple[str, str], int] = {}
        height = as_number(run.stores.data("settings").get("assumed_device_height_m"))
        self.usual_height_m = min(max(USUAL_HEIGHT_M if height is None else height, 0.0), 3.0)

    def add(self, stored: Mapping[str, Any]) -> None:
        run, room, label = self.run, str(stored.get("room") or ""), str(stored.get("label") or "")
        method = next((word for start, word in METHOD_BY_LABEL.items() if label.startswith(start)), "spot")
        method = METHOD_BY_SOURCE.get(str(stored.get("source")), method)
        if method == "room" and not room:
            method = "spot"  # a label that a person typed
        outing_id, standstill_id, influence_weight = run.vacuum_points.get(str(stored.get("id")), (None, None, 1.0))
        place, signals = self._place(stored, room) if standstill_id is None else dict(OF_STANDSTILL), _signals(stored)
        if place is None or not signals:
            reason = "point_without_place" if place is None else "point_without_signal"
            run.notes.add(STORE, "calibration_point", reason, str(stored.get("id")), name=room or None)
            return
        measured_ms = time_ms(stored.get("collected_at")) or run.now_ms
        is_walk, is_vacuum = method in WALKS, method == "vacuum"
        # Several visits of a vacuum to one spot shared the weight of a visit. Each fit here divides the whole weight.
        weight = as_number(
            stored.get("robot_weight") if is_vacuum and stored.get("robot_weight") else stored.get("weight")
        )
        point_id = run.points[str(stored.get("id"))] = run.add(
            "calibration_point",
            at_ms=measured_ms,
            creation_method="walk" if is_walk else method,
            calibration_walk_id=self._walk(method, stored, room, label, measured_ms) if is_walk else None,
            # The old panel computed the room from the outlines. Only where no floor is known, it is the one fact about the
            # place.
            stated_room_id=(
                run.house.room_of_the_past(run, room)
                if room and place["floor_id"] is None and standstill_id is None and not is_walk
                else None
            ),
            **place,
            calibration_sender_id=self._sender(str(stored.get("device_id") or ""), is_vacuum),
            measured_ms=measured_ms,
            weight_fraction=min(max((1.0 if weight is None else weight) / influence_weight, 0.01), 1.0),
            vacuum_outing_id=outing_id,
            vacuum_standstill_id=standstill_id,
        )
        for key, values in signals.items():
            run.add(
                "calibration_point_signal_strength",
                at_ms=measured_ms,
                calibration_point_id=point_id,
                scanner_id=scanner_of_the_past(run, key),
                **values,
            )

    def _place(self, stored: Mapping[str, Any], room: str) -> dict[str, Any] | None:
        """The point's place, or None. A place on an image counts only when that floorplan has its own place."""
        house = self.run.house
        floor = house.floor_key(stored.get("floor_id"))
        x, y = as_number(stored.get("x_m")), as_number(stored.get("y_m"))
        if x is None or y is None:
            plan = house.placements.get(str(stored.get("map_id") or ""))
            x, y = as_number(stored.get("x_frac")), as_number(stored.get("y_frac"))
            if plan is None or plan.is_provisional or x is None or y is None:
                return None
            x, y = plan.place(x, y)
            floor = floor or plan.floor
        if floor is None and room in house.outlines:
            floor = house.outlines[room].floor
        if floor is None:
            return {"floor_id": None, "x_m": x, "y_m": y, "z_m": None, "z_is_provisional": 0}
        height = as_number(stored.get("device_height_m"))
        return {
            "floor_id": house.floors[floor],
            "x_m": x,
            "y_m": y,
            "z_m": self.usual_height_m if height is None else min(max(height, -50.0), 100.0),
            "z_is_provisional": int(height is None),
        }

    def _walk(self, walk_type: str, stored: Mapping[str, Any], room: str, label: str, measured_ms: int) -> int:
        """The walk of a point. After an import of exported points, only the label says which one it is."""
        key = (walk_type, str(stored.get("walk_id") or label.split(" ")[-1] if walk_type == "camera" else room))
        if key not in self.walks:
            floor = self.run.house.floor_key(stored.get("floor_id"))
            room_id = self.run.house.room_of_the_past(self.run, room, floor) if walk_type == "room" else None
            self.walks[key] = self.run.add("calibration_walk", at_ms=measured_ms, walk_type=walk_type, room_id=room_id)
        return self.walks[key]

    def _sender(self, device_key: str, is_vacuum: bool) -> int:
        """The sender of a point: one for a device, one for each key of a deleted device, and two for the points with no key."""
        device_id = self.run.device(device_key)
        sender = device_id if device_id is not None else parse(device_key) or device_key or ("no key", is_vacuum)
        if sender not in self.senders:
            self.senders[sender] = self.run.add("calibration_sender", device_id=device_id)
        return self.senders[sender]
