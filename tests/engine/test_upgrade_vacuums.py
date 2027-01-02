# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the vacuums, their maps and their presets are upgraded (upgrade_vacuums.py and upgrade_vacuum_maps.py), with
made-up store files."""

from __future__ import annotations

import math
from typing import Any

import pytest

from test_upgrade_devices import Home

CREATED = "2026-01-02T03:04:05+00:00"
CREATED_MS = 1767323045000
LATER = "2026-05-06T07:08:09+00:00"
LATER_MS = 1778051289000
NOW = 1_800_000_000_000
# One unit is a millimeter, and the vacuum's y axis goes up.
TO_M = [0.0008, 0.0006, 2.0, 0.0006, -0.0008, 3.0]
OTHER_TO_M = [0.001, 0.0, 1.0, 0.0, -0.001, 1.0]


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def link(**more: Any) -> dict[str, Any]:
    return {
        "enabled": True,
        "map_id": "m1",
        "floor_id": "ground",
        "to_m": TO_M,
        "read": "camera_attrs",
        "ref": "camera.robo_map",
        "vacuum_entity": "vacuum.robo",
        "robot_map_id": "7",
    } | more


def robot(**more: Any) -> dict[str, Any]:
    return {"robot": {"entity": "vacuum.robo"} | more}


def images(**placements: dict[str, Any]) -> dict[str, Any]:
    """The stores with a floorplan for each vacuum map, at its placement."""
    plans = [
        {"id": key, "name": f"Map {key}", "floor_id": "ground", "created": CREATED, "image": {"filename": "gone.png"}}
        for key in placements
    ]
    usual = {"origin_x_m": 0, "origin_y_m": 0, "scale_x_m": 8, "scale_y_m": 4, "rotation_rad": 0}
    return {
        "maps": {"maps": plans},
        "model": {"map_transforms": {key: usual | placement for key, placement in placements.items()}},
    }


def report(notes: list[tuple]) -> list[tuple]:
    return [note for note in notes if note[0] != "image_file_missing"]


# -- the vacuums ----------------------------------------------------------------------------------------------------------


def test_a_vacuum_keeps_what_a_person_chose(home) -> None:
    choices = robot(
        level="heavy",
        start_mode="both",
        home_on_error_all=True,
        wifi_moving=True,
        ok_kinds=["first", "second"],
        ok_area_kinds=["third"],
    )
    assert report(home.upgrade(vacuum=choices | {"link": link(enabled=False)})) == []
    assert home.rows(
        "SELECT home_assistant_entity_id, entity_domain, network_address, name, list_position, shows_live_place,"
        " new_clean_operation_mode, sends_home_during_outside_cleans, collects_wifi_while_driving, accepted_run_driver,"
        " accepted_area_clean_driver, calibration_points_influence, retired_ms,"
        " (SELECT home_assistant_entity_id FROM entity WHERE id = map_entity_id)"
        " FROM vacuum v JOIN entity e ON e.id = v.entity_id"
    ) == [
        ("vacuum.robo", "vacuum", None, None, 0, 0, "vacuum_and_mop", 1, 1)
        + ("second", "third", "high", None, "camera.robo_map")
    ]


def test_a_vacuum_with_no_choice_has_the_defaults(home) -> None:
    home.upgrade(vacuum=robot(start_mode="last", ok_kinds=[]))
    assert home.rows(
        "SELECT shows_live_place, new_clean_operation_mode, sends_home_during_outside_cleans, collects_wifi_while_driving,"
        " accepted_run_driver, calibration_points_influence, map_entity_id FROM vacuum"
    ) == [(1, None, 0, 0, None, None, None)]
    assert home.rows("SELECT count(*) FROM vacuum_beacon_program") == [(0,)]
    assert home.rows("SELECT count(*) FROM configuration_general WHERE configuration_key LIKE 'solver_room%'") == [(0,)]


@pytest.mark.parametrize(
    ("chosen", "influence"),
    [
        ({"level": "off"}, "off"),
        ({"level": "light"}, "low"),
        ({"level": "medium", "use": "none"}, "medium"),
        ({"use": "none"}, "off"),
        ({"use": "fill"}, "medium"),
        ({"use": "full"}, "high"),
        ({"use": "other"}, None),
    ],
)
def test_the_slider_keeps_its_position(home, chosen, influence) -> None:
    home.upgrade(vacuum=robot(**chosen))
    assert home.rows("SELECT calibration_points_influence FROM vacuum") == [(influence,)]


@pytest.mark.parametrize(
    ("data", "address"),
    [
        ({"robot": {"url": "http://word:someone@example.com/"}}, "example.com"),
        ({"robot": {"url": "http://192.0.2.5:80"}}, "192.0.2.5"),
        ({"robot": {"url": "192.0.2.5:8080"}}, "192.0.2.5:8080"),
        ({"link": {"read": "url", "ref": "http://robo.local/api/v2/robot/state/map"}}, "robo.local"),
        ({"robot": {"url": "robo.local"}, "link": {"read": "url", "ref": "http://192.0.2.5"}}, "robo.local"),
        ({"robot": {"entity": "vacuum.robo", "url": "http://robo.local:port"}}, None),
        ({"robot": {"entity": "vacuum.robo", "url": "not an address"}}, None),
        ({"robot": {"entity": "vacuum.robo", "url": f"http://{'a' * 300}"}}, None),
        ({"robot": {"entity": "vacuum.robo"}, "link": {"read": "camera_attrs", "ref": "camera.robo"}}, None),
    ],
)
def test_only_the_address_in_an_old_url_stays(home, data, address) -> None:
    home.upgrade(vacuum=data)
    assert home.rows("SELECT network_address FROM vacuum") == [(address,)]


def test_a_home_with_no_vacuum_gets_none(home) -> None:
    assert home.upgrade(vacuum={"robot": {"entity": "switch.robo"}, "link": None, "runs": [], "pending": []}) == []
    assert home.rows("SELECT count(*) FROM vacuum") == [(0,)]


def test_a_vacuum_that_nothing_can_reach_stays_for_its_records(home) -> None:
    home.upgrade(vacuum={"runs": [{"id": "r1"}]})
    assert home.rows("SELECT entity_id, network_address, retired_ms FROM vacuum") == [(None, None, NOW)]


def test_a_link_alone_names_the_vacuum(home) -> None:
    home.upgrade(vacuum={"link": link(read="url", ref="robo.local")})
    assert home.rows("SELECT home_assistant_entity_id, network_address, map_entity_id FROM vacuum JOIN entity") == [
        ("vacuum.robo", "robo.local", None)
    ]


def test_the_map_of_a_vacuum_that_nothing_can_reach_stays(home) -> None:
    home.upgrade(vacuum={"link": link(vacuum_entity=None)})
    assert home.rows("SELECT retired_ms, (SELECT count(*) FROM vacuum_map) FROM vacuum") == [(NOW, 1)]


def test_a_retired_vacuum_leaves_its_entity_to_another_one(home) -> None:
    listed = {"robot": {"url": "http://robo.local"}, "fleet": [{"id": "3", "entity_id": "vacuum.robo"}]}
    notes = home.upgrade(vacuum=listed, **{"vacuum.2": robot()})
    assert notes == [("vacuum_not_in_the_list", "2", "vacuum.robo", None)]
    assert home.rows("SELECT entity_id, retired_ms FROM vacuum ORDER BY id") == [(None, None), (1, NOW), (1, None)]


def test_each_listed_vacuum_gets_its_row(home) -> None:
    fleet = [
        {"id": "3", "entity_id": "vacuum.third", "url": "", "name": "Third", "added": 1},
        {"id": "4", "entity_id": "", "url": "http://fourth.local", "name": "fourth.local", "added": 2},
    ]
    notes = home.upgrade(
        vacuum=robot() | {"fleet": fleet},
        **{"vacuum.2": {"robot": {"entity": "vacuum.second"}}, "vacuum.3": {"robot": {"level": "light"}}},
    )
    assert notes == [("vacuum_not_in_the_list", "2", "vacuum.second", None)]
    assert home.rows(
        "SELECT home_assistant_entity_id, network_address, list_position, calibration_points_influence, retired_ms"
        " FROM vacuum LEFT JOIN entity ON entity.id = entity_id ORDER BY vacuum.id"
    ) == [
        ("vacuum.robo", None, 0, None, None),
        ("vacuum.second", None, 1, None, NOW),
        ("vacuum.third", None, 2, "low", None),
        (None, "fourth.local", 3, None, None),
    ]


def test_two_vacuums_with_one_entity_are_two_rows(home) -> None:
    fleet = [{"id": "2", "entity_id": "vacuum.robo"}]
    notes = home.upgrade(vacuum=robot() | {"fleet": fleet}, **{"vacuum.2": robot(url="http://robo.local")})
    assert notes == [("entity_of_another_vacuum", "2", "vacuum.robo", None)]
    assert home.rows("SELECT entity_id IS NULL, network_address, retired_ms FROM vacuum ORDER BY id") == [
        (0, None, None),
        (1, "robo.local", None),
    ]


# -- the program and the error stop ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("program", "row"),
    [
        ({"on": True, "outside": True, "f1": "passed", "resume_failed": 1}, (1, 1, 0, 1, 0, 1, None)),
        ({"on": True, "off_why": "f1_failed", "resume_failed": 0}, (1, 0, 0, 0, 0, 0, None)),
        ({"on": False, "off_why": "f1_failed", "f1": "failed"}, (0, 0, 0, 0, 0, 0, "first_pause")),
        ({"on": False, "off_why": "resume_failed", "resume_failed": 2}, (0, 0, 0, 0, 0, 0, "not_resumed")),
        ({"on": False, "mapping_failed": True, "bypass": {"outing": None}}, (0, 0, 1, 0, 1, 0, None)),
        ({"bypass": {"outing": "o1"}}, (0, 0, 0, 0, 0, 0, None)),
    ],
)
def test_the_program_keeps_its_choices_and_what_it_learned(home, program, row) -> None:
    home.upgrade(vacuum=robot(beacon=program))
    assert home.rows(
        "SELECT enabled, pauses_outside_cleans, skips_next_clean, pause_proven, avoids_mapping_passes,"
        " last_pause_not_resumed, disabled_reason FROM vacuum_beacon_program"
    ) == [row]


@pytest.mark.parametrize(("is_listed", "value"), [(True, [(1,)]), (False, [])])
def test_the_switch_of_any_vacuum_in_use_sets_the_key(home, is_listed, value) -> None:
    fleet = [{"id": "2", "entity_id": "vacuum.second"}] if is_listed else []
    first = robot(beacon={"tighten": False}) | {"fleet": fleet}
    home.upgrade(vacuum=first, **{"vacuum.2": {"robot": {"entity": "vacuum.second", "beacon": {"tighten": True}}}})
    query = "SELECT value FROM configuration_general WHERE configuration_key = 'solver_room_offsets_enabled'"
    assert home.rows(query) == value


@pytest.mark.parametrize(
    ("stop", "row"),
    [
        ({"room": "Hall", "error": "Stuck", "what": "no_move"}, ("Hall", "Stuck", "did_not_move")),
        ({"room": "Gone", "error": None, "what": "going"}, (None, None, None)),
        ({"room": None, "error": "", "what": "again"}, (None, None, "stopped_again")),
    ],
)
def test_the_last_error_stop_stays(home, stop, row) -> None:
    home.upgrade(vacuum=robot(trouble={"at": LATER} | stop))
    assert home.rows(
        "SELECT stopped_ms, name, error_text, outcome FROM vacuum_error_stop LEFT JOIN room ON room.id = room_id"
    ) == [(LATER_MS, *row)]
    assert home.rows("SELECT count(*) FROM room WHERE name = 'Gone'") == [(0,)]


def test_an_error_stop_with_no_time_gets_no_row(home) -> None:
    home.upgrade(vacuum=robot(trouble={"at": None, "what": "home"}))
    assert home.rows("SELECT count(*) FROM vacuum_error_stop") == [(0,)]


# -- the maps -------------------------------------------------------------------------------------------------------------


def in_the_house(numbers: list[float], x: float, y: float) -> tuple[float, float]:
    """The old formula from the vacuum's own units to meters in the house."""
    a, b, c, d, e, f = numbers
    return a * x + b * y + c, d * x + e * y + f


@pytest.mark.parametrize(
    ("numbers", "unit_m", "side"),
    [(TO_M, 0.001, -1), ([0.0, -0.01, 5.0, 0.01, 0.0, -2.0], 0.01, 1), ([-1.0, 0.0, 0.0, 0.0, 1.0, 0.0], 1, -1)],
)
def test_the_six_numbers_become_a_place_and_a_rotation(home, numbers, unit_m, side) -> None:
    """A place on the map in meters, turned over where the vacuum's y axis goes up, has the same place in the house."""
    assert home.upgrade(vacuum=robot() | {"link": link(to_m=numbers)}) == []
    origin_x, origin_y, degrees = home.rows(
        "SELECT placed_origin_x_m, placed_origin_y_m, placed_rotation_degrees FROM vacuum_map_placement"
    )[0]
    cos, sin = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    for x, y in ((0, 0), (1000, 0), (0, 1000), (-300, 700)):
        map_x, map_y = x * unit_m, y * unit_m * side
        here = origin_x + map_x * cos - map_y * sin, origin_y + map_x * sin + map_y * cos
        assert here == pytest.approx(in_the_house(numbers, x, y))


@pytest.mark.parametrize("numbers", [[0.001, 0, 0, 0, 0.0012, 0], [0.001, 0.0001, 0, 0, 0.001, 0]])
def test_another_scale_or_a_shear_is_in_the_report(home, numbers) -> None:
    notes = home.upgrade(vacuum=robot() | {"link": link(to_m=numbers)})
    assert notes == [("line_up_changed_the_shape", "m1", None, None)]
    assert home.rows("SELECT count(*) FROM vacuum_map_placement") == [(1,)]


@pytest.mark.parametrize("more", [{"to_m": None}, {"to_m": [1, 2, 3, 4, 5]}, {"to_m": [1, 1, 0, 1, 1, 0]}])
def test_a_link_that_nothing_can_read_gives_no_map(home, more) -> None:
    notes = home.upgrade(vacuum=robot() | {"link": link(**more)}, **images(m1={}))
    assert report(notes) == [("line_up_not_readable", "m1", None, None)]
    assert home.rows("SELECT count(*) FROM vacuum_map") == [(0,)]
    assert home.rows("SELECT floorplan_type FROM floorplan") == [("scale_drawing",)]


def test_a_link_on_no_floor_gives_no_map(home) -> None:
    home.floors = ("Ground", "Upstairs")
    assert home.upgrade(vacuum=robot() | {"link": link(floor_id="gone")}) == [
        ("line_up_not_readable", "m1", None, None)
    ]


PLACEMENT = (
    "SELECT manufacturer_map_id, retired_ms, line_up_method, fit_fraction, floor_in_rooms_fraction, placed_ms,"
    " round(placed_origin_x_m, 6) FROM vacuum_map m JOIN vacuum_map_placement ON vacuum_map_id = m.id ORDER BY m.id"
)


def test_an_automatic_line_up_keeps_its_fit_and_the_map_before_it(home) -> None:
    fit = {"at": LATER, "score": 1.2, "inside": 0.9, "before": link(to_m=OTHER_TO_M, map_id="m0", robot_map_id="6")}
    home.upgrade(vacuum=robot() | {"link": link(auto_linked=fit)}, **images(m0={}, m1={}))
    assert home.rows(PLACEMENT) == [
        ("7", None, "fit", 1, 0.9, LATER_MS, 2),
        ("6", NOW, "user", None, None, CREATED_MS, 1),
    ]
    assert home.rows(
        "SELECT name, vacuum_map_id FROM floorplan p JOIN floorplan_vacuum_map ON floorplan_id = p.id ORDER BY name"
    ) == [("Map m0", 2), ("Map m1", 1)]


def test_an_incomplete_fit_gives_no_numbers(home) -> None:
    home.upgrade(vacuum=robot() | {"link": link(auto_linked={"at": LATER, "score": 0.8, "before": None})})
    assert home.rows(PLACEMENT) == [("7", None, "fit", None, None, LATER_MS, 2)]


def test_a_new_line_up_of_one_map_gives_no_second_map(home) -> None:
    fit = {"at": LATER, "before": link(to_m=OTHER_TO_M, map_id="m0")}
    home.upgrade(vacuum=robot() | {"link": link(auto_linked=fit)}, **images(m0={}, m1={}))
    assert home.rows(PLACEMENT) == [("7", None, "fit", None, None, LATER_MS, 2)]
    assert home.rows("SELECT name, floorplan_type FROM floorplan ORDER BY name") == [
        ("Map m0", "scale_drawing"),
        ("Map m1", "vacuum_map"),
    ]


@pytest.mark.parametrize("old_map", ["6", "7", None])
def test_a_map_that_the_dock_placed_keeps_the_old_map_with_its_image(home, old_map) -> None:
    """The vacuum drew a new map with other axes, also where it gave the map the same id."""
    before = {"to_m": OTHER_TO_M, "robot_map_id": old_map, "dock_pose": None}
    home.upgrade(vacuum=robot() | {"link": link(anchored={"at": LATER}, before_anchor=before)}, **images(m1={}))
    assert home.rows(PLACEMENT) == [
        ("7", None, "dock", None, None, LATER_MS, 2),
        (old_map, NOW, "user", None, None, CREATED_MS, 1),
    ]
    assert home.rows("SELECT vacuum_map_id FROM floorplan_vacuum_map") == [(2,)]


def test_maps_with_no_id_are_different_maps(home) -> None:
    fit = {"at": LATER, "before": link(to_m=OTHER_TO_M, robot_map_id=None)}
    home.upgrade(vacuum=robot() | {"link": link(auto_linked=fit, robot_map_id=None)})
    assert [row[1] for row in home.rows(PLACEMENT)] == [None, NOW]


@pytest.mark.parametrize(
    ("backup", "row"),
    [
        ({"at": "2026-05-06 02:08", "map_id": "7", "index": 0}, ("0", LATER_MS - 9000)),
        ({"at": "2026-05-06 02:08", "map_id": "6", "index": 1}, (None, None)),
        ({"at": "2026-05-06 02:08", "map_id": "7", "index": None}, (None, None)),
        ({"at": "last week", "map_id": "7", "index": 1}, (None, None)),
    ],
)
def test_the_backup_of_the_present_map_stays(home, backup, row) -> None:
    home.facts["time_zone"] = "America/Chicago"
    home.upgrade(vacuum=robot() | {"link": link(backup=backup)})
    assert home.rows("SELECT manufacturer_backup_id, backed_up_ms FROM vacuum_map") == [row]


@pytest.mark.parametrize(("dock", "z"), [({"x_m": 1, "y_m": 1}, -0.4), ({"x_m": 9, "y_m": 1}, 0), (None, 0)])
def test_the_map_is_on_the_surface_of_the_room_with_the_dock(home, dock, z) -> None:
    square = {"type": "poly", "points_m": [[0, 0], [4, 0], [4, 4], [0, 4]]}
    home.upgrade(
        vacuum=robot() | {"link": link(dock=dock)},
        fabric={"floors": {"ground": {"rooms": {"Hall": square}}}},
        model={"room_meta": {"Hall": {"floor_id": "ground", "floor_raise_m": -0.4}}},
    )
    assert home.rows("SELECT placed_origin_z_m FROM vacuum_map_placement") == [(z,)]


# -- the floorplan of a map -----------------------------------------------------------------------------------------------


def test_the_floorplan_of_a_map_keeps_its_place_in_the_house(home) -> None:
    placed = {"origin_x_m": 1, "origin_y_m": 2, "rotation_rad": 0.5}
    notes = home.upgrade({"hidden_map_ids": ["m1"]}, vacuum=robot() | {"link": link()}, **images(m1=placed))
    assert report(notes) == []
    assert home.rows(
        "SELECT name, floor_id, floorplan_type, hidden, placed_width_m, floorplan_image_id, created_ms FROM floorplan"
    ) == [("Map m1", None, "vacuum_map", 1, None, 1, CREATED_MS)]
    x, y, width, depth, turn, map_x, map_y, map_turn = home.rows(
        "SELECT map_origin_x_m, map_origin_y_m, map_width_m, map_depth_m, map_rotation_degrees, placed_origin_x_m,"
        " placed_origin_y_m, placed_rotation_degrees FROM floorplan_vacuum_map JOIN vacuum_map_placement USING (vacuum_map_id)"
    )[0]
    cos, sin = math.cos(math.radians(map_turn)), math.sin(math.radians(map_turn))
    assert (map_x + x * cos - y * sin, map_y + x * sin + y * cos) == pytest.approx((1, 2))
    assert (width, depth) == (8, 4)
    assert math.radians(turn + map_turn) == pytest.approx(0.5)


@pytest.mark.parametrize(
    "placement", [{"shear_rad": 0.01}, {"floor_id": "upstairs"}, {"scale_x_m": 0}, {"scale_y_m": -4}]
)
def test_a_floorplan_that_does_not_fit_the_map_keeps_its_own_place(home, placement) -> None:
    home.floors = ("Ground", "Upstairs")
    stores = images(m1=placement)
    stores["maps"]["maps"][0]["floor_id"] = placement.get("floor_id", "ground")
    home.upgrade(vacuum=robot() | {"link": link()}, **stores)
    assert home.rows("SELECT floorplan_type, placed_width_m > 0 FROM floorplan") == [("scale_drawing", 1)]
    assert home.rows("SELECT count(*) FROM floorplan_vacuum_map") == [(0,)]


def test_a_map_with_no_floorplan_has_only_its_placement(home) -> None:
    assert home.upgrade(vacuum=robot() | {"link": link(map_id="gone")}) == []
    assert home.rows("SELECT count(*) FROM vacuum_map_placement") == [(1,)]


# -- the presets ----------------------------------------------------------------------------------------------------------


PRESET_ROOMS = (
    "SELECT p.name, r.list_position, room.name, s.manufacturer_segment_id, s.name FROM vacuum_preset_room r"
    " JOIN vacuum_preset p ON p.id = vacuum_preset_id LEFT JOIN room ON room.id = r.room_id"
    " LEFT JOIN vacuum_segment s ON s.id = vacuum_segment_id ORDER BY p.list_position, r.list_position"
)


def test_a_preset_keeps_its_rooms_in_their_order(home) -> None:
    presets = [
        {"id": "a", "name": "Evening", "rooms": ["Kitchen", "Cellar", "Hall", "Kitchen"]},
        {"id": "b", "name": "Night", "segments": [{"id": "3", "name": "Bath", "area": 4}, {"id": "1", "name": ""}]},
        {"id": "c", "name": "Bath", "segments": [{"id": "3", "name": "Bath"}]},
        {"id": "d", "name": "", "rooms": ["Hall"]},
    ]
    notes = home.upgrade(vacuum=robot(presets=presets) | {"link": link()})
    assert notes == [("preset_room_not_found", "a", "Evening", "Cellar"), ("preset_not_readable", "d", None, None)]
    assert home.rows(PRESET_ROOMS) == [
        ("Evening", 0, "Kitchen", None, None),
        ("Evening", 1, "Hall", None, None),
        ("Night", 0, None, "3", "Bath"),
        ("Night", 1, None, "1", None),
        ("Bath", 0, None, "3", "Bath"),
    ]
    assert home.rows("SELECT count(*) FROM vacuum_segment") == [(2,)]


def test_a_segment_needs_the_present_map(home) -> None:
    presets = [{"id": "a", "name": "Night", "segments": [{"id": "3", "name": "Bath"}, {"id": "4"}, {"name": "Den"}]}]
    earlier = link(to_m=None, auto_linked={"at": LATER, "before": link(robot_map_id="6")})
    notes = home.upgrade(vacuum=robot(presets=presets) | {"link": earlier})
    assert notes == [("line_up_not_readable", "m1", None, None)] + [
        ("preset_room_not_found", "a", "Night", room) for room in ("Bath", "4", "Den")
    ]
    assert home.rows("SELECT name FROM vacuum_preset") == [("Night",)]
    assert home.rows("SELECT retired_ms FROM vacuum_map") == [(NOW,)]


def test_a_segment_with_no_id_is_in_the_report(home) -> None:
    presets = [{"id": "a", "name": "Night", "segments": [{"name": "Den"}]}]
    notes = home.upgrade(vacuum=robot(presets=presets) | {"link": link()})
    assert notes == [("preset_room_not_found", "a", "Night", "Den")]


def test_a_vacuum_with_no_id_is_in_the_list(home) -> None:
    notes = home.upgrade(vacuum=robot() | {"fleet": [{"name": "Lost", "entity_id": "vacuum.lost"}]})
    assert notes == [("vacuum_not_readable", None, "Lost", None)]
    assert home.rows("SELECT count(*) FROM vacuum") == [(1,)]
