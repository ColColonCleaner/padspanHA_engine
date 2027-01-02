# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the facts from a room scan are upgraded (upgrade_floorplan_files.py), with a made-up scan."""

from __future__ import annotations

from typing import Any

import pytest

from test_upgrade_floorplans import Home, notes_but_images, plan

SCAN = {
    "source": "roomplan",
    "rooms": [{"name": "Kitchen", "points": [[0, 0], [0.5, 0], [0.5, 1], [0, 1]]}],
    "corners": [[0, 0], [0.5, 0.25]],
    "heights_m": [2.4, 2.9],
    "furniture": [
        {
            "recipe": {"kind": "table", "params": {}, "colors": [], "width_m": 1.6, "depth_m": 0.9, "height_m": 0.75},
            "label": "Table",
            "at": [0.25, 0.5],
            "rotation": 90.0,
        }
    ],
    "skipped": [{"what": "devices", "n": 3}, {"what": "rooms_over", "n": 1}],
    "room_pick": None,
}


@pytest.fixture
def home(tmp_path) -> Home:
    made = Home(tmp_path)
    made.areas = ["Hall"]
    return made


def scan(key: str = "a", **more: Any) -> dict[str, Any]:
    return plan(key, kind="scan", scan=SCAN | more)


def suggestions(home: Home, columns: str) -> list[tuple]:
    return home.rows(f"SELECT {columns} FROM floorplan_suggestion ORDER BY floorplan_id, suggestion_number")


def test_a_scan_keeps_its_wall_ends_its_rooms_and_its_furniture(home) -> None:
    assert notes_but_images(home.upgrade(scan())) == []
    assert home.rows("SELECT floorplan_type, quarter_turn_uncertain FROM floorplan_file") == [("scan", 0)]
    assert home.rows("SELECT wall_end_number, x_fraction, y_fraction FROM floorplan_file_wall_end") == [
        (1, 0, 0),
        (2, 0.5, 0.25),
    ]
    assert home.rows("SELECT part_type, part_count FROM floorplan_file_omitted_part ORDER BY 1") == [
        ("device", 3),
        ("extra_room", 1),
    ]
    assert suggestions(
        home,
        "suggestion_number, source_type, suggestion_type, x_fraction, y_fraction, rotation_degrees, source_name, width_m, depth_m, height_m,"
        " form_type, room_id, answer",
    ) == [
        (1, "file", "room", 0.25, 0.5, None, "Kitchen", None, None, 2.9, None, None, None),
        (2, "file", "furniture", 0.25, 0.5, 90, "Table", 1.6, 0.9, 0.75, "table", None, None),
    ]
    assert home.rows("SELECT line_position, x_fraction, y_fraction FROM floorplan_suggestion_point") == [
        (0, 0, 0),
        (1, 0.5, 0),
        (2, 0.5, 1),
        (3, 0, 1),
    ]


def test_only_a_floorplan_from_a_file_has_such_facts(home) -> None:
    home.upgrade(plan("a", scan=SCAN), scan("b", source="dxf", placed={"turn_unsure": True}))
    assert home.rows("SELECT floorplan_id, floorplan_type, quarter_turn_uncertain FROM floorplan_file") == [
        (2, "drawing_file", 0)
    ]


def test_a_scan_with_an_unsure_direction_keeps_that_mark(home) -> None:
    home.upgrade(scan(placed={"fit": True, "turn_unsure": True}))
    assert home.rows("SELECT quarter_turn_uncertain FROM floorplan_file") == [(1,)]


def test_an_unknown_type_of_an_omitted_part_counts_as_another_one(home) -> None:
    skipped = [{"what": "other", "n": 2}, {"what": "made_up", "n": 3}, {"what": "bad", "n": 0}]
    home.upgrade(scan(skipped=skipped))
    assert home.rows("SELECT part_type, part_count FROM floorplan_file_omitted_part") == [("other", 5)]


def test_a_guessed_height_is_no_height(home) -> None:
    home.upgrade(scan(furniture=[SCAN["furniture"][0] | {"height_guessed": True}]))
    assert suggestions(home, "suggestion_type, height_m") == [("room", 2.9), ("furniture", None)]


def test_a_part_that_nothing_can_read_is_in_the_report_and_keeps_its_number(home) -> None:
    table = SCAN["furniture"][0]
    rooms = [{"name": "Line", "points": [[0, 0], [1, 1]]}, SCAN["rooms"][0]]
    furniture = [
        table | {"at": None},
        table | {"recipe": {"kind": "table"}},
        table | {"recipe": table["recipe"] | {"kind": "Big table"}},
        table,
    ]
    notes = home.upgrade(scan(rooms=rooms, furniture=furniture))
    assert notes_but_images(notes) == [
        ("room_of_a_file_not_readable", "a", "Line", None),
        *[("furniture_of_a_file_not_readable", "a", "Table", None)] * 3,
    ]
    assert suggestions(home, "suggestion_number, suggestion_type") == [(2, "room"), (6, "furniture")]


# -- which of the house's rooms a room in the file is ---------------------------------------------------------------------


TWO_ROOMS = [{"name": "One", "points": [[0, 0], [1, 0], [1, 1]]}, {"name": "Two", "points": [[0, 0], [1, 0], [0, 1]]}]


def test_the_room_that_a_person_picked_for_a_scan_of_one_room(home) -> None:
    home.upgrade(scan("a", room_pick="Hall"), scan("b", room_pick="Hall", rooms=TWO_ROOMS), scan("c", room_pick="Gone"))
    assert suggestions(home, "floorplan_id, room_id") == [
        (1, 1),
        (1, None),
        (2, None),
        (2, None),
        (2, None),
        (3, None),
        (3, None),
    ]


@pytest.mark.parametrize(
    ("correction", "rooms", "expected"),
    [
        ({"scan_id": "a", "room": "Hall"}, SCAN["rooms"], [1]),
        ({"scan_id": "a", "room": "Hall"}, TWO_ROOMS, []),
        ({"scan_id": "b", "room": "Hall"}, SCAN["rooms"], []),
        ({"scan_id": "a", "room": None, "rooms": [{"scan_id": "a", "room": "Hall", "j": 1}]}, TWO_ROOMS, [1]),
        ({"scan_id": "a", "room": "Hall", "rooms": [{"scan_id": "b", "room": "Hall", "j": 0}]}, TWO_ROOMS, []),
    ],
)
def test_a_correction_says_which_room_a_scanned_room_is(home, correction, rooms, expected) -> None:
    home.corrections = {"drawing": correction, "broken": None}
    home.upgrade(scan(rooms=rooms))
    assert [room for (room,) in suggestions(home, "room_id") if room is not None] == expected
