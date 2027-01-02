# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the upgrade reads the old records of each vacuum (docs/07_UPGRADE.md, 7.8.1).

The pre-engine version added one line for each standstill and each outing to a file for the month. An outing's line came at
its end, so after the lines of its standstills. The upgrade reads the files twice, because their signal strengths can be too
many for the memory of a small computer: first for the outings, and then for the standstills.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .upgrade_files import STORAGE
from .upgrade_readers import as_dict, as_list, as_number, dict_of, seconds_ms, time_ms
from .upgrade_run import Run
from .upgrade_vacuum_maps import LineUp
from .upgrade_vacuums import Vacuum

MANIFEST = "padspan_ha.robot_beacon"
STANDSTILLS = ("pause", "still", "dock")
LABEL = "[robot]"
# A calibration point this near a standstill is the standstill's own.
SAME_PLACE_M = 0.005


@dataclass(frozen=True, slots=True)
class OldPoint:
    """One calibration point of a vacuum in the old store."""

    key: str
    tag: str
    x_m: float | None
    y_m: float | None
    weight: float


@dataclass(slots=True)
class Outing:
    """One outing with its row, while its standstills get theirs."""

    outing_id: int
    vacuum: Vacuum
    address_id: int | None
    line_up: LineUp | None
    excluded: bool
    # The calibration points that no standstill has yet.
    points: list[OldPoint]
    # The points that one standstill names, so no other standstill at the same place takes one.
    named_points: set[str] = field(default_factory=set)
    # What the tag rules and the calibration decided about each standstill, by its old id.
    judgments: dict[str, str] = field(default_factory=dict)
    decisions: dict[str, str] = field(default_factory=dict)
    # The spans with signal strengths of their own.
    measured: list[tuple[int, int]] = field(default_factory=list)

    def take_point(self, x: float | None, y: float | None, key: str = "") -> OldPoint | None:
        """The point of a standstill: the one that the store names, or the nearest one at the same place."""
        near = []
        for point in self.points:
            if key and point.key == key:
                near = [(0.0, point.key, point)]
                break
            if point.key not in self.named_points and None not in (x, y, point.x_m, point.y_m):
                distance_m = ((point.x_m - x) ** 2 + (point.y_m - y) ** 2) ** 0.5  # type: ignore[operator]
                if distance_m < SAME_PLACE_M:
                    near.append((distance_m, point.key, point))
        if not near:
            return None
        found = min(near)[2]
        self.points.remove(found)
        return found


def folder(run: Run) -> Path:
    return run.config_dir / STORAGE / "padspan_ha.robot_beacon_records"


def records(run: Run) -> Iterator[tuple[Vacuum | None, dict[str, Any]]]:
    """Each record with its vacuum, or None where the home no longer has it. A stop of Home Assistant can leave half a
    line, which no reader can use."""
    for path in sorted(folder(run).glob("*.jsonl")):
        with path.open(encoding="utf-8", errors="replace") as lines:
            for line in lines:
                try:
                    record = dict_of(json.loads(line))
                except ValueError:
                    continue
                if record:
                    yield run.vacuums.get(str(record.get("robot_id") or "1")), record


def span_of(record: Mapping[str, Any]) -> tuple[int | None, int | None]:
    """When a standstill started and ended. Either time can be unknown."""
    robot, written_ms = as_dict(record, "robot"), seconds_ms(record.get("ts"))
    start_ms, end_ms = seconds_ms(robot.get("settled")), written_ms
    if record.get("kind") == "still":
        start_ms, length_s = time_ms(record.get("since")), as_number(record.get("still_s"))
        end_ms = None if start_ms is None or length_s is None else start_ms + round(length_s * 1000)
    elif record.get("kind") == "pause":
        end_ms = seconds_ms(robot.get("resume_sent")) or written_ms
        if start_ms is None and robot.get("cut") == "restart":
            end_ms = None
    if start_ms is not None and end_ms is not None and end_ms < start_ms:
        end_ms = None
    return start_ms, end_ms


def points_by_outing(run: Run) -> dict[str, list[OldPoint]]:
    """The calibration points of each outing. Only the label of an old point names its outing."""
    found: dict[str, list[OldPoint]] = {}
    for stored in map(dict_of, as_list(run.stores.data("calibration"), "points")):
        parts = str(stored.get("label") or "").split(" ")
        if len(parts) > 2 and parts[0] == LABEL and stored.get("id"):
            # Several visits to one spot shared the weight of a visit, and `robot_weight` is the whole one.
            weight = as_number(stored.get("robot_weight") or stored.get("weight"))
            found.setdefault(parts[1], []).append(
                OldPoint(
                    str(stored["id"]),
                    str(stored.get("device_id") or "").upper(),
                    as_number(stored.get("x_m")),
                    as_number(stored.get("y_m")),
                    1.0 if weight is None else min(max(weight, 0.0), 1.0),
                )
            )
    return found
