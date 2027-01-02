# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How each vacuum's outings are upgraded (docs/07_UPGRADE.md, 7.8.1): the cleans from the records, and the room
location runs from each vacuum's store."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from . import upgrade_standstills, upgrade_vacuum_wifi
from .upgrade_beacon_records import MANIFEST, STANDSTILLS, OldPoint, Outing, points_by_outing, records, span_of
from .upgrade_device_keys import ADDRESS
from .upgrade_readers import as_dict, as_list, as_number, dict_of, seconds_ms, time_ms
from .upgrade_run import Run
from .upgrade_vacuum_maps import LineUp, line_up_at
from .upgrade_vacuums import Vacuum

TYPES = {"card": "full", "full": "full", "rooms": "segment", "zones": "zone", "mapping": "mapping"}
MODES = {"vacuum": "vacuum", "mop": "mop", "both": "vacuum_and_mop"}
CHECKS = {"ok": "fits", "moved": "does_not_fit"}
# For every other word, the old version ended its record before the clean's end.
ENDS = {"docked": "docked", "idle": "idle", "unload": "engine_stop", "restart": "engine_restart"}
RUN_ENDS = {
    "finished": "finished",
    "time_limit": "time_limit",
    "low_battery": "low_battery",
    "taken_over": "taken_over",
    "robot_home": "docked",
    "stopped": "user",
    "beacon_off": "tag_fell_off",
    "failed": "failed",
}
NO_PAUSE = {
    "outside": "outside",
    "mop": "mop",
    "bypassed": "clean_skipped",
    "short": "short",
    "tag_off": "tag_fell_off",
    "not_heard": "not_heard",
    "owner": "taken_over",
    "error": "error",
    "frame": "placement_does_not_fit",
    "resume_failed": "not_resumed",
    "no_pause": "did_not_stop",
    "no_pause_resume": "cannot_pause",
    "off": "program_disabled",
    "learning": "learning",
}
# The weight of a point for each influence of its outing.
INFLUENCES = {"low": 0.25, "medium": 0.5, "high": 1.0}
# The first version whose tag rules had a number.
FIRST_RULES_VERSION = (0, 38, 352)


@dataclass(slots=True)
class _Clean:
    """What the records say about one clean."""

    vacuum: Vacuum
    record: dict[str, Any] = field(default_factory=dict)
    # A person's answer that the tag was no longer on the vacuum, and its time.
    tag_was_off: bool = False
    answered_s: float = 0.0
    line_ups: set[str] = field(default_factory=set)
    times_ms: list[int] = field(default_factory=list)
    is_padspans: bool = False


def create(run: Run) -> None:
    cleans = _read_cleans(run)
    points = points_by_outing(run)
    tags = _Tags(run, cleans, points)
    outings: dict[str, Outing] = {}
    for key, clean in cleans.items():
        if clean.record or clean.times_ms:
            outings[key] = _add_clean(run, key, clean, points.get(key, []), tags)
    upgrade_standstills.create(run, outings, tags.present)
    for vacuum in run.vacuums.values():
        for stored in map(dict_of, as_list(vacuum.data, "runs")):
            key = str(stored.get("id") or "")
            outing = _add_run(run, vacuum, stored, points.get(key, []), tags)
            if outing is None:
                run.notes.add(vacuum.store, "vacuum_outing", "room_location_run_not_readable", key)
                continue
            outings[key] = outing
            upgrade_standstills.add_targets(run, outing, stored)
        upgrade_vacuum_wifi.create(run, vacuum)
        _add_alarm(run, vacuum, outings)
        _set_tag(run, vacuum)
    tags.set_times()
    _add_score_spots(run)


# -- what the records say -------------------------------------------------------------------------------------------------


def _read_cleans(run: Run) -> dict[str, _Clean]:
    found: dict[str, _Clean] = {}
    lost = 0
    for vacuum, record in records(run):
        kind = record.get("kind")
        key = str((record.get("id") if kind == "outing" else record.get("outing")) or "")
        if vacuum is None:
            lost += 1
            continue
        if not key:
            continue  # a night on the dock
        clean = found.setdefault(key, _Clean(vacuum))
        if kind == "outing":
            # A later record of one clean has the newer judgment. What the old solver said about the tag is not used.
            clean.record = {name: value for name, value in record.items() if name != "published"}
        elif kind == "answer" and (as_number(record.get("ts")) or 0) >= clean.answered_s:
            clean.answered_s = as_number(record.get("ts")) or 0
            clean.tag_was_off = record.get("on") is False
        elif kind in STANDSTILLS:
            times = (*span_of(record), seconds_ms(record.get("ts")))
            clean.times_ms += [at_ms for at_ms in times if at_ms is not None]
            clean.is_padspans |= as_dict(record, "robot").get("by") == "padspan"
            if line_up := as_dict(record, "truth").get("link"):
                clean.line_ups.add(str(line_up))
    if lost:
        run.notes.add(MANIFEST, "vacuum_outing", "records_of_a_deleted_vacuum", old_value=lost)
    for vacuum in run.vacuums.values():
        opened = as_dict(as_dict(as_dict(vacuum.data, "robot"), "beacon"), "outing_open")
        key = str(opened.get("id") or "")
        if key and not found.setdefault(key, _Clean(vacuum)).record:
            # Home Assistant stopped during this clean, so nothing wrote its record.
            words = {str(each): "proven" for each in as_list(opened, "known")}
            words |= {str(each): "left_out" for each in as_list(opened, "out")}
            found[key].record = opened | {"ended_by": "restart", "tag": words, "judged": 2}
    return found


class _Tags:
    """Which tag was on a vacuum during an outing. No record says it. So it is the tag that the outing's calibration points
    name. For an outing with no point, it is the present tag, but only where none of its points and runs names another one.
    """

    def __init__(self, run: Run, cleans: Mapping[str, _Clean], points: Mapping[str, list[OldPoint]]) -> None:
        self.run = run
        self.ids: dict[str, int] = {}
        self.created: list[int] = []
        self.present: dict[int, int | None] = {}
        for vacuum in run.vacuums.values():
            tag = str(as_dict(vacuum.data, "walker").get("tag") or "").strip().upper()
            runs = [dict_of(stored) for stored in as_list(vacuum.data, "runs")]
            names = {str(stored.get("tag")).upper() for stored in runs if stored.get("tag")}
            keys = [str(stored.get("id")) for stored in runs]
            keys += [key for key, clean in cleans.items() if clean.vacuum is vacuum]
            names |= {point.tag for key in keys for point in points.get(key, []) if point.tag}
            is_the_only_one = names <= {tag}
            self.present[vacuum.vacuum_id] = self.address(tag) if is_the_only_one else None

    def address(self, tag: str) -> int | None:
        """The row of an address, which the first call creates where no other store names it."""
        if not ADDRESS.fullmatch(tag):
            return None
        if tag not in self.ids:
            found = self.run.db.execute("SELECT id FROM identifier_address WHERE address = ?", (tag,)).fetchone()
            if not found:
                now_ms = self.run.now_ms
                found = (self.run.add("identifier_address", address=tag, first_heard_ms=now_ms, last_heard_ms=now_ms),)
                self.created.append(found[0])
            self.ids[tag] = found[0]
        return self.ids[tag]

    def of_outing(self, vacuum: Vacuum, points: list[OldPoint], stated: str) -> int | None:
        tag = next((point.tag for point in points if point.tag), stated.upper())
        return self.address(tag) if tag else self.present[vacuum.vacuum_id]

    def set_times(self) -> None:
        """The house heard a tag that only the outings name from the first one to the last one."""
        for address_id in self.created:
            self.run.db.execute(
                "UPDATE identifier_address SET (first_heard_ms, last_heard_ms) ="
                " (SELECT coalesce(min(start_ms), first_heard_ms), coalesce(max(end_ms), last_heard_ms)"
                " FROM vacuum_outing WHERE tag_address_id = identifier_address.id) WHERE id = ?",
                (address_id,),
            )


# -- the rows -------------------------------------------------------------------------------------------------------------


def _add_clean(run: Run, key: str, clean: _Clean, points: list[OldPoint], tags: _Tags) -> Outing:
    vacuum, record = clean.vacuum, clean.record
    times = clean.times_ms or [seconds_ms(record.get("ts")) or run.now_ms]
    start_ms = time_ms(record.get("started")) or min(times)
    end_ms = max(time_ms(record.get("ended")) or max(times), start_ms)
    how, is_padspans = str(record.get("how")), clean.is_padspans or record.get("by") == "padspan"
    outing_type = TYPES.get(how) or ("full" if record.get("scope") == "house" else None)
    line_up = vacuum.line_ups.get(next(iter(clean.line_ups))) if len(clean.line_ups) == 1 else None
    entry = as_dict(as_dict(run.stores.data("robot_beacon"), "added"), key)
    excluded = entry.get("undone") is True and not points
    address_id = tags.of_outing(vacuum, points, "")
    outing_id = run.add(
        "vacuum_outing",
        at_ms=start_ms,
        vacuum_id=vacuum.vacuum_id,
        tag_address_id=address_id,
        vacuum_map_id=line_up.map_id if line_up else None,
        vacuum_preset_id=vacuum.presets.get(str(record.get("preset"))),
        outing_type=outing_type,
        started_outside=int(not is_padspans),
        operation_mode=None if outing_type == "mapping" else MODES.get(str(record.get("mode"))),
        start_ms=start_ms,
        end_ms=end_ms,
        end_reason=ENDS.get(str(record.get("ended_by")), "record_cut"),
        cleaning_duration_ms=_milliseconds(record.get("cleaning_s")),
        pause_duration_ms=_milliseconds(record.get("pauses_s")),
        placement_check=CHECKS.get(str(record.get("frame"))),
        no_pause_reason=NO_PAUSE.get(str(record.get("quiet"))),
        tag_fell_off=int(record.get("came_off") is True or clean.tag_was_off),
        tag_rules_version=_rules_version(record),
        calibration_points_influence=_influence(points),
        excluded_by_user=int(excluded),
    )
    _name_points(run, outing_id, points)
    _add_track(run, outing_id, line_up, start_ms, as_list(record, "track"))
    outing = Outing(outing_id, vacuum, address_id, line_up, excluded, list(points))
    # Before version 2, the rules used the word for a refuted one also where only the proof was absent.
    refuted = "refuted" if (_rules_version(record) or 0) >= 2 else None
    for standstill, word in as_dict(record, "tag").items():
        if judgment := {"proven": "proven", "left_out": refuted}.get(str(word)):
            outing.judgments[standstill] = judgment
    for decision, name in (("covered", "recs"), ("deleted_by_user", "pts")):
        outing.decisions |= {str(standstill): decision for standstill in as_list(entry, name)}
    return outing


def _add_run(run: Run, vacuum: Vacuum, stored: Mapping[str, Any], points: list[OldPoint], tags: _Tags) -> Outing | None:
    """The row of a room location run. None: nothing says when it was."""
    stops = [dict_of(stop) for stop in as_list(stored, "stops")]
    times = [at_ms for stop in stops for name in ("ts_start", "ts_end") if (at_ms := time_ms(stop.get(name)))]
    start_ms = time_ms(stored.get("started")) or min(times, default=None)
    if start_ms is None:
        return None
    end_ms = max(time_ms(stored.get("ended")) or max(times, default=start_ms), start_ms)
    end_reason = RUN_ENDS.get(str(stored.get("state")), "engine_restart")
    targets, unreached = as_number(stored.get("spots")), as_number(stored.get("skipped"))
    is_counted = targets is not None and unreached is not None and 0 <= unreached <= targets
    floorplans = {str(stop.get("map_id") or "") for stop in stops}
    line_up = line_up_at(vacuum.line_ups, start_ms, min(floorplans)) if len(floorplans) == 1 else None
    excluded = stored.get("undone") is True and not points
    address_id = tags.of_outing(vacuum, points, str(stored.get("tag") or ""))
    failure = re.sub(r"[^a-z0-9_]", "_", str(stored.get("error") or "").lower())
    outing_id = run.add(
        "vacuum_outing",
        at_ms=start_ms,
        vacuum_id=vacuum.vacuum_id,
        tag_address_id=address_id,
        vacuum_map_id=line_up.map_id if line_up else None,
        outing_type="target",
        started_outside=0,
        start_ms=start_ms,
        end_ms=end_ms,
        end_reason=end_reason,
        failure_code=(failure if failure[:1].isalpha() else "other") if end_reason == "failed" else None,
        home_command_failed=int(stored.get("home_failed") is True),
        target_count=int(targets or 0) if is_counted else None,
        unreached_target_count=int(unreached or 0) if is_counted else None,
        tag_fell_off=int(end_reason == "tag_fell_off"),
        calibration_points_influence=_influence(points),
        excluded_by_user=int(excluded),
    )
    _name_points(run, outing_id, points)
    return Outing(outing_id, vacuum, address_id, line_up, excluded, list(points))


def _milliseconds(seconds: Any) -> int | None:
    found = as_number(seconds)
    return None if found is None or found < 0 else round(found * 1000)


def _rules_version(record: Mapping[str, Any]) -> int | None:
    """Which version of its tag rules judged a clean. The first one wrote only the version of PadSpan."""
    if isinstance(record.get("judged"), int):
        return int(record["judged"])
    numbers = re.findall(r"\d+", str(as_dict(record, "versions").get("padspan") or ""))[:3]
    return 1 if len(numbers) == 3 and tuple(map(int, numbers)) >= FIRST_RULES_VERSION else None


def _influence(points: list[OldPoint]) -> str | None:
    """The lowest influence whose weight is enough for all points. None: there is no point."""
    heaviest = max((point.weight for point in points), default=None)
    if heaviest is None:
        return None
    return next((word for word, weight in INFLUENCES.items() if heaviest <= weight), "high")


def _name_points(run: Run, outing_id: int, points: list[OldPoint]) -> None:
    """Gives each point its outing for the calibration part. The outing's influence has a part of its weight."""
    influence = _influence(points)
    for point in points:
        run.vacuum_points[point.key] = (outing_id, None, INFLUENCES[influence or "high"])


def _add_track(run: Run, outing_id: int, line_up: LineUp | None, start_ms: int, track: list[Any]) -> None:
    if line_up is None:
        return
    rows = []
    for stored in track:
        place = stored[:3] if isinstance(stored, list) and len(stored) >= 3 else (None, None, None)
        seconds, x, y = (as_number(value) for value in place)
        if seconds is not None and x is not None and y is not None:
            rows.append((outing_id, start_ms + round(seconds * 1000), *line_up.place_on_map(x, y)))
    run.db.executemany(
        "INSERT OR IGNORE INTO vacuum_outing_track_point (vacuum_outing_id, reported_ms, map_x_m, map_y_m)"
        " VALUES (?, ?, ?, ?)",
        rows,
    )


# -- the alarm, the tag and the score spots -------------------------------------------------------------------------------


def _add_alarm(run: Run, vacuum: Vacuum, outings: Mapping[str, Outing]) -> None:
    alarm = as_dict(as_dict(as_dict(vacuum.data, "robot"), "beacon"), "tag_off")
    if not alarm:
        return
    start_ms = time_ms(alarm.get("since")) or run.now_ms
    told = outings.get(str(alarm.get("told")))
    run.add(
        "vacuum_tag_alarm",
        at_ms=start_ms,
        vacuum_id=vacuum.vacuum_id,
        start_ms=start_ms,
        room_id=run.house.rooms.get(str(alarm.get("room"))),
        told_outing_id=told.outing_id if told else None,
    )


def _set_tag(run: Run, vacuum: Vacuum) -> None:
    """The device that is the vacuum's tag now. The old store has only its address."""
    tag = str(as_dict(vacuum.data, "walker").get("tag") or "").strip()
    if not tag or not vacuum.is_in_use:
        return
    done = run.db.execute(
        "UPDATE device SET vacuum_id = ? WHERE id = ? AND vacuum_id IS NULL AND person_id IS NULL AND guest_tag = 0"
        " AND stationary = 0",
        (vacuum.vacuum_id, run.device(tag)),
    )
    if not done.rowcount:
        run.notes.add(vacuum.store, "vacuum", "tag_of_the_vacuum_not_usable", tag, name=run.name_of(run.device(tag)))


def _add_score_spots(run: Run) -> None:
    """The cells that the program kept for the scores. An old cell is in the house, and a new one is on a vacuum's map."""
    lost = 0
    for floor, cells in as_dict(run.stores.data("robot_beacon"), "survey").items():
        line_ups = (line_up for vacuum in run.vacuums.values() for line_up in vacuum.line_ups.values())
        here = run.house.floor_key(floor)
        line_up = next((each for each in line_ups if each.is_present and each.floor == here), None)
        taken = set()
        for cell in map(dict_of, cells if isinstance(cells, list) else []):
            numbers = re.fullmatch(r".*:(-?\d+):(-?\d+)", str(cell.get("id")))
            if line_up is None or numbers is None:
                lost += 1
                continue
            x, y = line_up.place_on_map((int(numbers[1]) + 0.5) / 2, (int(numbers[2]) + 0.5) / 2)
            spot = math.floor(x * 2), math.floor(y * 2)
            if spot not in taken:
                taken.add(spot)
                run.add(
                    "vacuum_score_spot",
                    vacuum_map_id=line_up.map_id,
                    half_meter_cell_x_index=spot[0],
                    half_meter_cell_y_index=spot[1],
                )
    if lost:
        run.notes.add(MANIFEST, "vacuum_score_spot", "score_spots_on_no_map", old_value=lost)
