# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the history, the heard spans, the daily checks and the counts of persons are upgraded (upgrade_history.py), with
made-up store files."""

from __future__ import annotations

import json
from typing import Any

import pytest

from test_upgrade_devices import NOW, ONE, PHONE_KEY, TWO, Home, registry

PROXY, OTHER = "02:00:00:5A:5A:A1", "02:00:00:5A:5A:A2"
SQUARE = {"type": "poly", "points_m": [[0, 0], [10, 0], [10, 10], [0, 10]]}
FABRIC = {"floors": {"ground": {"rooms": {"Hall": SQUARE}}}}
KEYS = registry(Keys=[ONE])
# The made-up history starts at this second.
T = 1_790_000_000


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def frames(home: Home, *stored: tuple[float, list[dict[str, Any]]] | str, name: str = "20260921") -> None:
    """Writes one file of frames. Each frame is a time after `T` and its devices. A text is a line as it is."""
    folder = home.folder / ".storage" / "padspan_ha.traceback_segments"
    folder.mkdir(parents=True, exist_ok=True)
    lines = [line if isinstance(line, str) else json.dumps({"ts": T + line[0], "o": line[1]}) for line in stored]
    (folder / f"{name}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def seen(room: str = "Hall", key: str = ONE, **more: Any) -> dict[str, Any]:
    return {"k": key, "r": room} | more


def spans(home: Home) -> list[tuple]:
    """Each span: the device, the start and the end in seconds after `T`, the room and the reason."""
    return [
        (device, start / 1000 - T, end / 1000 - T, room, reason)
        for device, start, end, room, reason in home.rows(
            "SELECT device_id, start_ms, end_ms, r.name, start_reason FROM positioning_room_span"
            " JOIN room r ON r.id = room_id ORDER BY device_id, start_ms"
        )
    ]


# -- the frames -----------------------------------------------------------------------------------------------------------


def test_a_frame_becomes_a_location(home) -> None:
    home.floors = ("Ground", "Upper")
    frames(
        home,
        (0, [seen(x_m=1.5, y_m=2.5, f="ground", c=0.75)]),
        (10, [seen(x_m=1.5, y_m=2.5, c=7)]),
        (20, [seen("Attic", x_m=1.5, y_m=2.5, f="gone", c=-1)]),
        (30, [seen("Attic", x_m=1.5, f="upper")]),
    )
    assert home.upgrade({"assumed_device_height_m": 1.2}, fabric=FABRIC, devices=KEYS) == []
    columns = "solved_ms, floor_id, r.name, x_m, y_m, z_m, room_confidence_fraction, confidence_radius_m"
    query = f"SELECT {columns} FROM positioning_device_location JOIN room r ON r.id = room_id"
    assert home.rows(query.replace("floor_id", "positioning_device_location.floor_id")) == [
        (T * 1000, 1, "Hall", 1.5, 2.5, 1.2, 0.75, None),
        ((T + 10) * 1000, 1, "Hall", 1.5, 2.5, 1.2, 1, None),
        ((T + 20) * 1000, None, "Attic", None, None, None, 0, None),
        ((T + 30) * 1000, 2, "Attic", None, None, None, None, None),
    ]


@pytest.mark.parametrize(("height", "used"), [(None, 1), (0, 0), (9, 3), (-1, 0)])
def test_a_location_has_the_houses_height(home, height, used) -> None:
    frames(home, (0, [seen(x_m=1, y_m=1)]))
    home.upgrade({"assumed_device_height_m": height}, devices=KEYS)
    assert home.rows("SELECT z_m FROM positioning_device_location") == [(used,)]


def test_the_frames_of_a_room_become_one_span(home) -> None:
    frames(home, (0, [seen()]), (10, [seen()]), (20, [seen("Kitchen")]), (30, [seen("Kitchen")]), (40, [seen()]))
    home.upgrade(devices=KEYS)
    assert spans(home) == [
        (1, 0, 20, "Hall", "engine_start"),
        (1, 20, 40, "Kitchen", "room_change"),
        (1, 40, 40, "Hall", "room_change"),
    ]


def test_a_device_that_was_away_arrives_when_other_frames_go_on(home) -> None:
    keys = registry(Keys=[ONE], Bag=[TWO])
    bag = [(second, [seen("Kitchen", TWO)]) for second in range(10, 1000, 200)]
    frames(home, (0, [seen(), seen("Kitchen", TWO)]), *bag, (1000, [seen(), seen("Kitchen", TWO)]))
    home.upgrade(devices=keys)
    assert spans(home) == [
        (1, 0, 0, "Hall", "engine_start"),
        (1, 1000, 1000, "Hall", "arrival"),
        (2, 0, 1000, "Kitchen", "engine_start"),
    ]


def test_a_gap_in_all_frames_is_no_arrival(home) -> None:
    frames(home, (0, [seen()]), (300, [seen()]), (601, [seen()]), (611, [seen()]))
    home.upgrade(devices=KEYS)
    assert spans(home) == [(1, 0, 300, "Hall", "engine_start"), (1, 601, 611, "Hall", "engine_start")]


def test_a_line_that_nothing_can_read_is_skipped(home) -> None:
    frames(
        home,
        "",
        '{"ts": 17900',
        "[1]",
        '{"o": []}',
        (0, [seen()]),
        (10, [seen("")]),
        (10, [None, seen()]),
        name="20260922",
    )
    frames(home, (20, [seen()]), (5, [seen()]), (20, [seen()]), name="20260923")
    home.upgrade(devices=KEYS)
    assert spans(home) == [(1, 0, 20, "Hall", "engine_start")]
    assert home.rows("SELECT count(*) FROM positioning_device_location") == [(3,)]


def test_a_device_with_two_keys_has_one_place_at_a_time(home) -> None:
    frames(home, (0, [seen(), seen("Kitchen", TWO)]), (10, [seen("Hall", "gone", pid="ps_000000000001")]))
    home.upgrade(devices=registry(Keys=[ONE, TWO]))
    assert spans(home) == [(1, 0, 10, "Hall", "engine_start")]


def test_many_frames_reach_the_database(home) -> None:
    frames(home, *((second, [seen()]) for second in range(0, 100_010, 10)))
    home.upgrade(devices=KEYS)
    assert home.rows("SELECT count(*) FROM positioning_device_location") == [(10_001,)]


def test_the_history_of_no_device_goes_to_the_list(home) -> None:
    frames(home, (0, [seen(key="made up", n="Old tag"), seen(key=f"irk:{PHONE_KEY}", n="Old phone")]))
    log = [{"device": TWO, "to": "Hall", "ts": T, "label": "Bag"}, {"device": PROXY, "to": "Hall", "ts": T}]
    last = {
        "made up 2": {"room": "Hall", "ts": T, "label": "Cup"},
        OTHER: {"room": "Hall", "ts": T},
        "x": {"room": "Hall"},
    }
    assert home.upgrade(movement_history=log, lost_and_found=last) == [
        ("history_of_no_device", "made up", "Old tag", None),
        ("history_of_no_device", "irk", "Old phone", None),
        ("history_of_no_device", TWO, "Bag", None),
        ("history_of_nameless_devices", None, None, "1"),
        ("history_of_no_device", "made up 2", "Cup", None),
        ("history_of_nameless_devices", None, None, "2"),
    ]


# -- the log and the last rooms -------------------------------------------------------------------------------------------


def change(second: float, before: str | None, room: str | None, **more: Any) -> dict[str, Any]:
    return {"device": ONE, "from": before, "to": room, "ts": T + second} | more


def test_a_device_with_no_frame_has_its_spans_from_the_log(home) -> None:
    log = [
        change(50, "Kitchen", "Hall"),
        change(0, None, "Hall"),
        change(20, "Hall", "Kitchen", device="gone", padspan_id="ps_000000000001"),
        change(20, "Hall", "Shed"),
        change(90, "Shed", "Kitchen"),
        change(95, "Kitchen", None),
        {"device": ONE, "to": "Hall"},
        None,
    ]
    home.upgrade(devices=KEYS, movement_history=log)
    assert spans(home) == [
        (1, 0, 20, "Hall", "engine_start"),
        (1, 20, 50, "Kitchen", "room_change"),
        (1, 50, 50, "Hall", "room_change"),
        (1, 90, 90, "Kitchen", "room_change"),
    ]


def test_the_frames_count_before_the_log(home) -> None:
    frames(home, (0, [seen()]))
    home.upgrade(devices=KEYS, movement_history=[change(0, None, "Kitchen"), change(50, "Kitchen", "Shed")])
    assert spans(home) == [(1, 0, 0, "Hall", "engine_start")]


def test_the_last_room_ends_the_newest_span_or_gets_its_own(home) -> None:
    frames(home, (0, [seen(), seen("Hall", TWO)]), (10, [seen(), seen("Hall", TWO)]))
    keys = registry(Keys=[ONE], Bag=[TWO], Cup=[PROXY], Hat=[OTHER])
    last = {
        ONE: {"room": "Hall", "ts": T + 40},
        TWO: {"room": "Shed", "ts": T + 50},
        PROXY: {"room": "Hall", "ts": T - 5},
        "gone": {"room": "Kitchen", "ts": T + 7, "padspan_id": "ps_000000000004"},
        OTHER: {"room": "Hall", "ts": T + 2},
    }
    home.upgrade(devices=keys, lost_and_found=last)
    assert spans(home) == [
        (1, 0, 40, "Hall", "engine_start"),
        (2, 0, 10, "Hall", "engine_start"),
        (2, 50, 50, "Shed", "engine_start"),
        (3, -5, -5, "Hall", "engine_start"),
        (4, 2, 2, "Hall", "engine_start"),
        (4, 7, 7, "Kitchen", "engine_start"),
    ]
    assert home.rows("SELECT name, retired_ms FROM room WHERE name = 'Shed'") == [("Shed", NOW)]


def test_an_older_last_room_changes_nothing(home) -> None:
    frames(home, (0, [seen()]), (10, [seen()]))
    home.upgrade(devices=KEYS, lost_and_found={ONE: {"room": "Shed", "ts": T + 10}})
    assert spans(home) == [(1, 0, 10, "Hall", "engine_start")]


# -- the heard addresses --------------------------------------------------------------------------------------------------


def test_a_session_becomes_a_span_with_its_scanners(home) -> None:
    sessions = [[T, T + 60, -70, [PROXY, OTHER, PROXY, ""]], [T + 900, T + 900, -127, []]]
    heard = {ONE: {"name": "", "sessions": sessions}, TWO.lower(): {"name": "Band", "sessions": [[T, T + 5, 0, None]]}}
    home.facts["scanners"] = ({"source": OTHER, "device_id": "device_1", "area_id": None},)
    assert home.upgrade(devices=KEYS, forensics={"addrs": heard}) == []
    columns = "a.address, device_id, advertised_name, start_ms / 1000, end_ms / 1000, strongest_rssi_dbm"
    query = "FROM identifier_heard_span s JOIN identifier_address a ON a.id = identifier_address_id ORDER BY 1, 4"
    assert home.rows(f"SELECT {columns} {query}") == [
        (ONE, 1, None, T, T + 60, -70),
        (ONE, 1, None, T + 900, T + 900, None),
        (TWO, None, "Band", T, T + 5, None),
    ]
    assert home.rows(
        "SELECT first_heard_ms / 1000, last_heard_ms / 1000 FROM identifier_address WHERE device_id IS NULL"
    ) == [(T, T + 5)]
    assert home.rows(
        "SELECT start_ms / 1000, feed_source_id, retired_ms FROM identifier_heard_span_scanner"
        " JOIN scanner s ON s.id = scanner_id ORDER BY feed_source_id"
    ) == [(T, PROXY, NOW), (T, OTHER, None)]


def test_a_session_that_nothing_can_read_goes_to_the_list(home) -> None:
    good = [T, T + 1, -70, []]
    heard = {
        ONE: {"name": "Band", "sessions": [None, [T], [None, T, -70, []], [T, None, -70, []], [T + 9, T, -70, []]]},
        "made up": {"sessions": [good]},
        TWO: {"name": "n" * 300, "sessions": [good]},
    }
    assert home.upgrade(forensics={"addrs": heard}) == [
        ("heard_span_not_readable", ONE, "Band", None),
        ("heard_span_not_readable", "made up", None, None),
    ]
    assert home.rows("SELECT address, length(advertised_name) FROM identifier_address") == [(TWO, 248)]


# -- the daily checks and the counts of persons ---------------------------------------------------------------------------


def checks(count: Any = 10, floors: Any = 9, room_checks: Any = 8, rooms: Any = 7) -> dict[str, Any]:
    return {"n": count, "floor": floors, "room_n": room_checks, "room": rooms, "rooms": {"Hall": [7, 8, 9]}}


def test_each_day_and_each_known_place_has_one_row(home) -> None:
    home.facts["time_zone"] = "America/Chicago"
    days = {"2026-07-01": {"dock": checks(), "spots": checks(1, 0, 0, 0)}, "2026-12-01": {"clean": checks(3, 3, 3, 3)}}
    assert home.upgrade(location_truth={"days": days}) == []
    assert home.rows("SELECT * FROM accuracy_daily_statistic ORDER BY day_start_ms, known_place_type")[0][:6] == (
        "dock",
        1_782_882_000_000,
        10,
        9,
        8,
        7,
    )
    assert home.rows("SELECT known_place_type, day_start_ms FROM accuracy_daily_statistic ORDER BY 2, 1") == [
        ("dock", 1_782_882_000_000),
        ("spot", 1_782_882_000_000),
        ("clean", 1_796_104_800_000),
    ]


@pytest.mark.parametrize(
    "row",
    [
        checks(0, 0, 0, 0),
        checks(5),
        checks(floors=-1),
        checks(floors=11),
        checks(rooms=9),
        checks(room_checks=11),
        checks(True),
        checks(None),
        {},
    ],
)
def test_a_day_with_impossible_counts_goes_to_the_list(home, row) -> None:
    assert home.upgrade(location_truth={"days": {"2026-07-01": {"dock": row}, "made up": {"dock": checks()}}}) == [
        ("day_not_readable", "2026-07-01", None, "dock"),
        ("day_not_readable", "made up", None, None),
    ]
    assert home.rows("SELECT * FROM accuracy_daily_statistic") == []


def test_a_confirmed_count_of_persons_stays_with_its_estimate(home) -> None:
    counts = [
        {"ts": "2026-01-02T03:04:05+00:00", "actual": 3, "estimated": 2, "room": ""},
        {"actual": 0, "estimated": None},
        {"actual": 1, "estimated": -1},
        {"actual": None},
        {"actual": -1},
    ]
    assert home.upgrade({"occupancy_training": counts}) == [
        ("person_count_not_readable", "3", None, None),
        ("person_count_not_readable", "4", None, None),
    ]
    columns = "confirmed_person_count, estimated_person_count, created_ms"
    assert home.rows(f"SELECT {columns} FROM occupancy_person_count_check ORDER BY id") == [
        (3, 2, 1_767_323_045_000),
        (0, None, NOW),
        (1, None, NOW),
    ]
