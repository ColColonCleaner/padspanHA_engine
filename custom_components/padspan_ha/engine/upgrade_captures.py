# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How each capture becomes a file of its own (docs/07_UPGRADE.md, 7.9).

An old capture is a text file with one JSON object on each line: a header with the house and the configuration, one frame for
each solve, the solver's changed inputs, a person's statements, and an end. The new file holds the old header as it is, because
the solver that wrote it defines its form. Beside it stand the ids that its names have here.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterator, Mapping
from functools import partial
from pathlib import Path
from typing import Any

from .storage import capture_file
from .upgrade_device_keys import shown
from .upgrade_files import STORAGE
from .upgrade_readers import as_dict, as_list, as_number, dict_of, seconds_ms
from .upgrade_run import Run
from .upgrade_scanners import scanner_of_the_past

STORE = "padspan_ha.capture"
FOLDER = "padspan_ha.capture_sessions"
OLD_FORM = 1
PHONE_KEY = re.compile(r"irk:[0-9a-f]{32}", re.IGNORECASE)
# `capture.solver_input_version` of a capture from the pre-engine version. The solver's own count starts at 1.
PRE_ENGINE_INPUT = 0
END_REASONS = {"manual": "user", "duration": "planned_end", "size_cap": "size_limit", "unload": "engine_stop"}
# A frame can change these inputs: the time between two solves, and the two counts for a new room.
FRAME_INPUTS = ("pi", "vw", "vt")


def create(run: Run) -> None:
    for session in map(dict_of, as_list(run.stores.data("capture"), "sessions")):
        key = str(session.get("id") or "")
        path = run.config_dir / STORAGE / FOLDER / f"{Path(key).name}.jsonl"
        lines = _lines(path) if key and path.is_file() else iter(())
        header = next(lines, {})
        start_ms = seconds_ms(header.get("t0")) or seconds_ms(header.get("ts"))
        if header.get("t") != "hdr" or header.get("sv") != OLD_FORM or start_ms is None:
            run.notes.add(STORE, "capture", "capture_not_readable", key, name=str(session.get("label") or ""))
            continue
        fill = partial(_Capture(run, session, header, start_ms).fill, lines)
        capture_file.write_capture(capture_file.capture_path(run.data_dir, start_ms), fill)


def _lines(path: Path) -> Iterator[dict[str, Any]]:
    """Each line's object. A stop of Home Assistant can leave half a line, which no reader can use."""
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            try:
                yield dict_of(json.loads(line))
            except ValueError:
                continue


def _without_phone_keys(value: Any) -> Any:
    """The header with no phone's key. That key is a secret, and a person can share a capture. The old calibration points in the
    header can hold one."""
    if isinstance(value, dict):
        return {key: _without_phone_keys(part) for key, part in value.items()}
    if isinstance(value, list):
        return [_without_phone_keys(part) for part in value]
    return PHONE_KEY.sub("irk", value) if isinstance(value, str) else value


class _Capture:
    """One old capture while its rows go into the new file."""

    def __init__(self, run: Run, session: Mapping[str, Any], header: dict[str, Any], start_ms: int) -> None:
        self.run, self.session, self.header = run, session, header
        self.start_ms = self.newest_ms = start_ms
        self.scanners: list[int] = []
        self.devices: dict[str, int] = {}
        # Each address that a device has now, and the address that each old key has now.
        self.open: dict[tuple[int, str], int] = {}
        self.address_of: dict[str, str] = {}
        height = as_number(as_dict(header, "set").get("assumed_device_height_m"))
        self.usual_height_m = 1.0 if height is None else height

    def fill(self, lines: Iterator[dict[str, Any]], db: sqlite3.Connection) -> None:
        self.db = db
        self._read_sources(self.header)
        name, version = (str(self.header.get(key) or "") for key in ("lbl", "ver"))
        db.execute(
            "INSERT INTO capture (capture_number, name, start_ms, device_selection, engine_version, solver_input_version,"
            " solver_input) VALUES (1, ?, ?, ?, ?, ?, '{}')",
            (
                name or None,
                self.start_ms,
                "picked" if as_list(self.session, "keys") else "known",
                version or "0",
                PRE_ENGINE_INPUT,
            ),
        )
        end: dict[str, Any] = {}
        for line in lines:
            at_ms = seconds_ms(line.get("ts"))
            if at_ms is None or at_ms < self.newest_ms:
                continue
            self.newest_ms = at_ms
            kind = line.get("t")
            if kind == "f":
                self._add_frame(at_ms, line)
            elif kind == "env":
                self._read_sources(line)
                self._add_input_change(at_ms, {key: value for key, value in line.items() if key not in ("t", "ts")})
            elif kind == "gt":
                self._add_statement(at_ms, line)
            elif kind == "end":
                end = line
        reason = END_REASONS.get(str(end.get("stop_reason")), "user") if end else "engine_restart"
        ids = {"scanners": self._scanner_ids(), "rooms": self.run.house.rooms, "floors": self.run.house.floors}
        solver_input = {"pre_engine_header": _without_phone_keys(self.header), "ids": ids}
        db.execute(
            "UPDATE capture SET end_ms = ?, end_reason = ?, solver_input = ?",
            (self.newest_ms, reason, json.dumps(solver_input, ensure_ascii=False)),
        )

    def _read_sources(self, line: Mapping[str, Any]) -> None:
        """The list of scanners. A frame names a scanner by its position there, and the list only grows."""
        if "src" in line:
            self.source_keys = [str(key) or "unknown" for key in as_list(line, "src")]
            self.scanners = [scanner_of_the_past(self.run, key) for key in self.source_keys]

    def _scanner_ids(self) -> dict[str, int]:
        return dict(zip(self.source_keys, self.scanners, strict=True)) if self.scanners else {}

    def _device(self, key: str) -> int:
        """The device of an old key. One that the home does not know gets a negative id, so it is never another device."""
        if key not in self.devices:
            found = self.run.device(key)
            device_id = found if found is not None else min([0, *self.devices.values()]) - 1
            if device_id not in self.devices.values():
                name = str(as_dict(self.session, "names").get(key) or "") or self.run.name_of(device_id)
                self.db.execute("INSERT INTO capture_device (device_id, device_name) VALUES (?, ?)", (device_id, name))
            self.devices[key] = device_id
        return self.devices[key]

    def _add_input_change(self, at_ms: int, changed: dict[str, Any]) -> None:
        if changed:
            found = self.db.execute(
                "SELECT changed_solver_input FROM capture_input_change WHERE changed_ms = ?", (at_ms,)
            ).fetchone()
            whole = (json.loads(found[0]) if found else {}) | changed
            self.db.execute("INSERT OR REPLACE INTO capture_input_change VALUES (?, ?)", (at_ms, json.dumps(whole)))

    def _add_frame(self, at_ms: int, frame: Mapping[str, Any]) -> None:
        self._add_input_change(at_ms, {key: frame[key] for key in FRAME_INPUTS if key in frame})
        solved: set[int] = set()
        heard: set[tuple[int, int]] = set()
        for seen in map(dict_of, as_list(frame, "o")):
            key, address = str(seen.get("k") or ""), str(seen.get("a") or "")
            if not key:
                continue
            device_id = self._device(key)
            if as_dict(seen, "w"):
                self.db.execute(
                    "UPDATE capture_device SET solver_state = ? WHERE device_id = ? AND solver_state IS NULL",
                    (json.dumps(seen["w"]), device_id),
                )
            address_id = self._address(key, device_id, address or key, at_ms)
            distances = as_dict(seen, "e")
            for position, rssi in as_dict(seen, "v").items():
                strength, place = as_number(rssi), int(position) if position.isdecimal() else len(self.scanners)
                if strength is None or not -127 < strength <= 20 or strength == 0 or place >= len(self.scanners):
                    continue
                scanner_id, distance = self.scanners[place], as_number(distances.get(position))
                if (address_id, scanner_id) not in heard:
                    heard.add((address_id, scanner_id))
                    self.db.execute(
                        "INSERT INTO capture_signal_strength VALUES (?, ?, ?, ?, ?)",
                        (address_id, at_ms, scanner_id, strength, None if distance is None else max(distance, 0.0)),
                    )
            if device_id not in solved:
                solved.add(device_id)
                self._add_location(at_ms, device_id, seen)

    def _address(self, key: str, device_id: int, address: str, at_ms: int) -> int:
        """The row for a key's address in this frame. Another address ends the one before it."""
        before = self.address_of.get(key, address)
        if before != address:
            ended = self.open.pop((device_id, before), None)
            self.db.execute("UPDATE capture_device_address SET end_ms = ? WHERE id = ?", (at_ms, ended))
        self.address_of[key] = address
        if (device_id, address) not in self.open:
            done = self.db.execute(
                "INSERT INTO capture_device_address (device_id, address_or_espresense_id, start_ms) VALUES (?, ?, ?)",
                (device_id, shown(address), at_ms),
            )
            self.open[(device_id, address)] = done.lastrowid or 0
        return self.open[(device_id, address)]

    def _add_location(self, at_ms: int, device_id: int, seen: Mapping[str, Any]) -> None:
        house = self.run.house
        # The room of a pinned beacon is the one that a person gave, and its place is the solver's.
        room = "" if "p" in seen else str(seen.get("r") or "")
        floor = str(seen.get("mf") or "")
        x, y, height = (as_number(seen.get(key)) for key in ("mx", "my", "mz"))
        place: tuple[float | None, ...] = (None, None, None)
        if x is not None and y is not None and floor:
            place = (x, y, self._bottom_m(floor) + (self.usual_height_m if height is None else height))
        confidence = as_number(seen.get("c")) if room else None
        self.db.execute(
            "INSERT INTO capture_device_location (device_id, solved_ms, floor_id, room_id, x_m, y_m, z_m,"
            " room_confidence_fraction) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                device_id,
                at_ms,
                house.floors.get(house.floor_key(floor) or "") if floor else None,
                house.room_of_the_past(self.run, room) if room else None,
                *place,
                None if confidence is None else min(max(confidence, 0.0), 1.0),
            ),
        )

    def _bottom_m(self, floor: str) -> float:
        """The z of a floor's surface when the capture ran."""
        return as_number(as_dict(self.header, "fbase").get(floor)) or 0.0

    def _add_statement(self, at_ms: int, line: Mapping[str, Any]) -> None:
        """A person's statement ends each open one. A statement with no room only ends them."""
        self.db.execute("UPDATE capture_statement SET end_ms = ? WHERE end_ms IS NULL", (at_ms,))
        room = str(line.get("room") or "")
        if not room:
            return
        room_id, outline = self.run.house.room_of_the_past(self.run, room), self.run.house.outlines.get(room)
        x, y = as_number(line.get("x")), as_number(line.get("y"))
        place: tuple[float | None, ...] = (None, None, None)
        if outline is not None and x is not None and y is not None:
            place = (x, y, self._bottom_m(outline.floor) + self.usual_height_m)
        devices: list[int | None] = [self._device(str(key)) for key in as_list(line, "keys")]
        for device_id in dict.fromkeys(devices or [None]):
            self.db.execute(
                "INSERT INTO capture_statement (device_id, start_ms, room_id, x_m, y_m, z_m, z_is_provisional)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (device_id, at_ms, room_id, *place, int(place[2] is not None)),
            )
