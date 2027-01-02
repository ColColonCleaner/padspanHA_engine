# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How each vacuum's standstills and its tag's signal strengths are upgraded (docs/07_UPGRADE.md, 7.8.1)."""

from __future__ import annotations

import gzip
import json
import statistics
from collections.abc import Iterable, Mapping
from typing import Any

from .upgrade_beacon_records import MANIFEST, STANDSTILLS, Outing, folder, records, span_of
from .upgrade_readers import as_dict, as_list, as_number, as_word, dict_of, seconds_ms, time_ms
from .upgrade_run import Run
from .upgrade_scanners import scanner_of_the_past
from .upgrade_vacuum_maps import LineUp
from .upgrade_vacuums import Vacuum

CHOICES = {"survey": "score_spot", "probe": "probe", "revisit": "revisit", "reference": "near_stairs"}
EARLY_ENDS = {
    "skip": "pause_skipped",
    "bypass": "clean_skipped",
    "off": "program_disabled",
    "owner": "taken_over",
    "landed_on_return": "landed_on_return",
    "late_pause": "late_pause",
    "battery": "low_battery",
    "error": "error",
    "addon": "not_licensed",
    "moved": "moved",
    "not_paused": "not_paused",
    "restart": "engine_restart",
    "unload": "engine_stop",
    "link_off": "line_up_undone",
    "no_resume": "not_resumed",
}
STATUSES = frozenset(("error", "docked", "idle", "returning", "cleaning", "paused", "manual_control", "moving"))
CHECKS = {"ok": "fits", "moved": "does_not_fit"}
# One signal strength: the time, the scanner's old key, the strength and the count of advertisements.
Signal = tuple[int, str, Any, Any]


def create(run: Run, outings: Mapping[str, Outing], present_tags: Mapping[int, int | None]) -> None:
    """The standstills from the records, and the signal strengths from the files of whole cleans."""
    seen: set[str] = set()
    lost = 0
    for vacuum, record in records(run):
        key, outing = str(record.get("id") or ""), outings.get(str(record.get("outing") or ""))
        if vacuum is None or record.get("kind") not in STANDSTILLS or key in seen:
            continue
        if outing is None and (record.get("outing") or record.get("kind") != "dock"):
            lost += 1
            continue
        seen.add(key)
        _add_standstill(run, vacuum, record, key, outing, present_tags[vacuum.vacuum_id])
    if lost:
        run.notes.add(MANIFEST, "vacuum_standstill", "standstills_of_no_outing", old_value=lost)
    _add_signals_of_cleans(run, outings)


def _add_standstill(
    run: Run, vacuum: Vacuum, record: Mapping[str, Any], key: str, outing: Outing | None, present_tag: int | None
) -> None:
    kind, robot, truth = str(record["kind"]), as_dict(record, "robot"), as_dict(record, "truth")
    line_up = outing.line_up if outing else vacuum.line_ups.get(str(truth.get("link")))
    address_id = outing.address_id if outing else present_tag
    start_ms, end_ms = span_of(record)
    alarm = record.get("tag_off")
    start_status, end_status = as_word(robot.get("status0")), as_word(robot.get("status1"))
    _add_row(
        run,
        vacuum,
        outing,
        line_up,
        decision=outing.decisions.get(key) if outing else None,
        at_ms=seconds_ms(record.get("ts")),
        place=(as_number(truth.get("x_m")), as_number(truth.get("y_m"))),
        heading=as_number(truth.get("a0")),
        standstill_type=kind,
        tag_address_id=address_id,
        start_ms=start_ms,
        end_ms=end_ms,
        place_report_count=max(int(as_number(truth.get("positions")) or 0), 0),
        place_spread_m=_length(truth.get("spread_m")),
        place_drift_m=_length(truth.get("drift_m")),
        dock_distance_m=_length(truth.get("dock_m")),
        placement_check=None if outing else CHECKS.get(str(truth.get("frame"))),
        place_choice_reason=CHOICES.get(str(record.get("stream"))) if kind == "pause" else None,
        early_end_reason=EARLY_ENDS.get(str(robot.get("cut"))),
        vacuum_status_at_start=start_status if start_status in STATUSES else None,
        vacuum_status_at_end=end_status if end_status in STATUSES else None,
        tag_fell_off_alarm=int(alarm) if kind == "dock" and isinstance(alarm, bool) else None,
        tag_judgment=outing.judgments.get(key) if outing else None,
    )
    readings = as_dict(record, "readings")
    from_ms = seconds_ms(readings.get("t0"))
    if from_ms is None:
        return
    signals = [
        (from_ms + round(seconds * 1000), str(scanner), stored[2], stored[1])
        for scanner, rows in as_dict(readings, "rx").items()
        for stored in (rows if isinstance(rows, list) else [])
        if isinstance(stored, list) and len(stored) >= 3 and (seconds := as_number(stored[0])) is not None
    ]
    if _add_signals(run, address_id, signals) and outing is not None:
        # Where the scanners gave only one sum, it is for the whole span.
        outing.measured.append((from_ms, max([end_ms or from_ms, *(at_ms for at_ms, *_ in signals)])))


def add_targets(run: Run, outing: Outing, stored: Mapping[str, Any]) -> None:
    """The standstills of a room location run at its targets. The store names a target by its position in the run."""
    stops = [dict_of(stop) for stop in as_list(stored, "stops")]
    outing.named_points = {str(stop["point_id"]) for stop in stops if stop.get("point_id")}
    for stop in stops:
        start_ms, end_ms = time_ms(stop.get("ts_start")), time_ms(stop.get("ts_end"))
        if start_ms is not None and end_ms is not None and end_ms < start_ms:
            end_ms = None
        point_key = str(stop.get("point_id") or "")
        was_deleted = stop.get("owner_removed") is True or bool(point_key)
        standstill_id = _add_row(
            run,
            outing.vacuum,
            outing,
            outing.line_up,
            point_key=point_key,
            decision="deleted_by_user" if was_deleted else None,
            at_ms=end_ms or start_ms,
            place=(as_number(stop.get("x_m")), as_number(stop.get("y_m"))),
            heading=as_number(stop.get("heading")),
            standstill_type="target",
            tag_address_id=outing.address_id,
            start_ms=start_ms,
            end_ms=end_ms,
        )
        outing.vacuum.targets.append((start_ms or end_ms or 0, end_ms or start_ms or 0, standstill_id))
        if start_ms is not None:
            readings = [dict_of(reading) for reading in as_list(stop, "readings")]
            _add_signals(run, outing.address_id, [_target_signal(start_ms, reading) for reading in readings])


def _target_signal(start_ms: int, reading: Mapping[str, Any]) -> Signal:
    """One signal strength for the whole standstill, because the store has no time for a sample."""
    samples = [number for sample in as_list(reading, "rssi_samples") if (number := as_number(sample)) is not None]
    median = as_number(reading.get("median"))
    if median is None and samples:
        median = statistics.median(samples)
    return start_ms, str(reading.get("source") or ""), median, as_number(reading.get("n")) or len(samples)


def _add_row(
    run: Run,
    vacuum: Vacuum,
    outing: Outing | None,
    line_up: LineUp | None,
    *,
    point_key: str = "",
    decision: str | None,
    at_ms: int | None,
    place: tuple[float | None, float | None],
    heading: float | None,
    **values: Any,
) -> int:
    """The row of a standstill, with its place on the map, and its calibration point. `decision` counts where the standstill
    has no point and nobody took back what the whole outing added."""
    x, y = place
    on_map = None if line_up is None or x is None or y is None else line_up.place_on_map(x, y)
    point = outing.take_point(x, y, point_key) if outing else None
    if point is not None:
        decision = "created"
    elif outing is None or outing.excluded:
        decision = None
    standstill_id = run.add(
        "vacuum_standstill",
        at_ms=at_ms,
        vacuum_id=vacuum.vacuum_id,
        vacuum_outing_id=outing.outing_id if outing else None,
        vacuum_map_id=line_up.map_id if line_up else None,
        map_x_m=on_map[0] if on_map else None,
        map_y_m=on_map[1] if on_map else None,
        map_heading_degrees=None if line_up is None or heading is None else line_up.heading_on_map(heading),
        calibration_point_decision=decision,
        **values,
    )
    if point is not None and on_map is not None:
        outing_id, _, weight = run.vacuum_points[point.key]
        run.vacuum_points[point.key] = (outing_id, standstill_id, weight)
    return standstill_id


def _length(value: Any) -> float | None:
    found = as_number(value)
    return None if found is None or found < 0 else found


# -- the signal strengths -------------------------------------------------------------------------------------------------


def _add_signals(run: Run, address_id: int | None, signals: Iterable[Signal]) -> bool:
    """One row for each signal strength. False: nothing came, or nobody knows which tag the scanners heard."""
    if address_id is None:
        return False
    rows = [
        (address_id, at_ms, scanner_of_the_past(run, scanner), as_number(strength), int(as_number(count) or 0))
        for at_ms, scanner, strength, count in signals
        if scanner
    ]
    # It also ignores each row that the table refuses, such as one with no signal or with no advertisement.
    done = run.db.executemany(
        "INSERT OR IGNORE INTO positioning_signal_strength (identifier_address_id, reported_ms, scanner_id, rssi_dbm,"
        " advertisement_count) VALUES (?, ?, ?, ?, ?)",
        rows,
    )
    return done.rowcount > 0


def _add_signals_of_cleans(run: Run, outings: Mapping[str, Outing]) -> None:
    """The old version kept all signal strengths of 40 cleans, as a mean for each 2s. During a standstill with
    signal strengths of its own, the record's count, and the same ones must not count twice."""
    unknown = 0
    for path in sorted((folder(run) / "signal").glob("*.json.gz")):
        outing = outings.get(path.name.removesuffix(".json.gz"))
        try:
            stored = dict_of(json.loads(gzip.decompress(path.read_bytes())))
        except (OSError, ValueError, EOFError):
            stored = {}
        from_ms, bin_s = seconds_ms(stored.get("t0")), as_number(stored.get("bin_s")) or 2
        if outing is None or from_ms is None:
            unknown += 1
            continue
        scanners = [str(key) for key in as_list(stored, "rx")]
        signals: list[Signal] = []
        for row in as_list(stored, "rows"):
            if (
                not isinstance(row, list)
                or len(row) != 2
                or not isinstance(row[0], int)
                or not isinstance(row[1], list)
            ):
                continue
            at_ms = from_ms + round(row[0] * bin_s * 1000)
            if any(start_ms <= at_ms <= end_ms for start_ms, end_ms in outing.measured):
                continue
            for heard in row[1]:
                number, count, mean = heard if isinstance(heard, list) and len(heard) == 3 else (-1, 0, None)
                if isinstance(number, int) and 0 <= number < len(scanners):
                    signals.append((at_ms, scanners[number], mean, count))
        _add_signals(run, outing.address_id, signals)
    if unknown:
        run.notes.add(MANIFEST, "vacuum_outing", "signal_of_no_outing", old_value=unknown)
