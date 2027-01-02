# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the subzones and the figures of persons are upgraded (upgrade_subzones.py), with made-up store files."""

from __future__ import annotations

from typing import Any

import pytest

from test_upgrade_devices import Home


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def subzone(**more: Any) -> dict[str, Any]:
    return {
        "name": "Bed",
        "floor_id": "ground",
        "room": "Hall",
        "type": "poly",
        "points_m": [[0, 0], [2, 0], [2, 1]],
    } | more


def test_a_subzone_keeps_its_outline_and_its_rule(home) -> None:
    rule = {"enter_m": 0, "leave_m": 0.5, "dwell_s": 9, "sensor": "binary_sensor.bed"}
    desk = subzone(name="Desk", type="circle", cx_m=3, cy_m=4, r_m=1.5, enter_m=None, sensor=None)
    wide = subzone(enter_m=9, leave_m=-1, dwell_s=9999, sensor="light.bed")
    assert home.upgrade(subzones={"zones": {"sz_1": subzone(**rule), "sz_2": desk, "sz_3": wide}}) == []
    columns = (
        "floor_id, name, outline_shape, enter_margin_m, leave_margin_m, dwell_s, home_assistant_entity_id, attached_to"
    )
    query = "FROM subzone s LEFT JOIN entity e ON e.id = occupancy_sensor_id ORDER BY s.id"
    assert home.rows(f"SELECT {columns} {query}") == [
        (1, "Bed", "polygon", 0, 0.5, 9, "binary_sensor.bed", None),
        (1, "Desk", "circle", 0.1, 0.3, 5, None, None),
        (1, "Bed", "polygon", 3, 0, 600, None, None),
    ]
    assert home.rows(
        "SELECT subzone_id, outline_position, x_m, y_m FROM subzone_corner WHERE subzone_id < 3 ORDER BY id"
    ) == [
        (1, 0, 0, 0),
        (1, 1, 2, 0),
        (1, 2, 2, 1),
        (2, 0, 3, 4),
        (2, 1, 4.5, 4),
    ]


def test_a_subzone_around_a_piece_of_furniture_follows_it(home) -> None:
    recipe = {"kind": "bed", "width_m": 2, "depth_m": 2, "height_m": 0.5, "params": {}}
    piece = {"floor_id": "ground", "x_m": 1, "y_m": 1, "rotation": 0, "recipe": recipe}
    zones = {"sz_1": subzone(piece_id="fur_1"), "sz_2": subzone(piece_id="fur_gone")}
    home.upgrade(house3d={"pieces": {"fur_1": piece}}, subzones={"zones": zones})
    assert home.rows("SELECT attached_to FROM subzone ORDER BY id") == [(1,), (None,)]


def test_a_subzone_that_nothing_can_read_goes_to_the_list(home) -> None:
    home.floors = ("Ground", "Upper")
    many = [[number, number % 2] for number in range(65)]
    zones = [
        subzone(name=""),
        subzone(floor_id="gone"),
        subzone(points_m=[[0, 0], [1, 1]]),
        subzone(points_m=many),
        subzone(points_m=many[:64]),
        None,
    ]
    found = home.upgrade(subzones={"zones": {f"sz_{number}": zone for number, zone in enumerate(zones)}})
    assert found == [
        ("subzone_not_readable", "sz_0", None, None),
        ("subzone_not_readable", "sz_1", "Bed", None),
        ("subzone_not_readable", "sz_2", "Bed", None),
        ("subzone_not_readable", "sz_3", "Bed", None),
        ("subzone_not_readable", "sz_5", None, None),
    ]
    assert home.rows("SELECT count(*) FROM subzone_corner") == [(64,)]


# -- the figures ----------------------------------------------------------------------------------------------------------

COLORS = "hair_color, skin_color, eye_color, upper_clothes_color, lower_clothes_color, shoe_color"
REST = "figure_style, body_build, hair_style, upper_clothes_type, lower_clothes_type, height_m, has_beard, has_glasses, has_cap"


def test_a_figure_keeps_each_choice(home) -> None:
    names = ("hair", "skin", "eyes", "top", "bottom", "shoes")
    colors = {name: f"#AA000{number}" for number, name in enumerate(names)}
    choices = {"style": "lifelike", "build": "slim", "hair": "bun", "top": "tee", "bottom": "skirt", "height_m": 1.2}
    marks = {"beard": True, "glasses": True, "hat": True}
    figure = {"origin": "photo", "params": choices | marks | {"colors": colors}}
    assert home.upgrade(house3d={"figures": {"person.a": figure}}) == []
    assert home.rows(f"SELECT {COLORS} FROM person_figure") == [tuple(f"#aa000{number}" for number in range(6))]
    assert home.rows(f"SELECT creation_method, {REST} FROM person_figure") == [
        ("photo", "lifelike", "slim", "bun", "short_sleeves", "skirt", 1.2, 1, 1, 1)
    ]
    assert home.rows("SELECT home_assistant_entity_id FROM person p JOIN entity e ON e.id = p.entity_id") == [
        ("person.a",)
    ]


def test_a_figure_with_no_choice_has_the_old_defaults(home) -> None:
    unknown = {"params": {"hair": "made up", "height_m": 9, "colors": {"skin": "red"}}}
    figures = {
        "person.a": {"origin": "build", "params": {}},
        "person.b": unknown,
        "person.c": {"params": {"height_m": 0}},
    }
    assert home.upgrade(house3d={"figures": figures | {"light.a": {}}}) == [
        ("figure_choice_not_known", "person.b", None, "made up"),
        ("figure_of_no_person", "light.a", None, None),
    ]
    assert set(home.rows(f"SELECT {COLORS} FROM person_figure")) == {
        ("#3a2a1a", "#c8956d", "#5b3a26", "#224466", "#333333", "#2b2b2f")
    }
    assert home.rows(f"SELECT creation_method, {REST} FROM person_figure ORDER BY person_id") == [
        ("editor", "simple", "medium", "short", "long_sleeves", "trousers", height, 0, 0, 0)
        for height in (1.75, 2.1, 1)
    ]
