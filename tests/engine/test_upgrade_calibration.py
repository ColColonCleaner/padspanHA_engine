# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the calibration points, their walks, senders and scanners, and the radio model's type are upgraded
(upgrade_calibration.py), with made-up store files."""

from __future__ import annotations

from typing import Any

import pytest

from test_upgrade_devices import NOW, ONE, TWO, Home, registry
from test_upgrade_floorplans import placed, plan

PROXY, OTHER = "02:00:00:5A:5A:A1", "02:00:00:5A:5A:A2"
TIME, TIME_MS = "2026-01-02T03:04:05+00:00", 1_767_323_045_000
SQUARE = {"type": "poly", "points_m": [[0, 0], [10, 0], [10, 10], [0, 10]]}
FABRIC = {"floors": {"ground": {"rooms": {"Hall": SQUARE}}}}


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def heard(source: str = PROXY, samples: tuple[float, ...] = (-60, -61, -70), **more: Any) -> dict[str, Any]:
    return {"source": source, "rssi_samples": list(samples), "mean_rssi": -61, "sample_count": len(samples)} | more


def point(**values: Any) -> dict[str, Any]:
    usual = {"id": "cp_1", "x_m": 1.5, "y_m": 2.5, "floor_id": "ground", "collected_at": TIME, "weight": 1.0}
    return usual | {"scanner_readings": [heard()]} | values


def points(*stored: Any, **more: Any) -> dict[str, Any]:
    return {"points": list(stored), "model": {}} | more


def column(home: Home, name: str) -> list[Any]:
    return [value for (value,) in home.rows(f"SELECT {name} FROM calibration_point ORDER BY id")]


# -- the points -----------------------------------------------------------------------------------------------------------


def test_a_point_keeps_its_place_its_time_and_its_sender(home) -> None:
    stored = point(room="Hall", device_id=f"ble:{ONE}", label="By the door")
    assert home.upgrade(fabric=FABRIC, devices=registry(Keys=[ONE]), calibration=points(stored)) == []
    columns = "creation_method, floor_id, stated_room_id, x_m, y_m, z_m, z_is_provisional, measured_ms, created_ms, weight_fraction"
    assert home.rows(f"SELECT {columns} FROM calibration_point") == [
        ("spot", 1, None, 1.5, 2.5, 1.0, 1, TIME_MS, TIME_MS, 1.0)
    ]
    assert home.rows("SELECT id, device_id FROM calibration_sender") == [(1, 1)]
    assert column(home, "calibration_sender_id") == [1]


@pytest.mark.parametrize(
    ("values", "method"),
    [
        ({"label": "[auto] Keys"}, "stationary_beacon"),
        ({"label": "[robot] run_1 Hall"}, "vacuum"),
        ({"label": "[vacuum] tag"}, "vacuum"),
        ({"label": "Keys", "source": "beacon_tune"}, "beacon_tune"),
        ({"label": "[walk]"}, "spot"),
        ({"label": "My [auto] spot"}, "spot"),
        ({"label": "", "source": "made up"}, "spot"),
    ],
)
def test_the_label_or_the_source_says_what_made_a_point(home, values, method) -> None:
    home.upgrade(calibration=points(point(**values)))
    assert column(home, "creation_method") == [method]
    assert home.rows("SELECT id FROM calibration_walk") == []


def test_a_measured_height_stays_and_a_missing_one_is_the_houses(home) -> None:
    stored = [point(device_height_m=0.1), point(), point(device_height_m=500), point(device_height_m=-500)]
    home.upgrade({"assumed_device_height_m": 1.2}, calibration=points(*stored))
    assert home.rows("SELECT z_m, z_is_provisional FROM calibration_point ORDER BY id") == [
        (0.1, 0),
        (1.2, 1),
        (100, 0),
        (-50, 0),
    ]


@pytest.mark.parametrize(("height", "used"), [(0, 0), (9, 3), (-1, 0)])
def test_the_houses_height_stays_in_its_range(home, height, used) -> None:
    home.upgrade({"assumed_device_height_m": height}, calibration=points(point()))
    assert column(home, "z_m") == [used]


@pytest.mark.parametrize(("weight", "fraction"), [(5.0, 1), (0.1, 0.1), (0.001, 0.01), (None, 1)])
def test_the_weight_of_a_point_becomes_a_fraction(home, weight, fraction) -> None:
    home.upgrade(calibration=points(point(weight=weight)))
    assert column(home, "weight_fraction") == [fraction]


def test_a_vacuums_point_gets_the_whole_weight_of_its_visit(home) -> None:
    shared = {"weight": 0.125, "robot_weight": 0.5}
    home.upgrade(calibration=points(point(label="[robot] run_1 Hall", **shared), point(**shared)))
    assert column(home, "weight_fraction") == [0.5, 0.125]


def test_a_point_with_no_time_gets_the_time_of_the_upgrade(home) -> None:
    home.upgrade(calibration=points(point(collected_at=None)))
    assert column(home, "measured_ms") == [NOW]


# -- the place ------------------------------------------------------------------------------------------------------------


def test_a_point_on_no_known_floor_keeps_its_place_and_its_room(home) -> None:
    home.floors = ("Ground", "Upper")
    gone = {"floor_id": "attic", "device_height_m": 1.1}
    stored = [point(room="Attic", **gone), point(room="Hall", **gone), point(room="", **gone)]
    assert home.upgrade(fabric=FABRIC, calibration=points(*stored)) == []
    columns = "floor_id, x_m, z_m, z_is_provisional, (SELECT name FROM room WHERE room.id = stated_room_id)"
    assert home.rows(f"SELECT {columns} FROM calibration_point ORDER BY id") == [
        (None, 1.5, None, 0, "Attic"),
        (1, 1.5, 1.1, 0, None),
        (None, 1.5, None, 0, None),
    ]


@pytest.mark.parametrize(
    ("records", "map_id", "place"),
    [({"a": placed(1.5, 2)}, "a", [(1.5 + 0.2 * 8, 2 + 0.2 * 4, 1)]), ({}, "a", []), ({"a": placed()}, "gone", [])],
)
def test_a_place_on_an_image_counts_when_a_person_placed_the_floorplan(home, records, map_id, place) -> None:
    home.floors = ("Ground", "Upper")
    stored = point(x_m=None, y_m=None, x_frac=0.2, y_frac=0.2, map_id=map_id, floor_id="", room="Den")
    found = home.upgrade(maps={"maps": [plan("a")]}, model={"map_transforms": records}, calibration=points(stored))
    assert home.rows("SELECT x_m, y_m, floor_id FROM calibration_point") == [pytest.approx(row) for row in place]
    left_out = [] if place else [("point_without_place", "cp_1", "Den", None)]
    assert [note for note in found if note[1] == "cp_1"] == left_out


def test_a_point_with_no_place_or_no_signal_goes_to_the_list(home) -> None:
    lost, silent = point(id="cp_2", x_m=None), point(id="cp_3", room="Hall", scanner_readings=[])
    walk = point(id="cp_4", room="Hall", source="room_walk", scanner_readings=[{"source": PROXY}])
    assert home.upgrade(calibration=points(lost, silent, walk)) == [
        ("point_without_place", "cp_2", None, None),
        ("point_without_signal", "cp_3", "Hall", None),
        ("point_without_signal", "cp_4", "Hall", None),
    ]
    assert home.rows("SELECT id FROM calibration_point UNION SELECT id FROM calibration_walk") == []


# -- the walks ------------------------------------------------------------------------------------------------------------


def test_the_points_of_a_walk_share_one_row(home) -> None:
    hall = {"room": "Hall", "label": "[walk] Hall", "source": "room_walk", "walk_id": "rw_1"}
    shed = {"room": "Shed", "label": "[walk] Shed", "source": None}
    camera = {"label": "[AR walk] ar_1", "source": "ar_walk", "walk_id": "ar_1", "device_height_m": 1.3}
    imported = {"label": "[AR walk] ar_1", "device_height_m": 1.3}
    second = {"label": "[AR walk] ar_2", "device_height_m": 1.3}
    stored = [point(**values) for values in (hall, hall, shed, camera, imported, second)]
    assert home.upgrade(fabric=FABRIC, calibration=points(*stored)) == []
    query = "SELECT w.id, walk_type, r.name, w.created_ms FROM calibration_walk w LEFT JOIN room r ON r.id = w.room_id"
    assert home.rows(f"{query} ORDER BY w.id") == [
        (1, "room", "Hall", TIME_MS),
        (2, "room", "Shed", TIME_MS),
        (3, "camera", None, TIME_MS),
        (4, "camera", None, TIME_MS),
    ]
    assert column(home, "calibration_walk_id") == [1, 1, 2, 3, 3, 4]
    assert set(column(home, "creation_method")) == {"walk"}
    assert set(column(home, "stated_room_id")) == {None}
    assert home.rows("SELECT floor_id, retired_ms FROM room WHERE name = 'Shed'") == [(1, NOW)]


def test_a_walk_on_no_known_floor_has_its_room_once(home) -> None:
    home.floors = ("Ground", "Upper")
    home.upgrade(calibration=points(point(room="Attic", source="room_walk", floor_id="attic")))
    assert home.rows("SELECT floor_id, stated_room_id, calibration_walk_id FROM calibration_point") == [(None, None, 1)]
    assert home.rows("SELECT name FROM calibration_walk w JOIN room r ON r.id = w.room_id") == [("Attic",)]


# -- the senders ----------------------------------------------------------------------------------------------------------


def test_a_deleted_device_is_one_sender_and_points_with_no_device_have_two(home) -> None:
    robot = {"label": "[robot] run_1 Hall"}
    keys = [ONE, f"ble:{ONE.lower()}", f"ble:{TWO}", TWO.lower(), "made up", "", None]
    stored = [point(device_id=key) for key in keys] + [point(device_id="", **robot), point(device_id=TWO, **robot)]
    home.upgrade(devices=registry(Keys=[ONE]), calibration=points(*stored))
    assert column(home, "calibration_sender_id") == [1, 1, 2, 2, 3, 4, 4, 5, 2]
    assert home.rows("SELECT device_id FROM calibration_sender ORDER BY id") == [
        (1,),
        (None,),
        (None,),
        (None,),
        (None,),
    ]


# -- the signal strengths -------------------------------------------------------------------------------------------------

SIGNALS = (
    "SELECT feed_source_id, median_rssi_dbm, mean_rssi_dbm, rssi_standard_deviation_db, sample_count"
    " FROM calibration_point_signal_strength JOIN scanner s ON s.id = scanner_id ORDER BY feed_source_id"
)


def test_the_samples_give_the_median_the_mean_and_the_spread(home) -> None:
    samples = heard(samples=(-60, -62, -70), mean_rssi=-99, sample_count=300)
    old = {"source": OTHER, "mean_rssi": -71.5, "std_rssi": 2.5, "sample_count": 8}
    home.upgrade(calibration=points(point(scanner_readings=[samples, old, heard(samples=(-1,))])))
    assert home.rows(SIGNALS) == [(PROXY, -62, -64, pytest.approx(5.2915026), 300), (OTHER, -71.5, -71.5, 2.5, 8)]
    assert home.rows("SELECT DISTINCT created_ms FROM calibration_point_signal_strength") == [(TIME_MS,)]


def test_a_signal_with_one_sample_has_no_spread(home) -> None:
    bare = {"source": OTHER, "mean_rssi": -70, "std_rssi": -1}
    signals = [
        heard(samples=(-60,), sample_count=None, std_rssi=4),
        bare,
        heard(""),
        None,
        {"source": "x", "mean_rssi": None},
    ]
    home.upgrade(calibration=points(point(scanner_readings=signals)))
    assert home.rows(SIGNALS) == [(PROXY, -60, -60, 0, 1), (OTHER, -70, -70, 0, 1)]


def test_a_scanner_that_only_a_point_names_is_retired(home) -> None:
    home.facts["scanners"] = ({"source": OTHER, "device_id": "device_1", "area_id": None},)
    signals = [heard(), heard(OTHER), heard("espresense_hall")]
    home.upgrade(calibration=points(point(scanner_readings=signals)))
    columns = "feed_source_id, home_assistant_device_id, retired_ms"
    assert home.rows(f"SELECT {columns} FROM scanner ORDER BY feed_source_id") == [
        (PROXY, None, NOW),
        (OTHER, "device_1", None),
        ("hall", None, None),
    ]


def test_a_scanner_with_an_offset_stays_in_the_house(home) -> None:
    home.upgrade({"scanner_offsets": {PROXY: 2}}, calibration=points(point()))
    assert home.rows("SELECT feed_source_id, retired_ms FROM scanner") == [(PROXY, None)]


def test_a_deleted_calibration_of_a_scanner_keeps_its_time(home) -> None:
    cleared = {PROXY: TIME, "gone": TIME}
    home.upgrade({"scanner_offsets": {PROXY: 2, OTHER: 2}}, calibration=points(cleared=cleared))
    assert home.rows("SELECT feed_source_id, calibration_start_ms FROM scanner ORDER BY feed_source_id") == [
        (PROXY, TIME_MS),
        (OTHER, None),
    ]


# -- the radio model ------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "model"),
    [("lines", "lines"), ("visits_robot", "visits_vacuum"), ("pins", "stationary_beacons"), ("default", "default")],
)
def test_the_type_of_the_radio_model_stays_and_its_test_runs_again(home, kind, model) -> None:
    home.upgrade(calibration=points(radio={"kind": kind, "why": "better", "made": 1_700_000_000, "since": 5}))
    columns = "radio_model_type, test_outcome, input_sha256, locations_changed_since_ms, test_spot_count, created_ms"
    assert home.rows(f"SELECT {columns} FROM calibration_radio_model") == [
        (model, "too_few_spots", "0" * 64, NOW, 0, 1_700_000_000_000)
    ]


@pytest.mark.parametrize("radio", [{}, {"kind": "made up"}, None])
def test_a_home_with_no_known_type_gets_no_row(home, radio) -> None:
    home.upgrade(calibration=points(radio=radio))
    assert home.rows("SELECT id FROM calibration_radio_model") == []
