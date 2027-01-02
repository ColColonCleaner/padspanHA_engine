# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How a person's answers to the findings are upgraded (upgrade_findings.py), with made-up store files."""

from __future__ import annotations

import hashlib
from typing import Any

import pytest

from test_upgrade_calibration import OTHER, PROXY, heard, point
from test_upgrade_devices import NOW, Home

NOW_S = NOW / 1000
DAY_S = 86_400
ROWS = (
    "SELECT finding_type, scanner_id, calibration_point_id, contradiction_count, room_id, other_room_id, answer, created_ms"
    " FROM accuracy_finding_answer ORDER BY id"
)


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def key(*parts: str) -> str:
    """The old name of a finding."""
    return "f_" + hashlib.sha1("|".join(parts).encode()).hexdigest()[:10]


def stores(cleanup: dict[str, Any] | None = None, **found: dict[str, Any]) -> dict[str, Any]:
    """A home with one vacuum, two scanners and two calibration points. The hall has the id 1, and the kitchen 2."""
    readings = [heard(PROXY), heard(OTHER)]
    return {
        "vacuum": {"robot": {"entity": "vacuum.robo", "found": found}, "cleanup": cleanup or {}},
        "calibration": {
            "points": [point(id="p0", scanner_readings=readings), point(id="p1", scanner_readings=readings)]
        },
    }


@pytest.mark.parametrize(
    ("word", "finding_type"),
    [
        ("weak", "scanner_weak"),
        ("weak_side", "scanner_weak_side"),
        ("silent", "scanner_silent"),
        ("few_packets", "scanner_few_packets"),
        ("moved", "scanner_misplaced"),
        ("other_floor", "scanner_misplaced"),
    ],
)
def test_an_ignored_finding_about_a_scanner_stays_ignored(home, word, finding_type) -> None:
    assert home.upgrade(**stores(ignored={key(word, OTHER): NOW_S - 90 * DAY_S})) == []
    at_ms = NOW - 90 * DAY_S * 1000
    assert home.rows(ROWS) == [(finding_type, 2, None, None, None, None, "ignore", at_ms)]


@pytest.mark.parametrize(("days", "count"), [(6.9, 1), (7, 0), (30, 0)])
def test_an_answer_for_later_hides_a_finding_for_a_week(home, days, count) -> None:
    assert home.upgrade(**stores(later={key("weak", PROXY): NOW_S - days * DAY_S})) == []
    assert home.rows("SELECT count(*), max(answer) FROM accuracy_finding_answer") == [
        (count, "later" if count else None)
    ]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("door_open", "door_open"),
        ("door_closed", "door_closed"),
        ("open_space", "open_edge"),
        ("merge", "merge"),
        ("wall", "built_wall"),
    ],
)
def test_an_answer_about_two_rooms_stays(home, old, new) -> None:
    done = {key("open_space", "ground", "Hall", "Kitchen"): {"kind": "open_space", "answer": old, "ts": NOW_S - 5}}
    assert home.upgrade(**stores(done=done)) == []
    assert home.rows(ROWS) == [("open_edge", None, None, None, 1, 2, new, NOW - 5000)]


def test_the_rooms_of_an_open_edge_are_in_the_order_of_their_ids(home) -> None:
    """The old key has the rooms in the order of their names."""
    rooms = {"Attic": {"type": "poly", "points_m": [[0, 0], [1, 0], [1, 1]]}}
    fabric = {"floors": {"ground": {"rooms": rooms}}}
    home.upgrade(fabric=fabric, **stores(ignored={key("open_space", "ground", "Attic", "Hall"): NOW_S}))
    assert home.rows("SELECT room_id, other_room_id FROM accuracy_finding_answer") == [(1, 3)]


def test_the_stated_room_of_the_points_comes_first(home) -> None:
    home.upgrade(**stores(ignored={key("cal_label", "ground", "Kitchen", "Hall"): NOW_S}))
    assert [row[:6] for row in home.rows(ROWS)] == [("points_in_other_room", None, None, None, 2, 1)]


def test_what_is_right_stays_right(home) -> None:
    cleanup = {"radios_ok": {PROXY: "misplaced", OTHER: "changed"}, "dismissed": {"p1": 6}}
    assert home.upgrade(**stores(cleanup)) == []
    assert home.rows(ROWS) == [
        ("scanner_misplaced", 1, None, None, None, None, "right", NOW),
        ("scanner_changed", 2, None, None, None, None, "right", NOW),
        ("point_contradicted", None, 2, 6, None, None, "right", NOW),
    ]


def test_the_newest_answer_to_a_finding_counts(home) -> None:
    ignored = {key("moved", PROXY): NOW_S - 5, key("other_floor", PROXY): NOW_S - 30}
    home.upgrade(**stores(ignored=ignored, later={key("moved", PROXY): NOW_S - 10}))
    assert [(row[6], row[7]) for row in home.rows(ROWS)] == [("ignore", NOW - 5000)]


def test_the_report_counts_the_answers_to_other_findings(home) -> None:
    edge, weak = key("open_space", "ground", "Hall", "Kitchen"), key("weak", PROXY)
    cleanup = {"radios_ok": {"gone": "changed", PROXY: "weak"}, "dismissed": {"gone": 4, "p0": 0}}
    done = {weak: {"answer": "wall"}, edge: {"answer": None}, "f_0123456789": {"answer": "wall"}}
    notes = home.upgrade(**stores(cleanup, done=done, ignored={key("no_room", "ground", "0"): NOW_S}))
    assert notes == [("answers_to_findings_omitted", None, None, "8")]
    assert home.rows("SELECT count(*) FROM accuracy_finding_answer") == [(0,)]


def test_measurements_that_a_person_set_aside_do_not_count(home) -> None:
    """Somebody moved the scanner then, and the later time of two counts."""
    before, after = "2026-05-06T07:08:09+00:00", "2026-06-06T07:08:09+00:00"
    cleanup = {"aside": {PROXY: {"before": before}, OTHER: {"before": after}}}
    made = stores(cleanup)
    made["calibration"]["cleared"] = {OTHER: before}
    home.upgrade({"scanner_offsets": {PROXY: 1, OTHER: 1}}, **made)
    assert home.rows("SELECT calibration_start_ms FROM scanner ORDER BY id") == [(1778051289000,), (1780729689000,)]
