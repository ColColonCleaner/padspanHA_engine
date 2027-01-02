# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the stays of guests are upgraded (upgrade_guests.py), with made-up store files."""

from __future__ import annotations

from typing import Any

import pytest

from test_upgrade_devices import NOW, ONE, TWO, Home, registry

TAG = "ps_000000000001"
TAGS = {TAG: {"pid": TAG, "label": "Tag", "key": f"ble:{ONE}", "keys": [f"ble:{ONE}"]}}
KEYS = registry(Tag=[ONE])
# The made-up stays start at this second.
T = 1_790_000_000


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def stay(ended: float | None = T + 1000, **more: Any) -> dict[str, Any]:
    usual = {
        "id": "gs_1",
        "pid": TAG,
        "name": "Guest A",
        "start": T,
        "ended": ended,
        "end_how": None,
        "end_planned": None,
    }
    return usual | {"opts": {}, "summary": {}, "live": {}} | more


def guests(*stays: Any, tags: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "tags": TAGS if tags is None else tags,
        "sessions": {f"gs_{number}": one for number, one in enumerate(stays, 1)},
    }


def test_a_running_stay_goes_on_with_its_choices(home) -> None:
    choices = {"counts_home": True, "notify_arrive": False, "notify_leave": False, "quiet": "22:00-06:30"}
    running = stay(None, end_planned=T + 500, opts=choices | {"off_limits": ["Hall", "Hall", "", "Shed"]})
    assert home.upgrade(devices=KEYS, guests=guests(running)) == []
    columns = "device_id, name, counts_as_home, start_ms, planned_end_ms, end_ms, end_reason, notifies_on_arrival"
    more = "notifies_on_departure, quiet_hours_start_minute_of_day, quiet_hours_end_minute_of_day, created_ms"
    assert home.rows(f"SELECT {columns}, {more} FROM guest_stay") == [
        (1, "Guest A", 1, T * 1000, (T + 500) * 1000, None, None, 0, 0, 1320, 390, T * 1000)
    ]
    assert home.rows(
        "SELECT r.name, retired_ms FROM guest_stay_off_limits_room JOIN room r ON r.id = room_id ORDER BY 1"
    ) == [
        ("Hall", None),
        ("Shed", NOW),
    ]


@pytest.mark.parametrize(
    ("old", "new"), [("manual", "user"), ("scheduled", "planned_end"), ("stale", "not_heard"), (None, "user")]
)
def test_an_ended_stay_says_why_it_ended(home, old, new) -> None:
    planned = {"end_planned": T, "opts": {"quiet": "08:00-08:00"}}
    home.upgrade(devices=KEYS, guests=guests(stay(end_how=old, **planned), stay(T - 5)))
    columns = "start_ms, end_ms, end_reason, planned_end_ms, notifies_on_arrival, notifies_on_departure, counts_as_home"
    assert home.rows(f"SELECT {columns}, quiet_hours_start_minute_of_day FROM guest_stay ORDER BY id") == [
        (T * 1000, (T + 1000) * 1000, new, None, 1, 1, 0, None),
        (T * 1000, T * 1000, "user", None, 1, 1, 0, None),
    ]


@pytest.mark.parametrize("tag", [{"key": ONE}, {"key": "gone", "keys": ["gone", ONE]}])
def test_a_tag_with_another_id_is_found_by_its_keys(home, tag) -> None:
    other = "ps_00000000000f"
    home.upgrade(devices=KEYS, guests=guests(stay(None, pid=other), tags={other: tag}))
    assert home.rows("SELECT device_id, end_ms FROM guest_stay") == [(1, None)]


def test_a_stay_runs_only_with_a_guest_tag_of_its_own(home) -> None:
    keys = registry(Tag=[ONE], Keys=[TWO])
    seen = {"last_seen": T + 60}
    stays = [
        stay(None),
        stay(None, summary=seen),
        stay(None, pid="ps_000000000002"),
        stay(None, pid="gone", summary={"last_seen": T - 60}),
    ]
    assert home.upgrade(devices=keys, guests=guests(*stays)) == [
        ("guest_stay_has_no_tag", "gs_2", None, None),
        ("guest_stay_has_no_tag", "gs_3", None, None),
        ("guest_stay_has_no_tag", "gs_4", None, None),
    ]
    assert home.rows("SELECT device_id, end_ms, end_reason FROM guest_stay ORDER BY id") == [
        (1, None, None),
        (1, (T + 60) * 1000, "not_heard"),
        (2, T * 1000, "not_heard"),
        (None, T * 1000, "not_heard"),
    ]


def test_a_stay_that_nothing_can_read_goes_to_the_list(home) -> None:
    assert home.upgrade(devices=KEYS, guests=guests(stay(start=None), stay(name=" "), None)) == [
        ("guest_stay_not_readable", "gs_1", None, None),
        ("guest_stay_not_readable", "gs_2", None, None),
        ("guest_stay_not_readable", "gs_3", None, None),
    ]


def test_each_stay_has_its_recipient(home) -> None:
    targets = ["notify.phone", "", "someone@", "notify.", "phone"]
    stays = [stay(opts={"notify_target": target}) for target in targets]
    assert home.upgrade(devices=KEYS, guests=guests(*stays)) == [
        ("target_not_readable", "gs_3", None, None),
        ("target_not_readable", "gs_4", None, "notify."),
    ]
    columns = "guest_stay_id, home_assistant_notify_action, receives_alarms, receives_house_notifications"
    query = "FROM guest_stay_recipient JOIN notification_recipient r ON r.id = notification_recipient_id ORDER BY 1"
    assert home.rows(f"SELECT {columns} {query}") == [
        (1, "notify.phone", 0, 0),
        (2, "notify.persistent_notification", 0, 0),
        (5, "notify.phone", 0, 0),
    ]


def test_the_whole_summary_of_a_stay_stays(home) -> None:
    rooms = {"Hall": 61.5, "Shed": 30, "Kitchen": 0, "": 5}
    counts = {"first_in": T + 1, "last_out": T + 900, "arrivals": 2, "departures": 3, "notices": 6}
    visits = [[T + 100, "Shed"], [T + 200, "Hall"], [None, "Hall"], [T + 300, ""], [T], None]
    summary = counts | {"rooms": rooms, "off_limits": visits}
    assert home.upgrade(devices=KEYS, guests=guests(stay(summary=summary), stay())) == []
    columns = "first_arrival_ms, last_departure_ms, return_count, departure_count, notification_count"
    assert home.rows(f"SELECT {columns} FROM guest_stay_pre_engine_total ORDER BY guest_stay_id") == [
        ((T + 1) * 1000, (T + 900) * 1000, 2, 3, 4),
        (None, None, 0, 0, 0),
    ]
    assert home.rows(
        "SELECT r.name, duration_ms, retired_ms FROM guest_stay_pre_engine_total_room JOIN room r ON r.id = room_id ORDER BY 1"
    ) == [("Hall", 61_500, None), ("Shed", 30_000, NOW)]
    assert home.rows(
        "SELECT r.name, start_ms, end_ms, start_reason, notification_type, n.created_ms FROM guest_stay_room_span s"
        " JOIN guest_stay_notification n ON n.guest_stay_room_span_id = s.id JOIN room r ON r.id = room_id ORDER BY s.id"
    ) == [
        ("Shed", (T + 70) * 1000, (T + 100) * 1000, "end_known_alone", "off_limits_room", (T + 100) * 1000),
        ("Hall", (T + 170) * 1000, (T + 200) * 1000, "end_known_alone", "off_limits_room", (T + 200) * 1000),
    ]


def test_a_visit_whose_notification_failed_counts_as_none(home) -> None:
    summary = {"notices": 1, "departures": -1, "off_limits": [[T + 100, "Hall"], [T + 200, "Hall"]]}
    home.upgrade(devices=KEYS, guests=guests(stay(summary=summary)))
    assert home.rows("SELECT departure_count, notification_count FROM guest_stay_pre_engine_total") == [(0, 0)]
