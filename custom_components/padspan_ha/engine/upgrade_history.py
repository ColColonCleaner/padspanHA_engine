# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the history is upgraded (docs/07_UPGRADE.md, 7.9): where each device was, when the house heard each address, the
daily accuracy checks, and the counts of persons that somebody confirmed.

The pre-engine version wrote a frame about every 10s, with the room of each device that was in the house. It also kept a log
with the newest 500 changes of room. The frames show when a device was away, and the log does not. So the spans of a device
come from its frames, and from the log only where it has no frame.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterator
from zoneinfo import ZoneInfo

from .upgrade_device_keys import ADDRESS, shown
from .upgrade_files import STORAGE, StoreFiles
from .upgrade_readers import as_dict, as_list, as_number, dict_of, seconds_ms, time_ms
from .upgrade_run import Run

FRAMES_FOLDER = "padspan_ha.traceback_segments"
FRAMES, LOG = "padspan_ha.traceback", "padspan_ha.movement_history"
LAST_ROOMS, HEARD = "padspan_ha.lost_and_found", "padspan_ha.forensics"
ACCURACY, SETTINGS = "padspan_ha.location_truth", "padspan_ha.settings"
# After this time with no frame, a device was away or the old version did not run.
LONGEST_GAP_MS = 300_000
KNOWN_PLACES = {"dock": "dock", "clean": "clean", "spots": "spot"}


@dataclass(slots=True)
class Span:
    """A period when a device was in one room."""

    start_ms: int
    end_ms: int
    room: str
    start_reason: str


@dataclass(slots=True)
class _Track:
    """One device's spans, while the upgrade reads its frames."""

    spans: list[Span] = field(default_factory=list)

    def see(self, time_ms: int, room: str, house_start_ms: int) -> bool:
        """Adds a frame. `house_start_ms` is when the present run of frames started, for any device. False: the device
        has a later frame already."""
        last = self.spans[-1] if self.spans else None
        if last is not None and time_ms <= last.end_ms:
            return False
        if last is None or time_ms - last.end_ms > LONGEST_GAP_MS:
            # The frames of other devices prove that the old version ran while this device was away.
            was_away = last is not None and house_start_ms <= last.end_ms
            self.spans.append(Span(time_ms, time_ms, room, "arrival" if was_away else "engine_start"))
        else:
            last.end_ms = time_ms
            if last.room != room:
                self.spans.append(Span(time_ms, time_ms, room, "room_change"))
        return True


def create(run: Run) -> None:
    tracks = _add_locations(run)
    _read_log(run, tracks)
    _read_last_rooms(run, tracks)
    for device_id, track in tracks.items():
        for span in track.spans:
            run.add(
                "positioning_room_span",
                at_ms=span.end_ms,
                device_id=device_id,
                start_ms=span.start_ms,
                end_ms=span.end_ms,
                room_id=run.house.room_of_the_past(run, span.room),
                start_reason=span.start_reason,
            )
    _add_heard_spans(run)
    _add_daily_statistic(run)
    _add_person_counts(run)


# -- where each device was -------------------------------------------------------------------------------------------------


def _frames(run: Run) -> Iterator[tuple[int, list[dict[str, Any]]]]:
    """Each frame's time and its devices. A stop of Home Assistant can leave half a line, which no reader can use."""
    for path in sorted((run.config_dir / STORAGE / FRAMES_FOLDER).glob("*.jsonl")):
        with path.open(encoding="utf-8", errors="replace") as lines:
            for line in lines:
                try:
                    frame = dict_of(json.loads(line))
                except ValueError:
                    continue
                at_ms = seconds_ms(frame.get("ts"))
                if at_ms is not None:
                    yield at_ms, [dict_of(seen) for seen in as_list(frame, "o")]


def _add_locations(run: Run) -> dict[int, _Track]:
    """One row for each frame of a device, and the device's spans."""
    tracks: dict[int, _Track] = {}
    unknown: dict[str, str] = {}
    usual = as_number(run.stores.data("settings").get("assumed_device_height_m"))
    # The old solver computed each place at this height.
    height_m = min(max(1.0 if usual is None else usual, 0.0), 3.0)
    rows: list[tuple[Any, ...]] = []
    house_start_ms = newest_ms = 0
    for at_ms, devices in _frames(run):
        if at_ms - newest_ms > LONGEST_GAP_MS:
            house_start_ms = at_ms
        newest_ms = max(newest_ms, at_ms)
        for seen in devices:
            room, device_id = str(seen.get("r") or ""), _device(run, seen.get("k"), seen.get("pid"))
            if device_id is None:
                unknown[shown(seen.get("k"))] = str(seen.get("n") or "")
            elif room and tracks.setdefault(device_id, _Track()).see(at_ms, room, house_start_ms):
                rows.append((device_id, at_ms, *_place(run, seen, room, height_m)))
                if len(rows) >= 10_000:
                    _write_locations(run, rows)
    _write_locations(run, rows)
    _note_unknown(run, FRAMES, unknown)
    return tracks


def _write_locations(run: Run, rows: list[tuple[Any, ...]]) -> None:
    run.db.executemany(
        "INSERT INTO positioning_device_location (device_id, solved_ms, floor_id, room_id, x_m, y_m, z_m,"
        " room_confidence_fraction) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    rows.clear()


def _place(run: Run, seen: dict[str, Any], room: str, height_m: float) -> tuple[Any, ...]:
    """The floor, the room, the place and the confidence. A place on no known floor is left out, because its height is not
    known."""
    house = run.house
    floor = house.floor_key(seen.get("f")) or (house.outlines[room].floor if room in house.outlines else None)
    room_id = house.room_of_the_past(run, room, floor)
    x, y, confidence = (as_number(seen.get(key)) for key in ("x_m", "y_m", "c"))
    place = (x, y, height_m) if floor is not None and x is not None and y is not None else (None, None, None)
    fraction = None if confidence is None else min(max(confidence, 0.0), 1.0)
    return (house.floors.get(floor or ""), room_id, *place, fraction)


def _device(run: Run, key: Any, registry_id: Any) -> int | None:
    found = run.device(key)
    return run.device(registry_id) if found is None else found


def _read_log(run: Run, tracks: dict[int, _Track]) -> None:
    """The spans of each device that has no frame, from the log. A change ends the span before it."""
    log = run.stores.data("movement_history")
    changes: dict[int, list[tuple[int, str, str]]] = {}
    unknown: dict[str, str] = {}
    for stored in map(dict_of, log if isinstance(log, list) else []):
        at_ms, room = seconds_ms(stored.get("ts")), str(stored.get("to") or "")
        device_id = _device(run, stored.get("device"), stored.get("padspan_id"))
        if device_id is None:
            unknown[shown(stored.get("device"))] = str(stored.get("label") or "")
        elif at_ms is not None and room and device_id not in tracks:
            changes.setdefault(device_id, []).append((at_ms, str(stored.get("from") or ""), room))
    for device_id, found in changes.items():
        spans = tracks.setdefault(device_id, _Track()).spans
        for at_ms, before, room in sorted(found):
            last = spans[-1] if spans else None
            if last is not None and last.start_ms == at_ms:
                continue
            if last is not None and last.room == before:
                last.end_ms = at_ms
            spans.append(Span(at_ms, at_ms, room, "room_change" if before else "engine_start"))
    _note_unknown(run, LOG, unknown)


def _read_last_rooms(run: Run, tracks: dict[int, _Track]) -> None:
    """The room in which the house last heard a device that went away. Nothing else can say it for an old absence."""
    found, unknown = [], {}
    for key, stored in as_dict({"all": run.stores.data("lost_and_found")}, "all").items():
        record = dict_of(stored)
        at_ms, room = seconds_ms(record.get("ts")), str(record.get("room") or "")
        device_id = _device(run, key, record.get("padspan_id"))
        if device_id is None:
            unknown[shown(key)] = str(record.get("label") or "")
        elif at_ms is not None and room:
            found.append((at_ms, device_id, room))
    for at_ms, device_id, room in sorted(found):
        spans = tracks.setdefault(device_id, _Track()).spans
        last = spans[-1] if spans else None
        if last is not None and at_ms <= last.end_ms:
            continue
        if last is not None and last.room == room:
            last.end_ms = at_ms
        else:
            spans.append(Span(at_ms, at_ms, room, "engine_start"))
    _note_unknown(run, LAST_ROOMS, unknown)


def _note_unknown(run: Run, store: str, unknown: dict[str, str]) -> None:
    """The records of no known device. Each one with a name gets a note, and one note has the count of all others."""
    for key, name in unknown.items():
        if name:
            run.notes.add(store, "room_span", "history_of_no_device", key, name=name)
    count = sum(1 for name in unknown.values() if not name)
    if count:
        run.notes.add(store, "room_span", "history_of_nameless_devices", old_value=count)


# -- when the house heard an address ---------------------------------------------------------------------------------------


def scanner_keys(stores: StoreFiles) -> set[str]:
    """The key of each scanner that heard an address."""
    return {
        str(key)
        for record in as_dict(stores.data("forensics"), "addrs").values()
        for session in as_list(dict_of(record), "sessions")
        if isinstance(session, list) and len(session) == 4 and isinstance(session[3], list)
        for key in session[3]
        if key
    }


def _add_heard_spans(run: Run) -> None:
    addresses = dict(run.db.execute("SELECT address, id FROM identifier_address WHERE address IS NOT NULL"))
    for text, stored in as_dict(run.stores.data("forensics"), "addrs").items():
        address, record = text.upper(), dict_of(stored)
        sessions: dict[int, tuple[int, float | None, list[Any]]] = {}
        for session in as_list(record, "sessions"):
            if isinstance(session, list) and len(session) == 4:
                start_ms, end_ms, rssi = seconds_ms(session[0]), seconds_ms(session[1]), as_number(session[2])
                if start_ms is not None and end_ms is not None and end_ms >= start_ms:
                    strongest = rssi if rssi is not None and -127 < rssi <= 20 and rssi != 0 else None
                    sessions[start_ms] = (end_ms, strongest, session[3] if isinstance(session[3], list) else [])
        if not ADDRESS.fullmatch(address) or not sessions:
            run.notes.add(HEARD, "heard_span", "heard_span_not_readable", shown(text), name=record.get("name") or None)
            continue
        if address not in addresses:
            addresses[address] = run.add(
                "identifier_address",
                address=address,
                advertised_name=str(record.get("name") or "")[:248] or None,
                first_heard_ms=min(sessions),
                last_heard_ms=max(end_ms for end_ms, _, _ in sessions.values()),
            )
        for start_ms, (end_ms, strongest, scanners) in sessions.items():
            span = {"identifier_address_id": addresses[address], "start_ms": start_ms}
            run.add("identifier_heard_span", at_ms=end_ms, **span, end_ms=end_ms, strongest_rssi_dbm=strongest)
            for key in dict.fromkeys(str(key) for key in scanners if key):
                run.add("identifier_heard_span_scanner", at_ms=end_ms, **span, scanner_id=run.scanners[key])


# -- how good the answers were ---------------------------------------------------------------------------------------------


def _add_daily_statistic(run: Run) -> None:
    """The checks of each day. The old file names a day by its date in Home Assistant's time zone."""
    for date, sources in as_dict(run.stores.data("location_truth"), "days").items():
        try:
            start = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=ZoneInfo(run.facts.time_zone))
        except ValueError:
            run.notes.add(ACCURACY, "daily_statistic", "day_not_readable", date)
            continue
        for source, known_place in KNOWN_PLACES.items():
            if source not in dict_of(sources):
                continue
            row = as_dict(sources, source)
            found = [as_number(row.get(key)) for key in ("n", "floor", "room_n", "room")]
            checks, floors, room_checks, rooms = (-1 if count is None else round(count) for count in found)
            if not (checks >= 1 and 0 <= floors <= checks and 0 <= rooms <= room_checks <= checks):
                run.notes.add(ACCURACY, "daily_statistic", "day_not_readable", date, old_value=source)
                continue
            run.add(
                "accuracy_daily_statistic",
                known_place_type=known_place,
                day_start_ms=round(start.timestamp() * 1000),
                check_count=checks,
                correct_floor_count=floors,
                room_check_count=room_checks,
                correct_room_count=rooms,
            )


def _add_person_counts(run: Run) -> None:
    """Each count of persons that somebody confirmed, with the old estimate beside it."""
    for number, stored in enumerate(as_list(run.stores.data("settings"), "occupancy_training")):
        record = dict_of(stored)
        confirmed, estimated = as_number(record.get("actual")), as_number(record.get("estimated"))
        if confirmed is None or confirmed < 0:
            run.notes.add(SETTINGS, "person_count", "person_count_not_readable", str(number))
            continue
        run.add(
            "occupancy_person_count_check",
            at_ms=time_ms(record.get("ts")),
            confirmed_person_count=round(confirmed),
            estimated_person_count=None if estimated is None or estimated < 0 else round(estimated),
        )
