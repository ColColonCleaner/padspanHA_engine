# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the floors, the rooms and their outlines are upgraded (upgrade_house.py), with made-up store files."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from padspan_engine import upgrade, upgrade_house
from padspan_engine.storage.connection import connect
from padspan_engine.upgrade_run import Facts
from test_upgrade import store

NOW = 1_800_000_000_000
SQUARE = [[0, 0], [4, 0], [4, 3], [0, 3]]


class Home:
    """A made-up home: its stores, and what Home Assistant says about its floors and areas."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.data = folder / "padspan_ha"
        self.floors: list[dict[str, Any]] = []
        self.areas: list[dict[str, Any]] = []

    def floor(self, key: str, level: int | None, name: str | None = None) -> None:
        self.floors.append({"floor_id": key, "name": name or key.title(), "level": level})

    def area(self, name: str, floor: str | None = None) -> None:
        self.areas.append({"area_id": name.lower(), "name": name, "floor_id": floor})

    def upgrade(
        self, *, model: dict[str, Any] | None = None, finishes: dict[str, Any] | None = None, **drawings: dict[str, Any]
    ) -> list[tuple]:
        """Runs the upgrade with these drawings by floor. Gives the notes: the type, the key, the old and the new value."""
        store(self.folder, "model", model or {})
        store(self.folder, "fabric", {"floors": {floor: {"rooms": rooms} for floor, rooms in drawings.items()}})
        store(self.folder, "house3d", {"schema": 1, **(finishes or {})})
        notes = upgrade.run_upgrade(self.folder, self.data, NOW, facts=Facts(tuple(self.floors), tuple(self.areas)))
        return [
            (note.note_type, note.key, note.old_value, note.new_value)
            for note in notes.found
            if note.store != "padspan_ha.settings"
        ]

    def rows(self, query: str) -> list[tuple]:
        with closing(connect(self.data / "padspan.db", read_only=True)) as db:
            return db.execute(query).fetchall()


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def drawing(points: Any = SQUARE, **more: Any) -> dict[str, Any]:
    return {"type": "poly", "points_m": points, **more}


# -- the floors -----------------------------------------------------------------------------------------------------------


def test_each_floor_gets_its_level_its_height_and_its_surface(home) -> None:
    home.floor("upstairs", 1)
    home.floor("basement", -1)
    home.floor("ground", 0, "Ground floor")
    notes = home.upgrade(
        model={
            "floors": [
                {"id": "basement", "name": "Old name", "floor_to_floor_m": 2.5},
                {"id": "ground", "level": 7, "floor_to_floor_m": 3.1},
                {"id": "main", "name": "Main Floor"},
            ]
        }
    )
    assert notes == []
    found = home.rows(
        "SELECT name, home_assistant_floor_id, level, placed_z_m, placed_z_is_provisional, height_m, height_is_provisional FROM floor ORDER BY level"
    )
    # The old version's first floor `main` has nothing on it, and Home Assistant does not know it. So it gets no row.
    assert found == [
        ("Basement", "basement", -1, 0, 1, 2.5, 0),
        ("Ground floor", "ground", 0, 2.5, 1, 3.1, 0),
        ("Upstairs", "upstairs", 1, 5.6, 1, 2.8, 1),
    ]
    assert home.rows("SELECT name FROM floor WHERE line_up_is_provisional = 0") == [("Basement",)]


def test_a_measured_surface_counts_and_moves_the_floors_above_it(home) -> None:
    for level, key in enumerate(("ground", "upstairs", "attic")):
        home.floor(key, level)
    home.upgrade(model={"floors": [{"id": "upstairs", "base_elevation_m": 3.5, "floor_to_floor_m": 2.4}]})
    assert home.rows("SELECT placed_z_m, placed_z_is_provisional FROM floor ORDER BY level") == [
        (0, 1),
        (3.5, 0),
        (5.9, 1),
    ]


def test_a_stored_surface_below_a_lower_floor_does_not_count(home) -> None:
    for level, key in enumerate(("ground", "garden", "upstairs")):
        home.floor(key, level // 2 if key != "garden" else 0)
    floors = [{"id": "ground", "base_elevation_m": 1}, {"id": "garden", "base_elevation_m": 0.5}]
    notes = home.upgrade(model={"floors": [*floors, {"id": "upstairs", "base_elevation_m": 0.9}]})
    # Two floors of one level can have any surface. A higher level is always above all floors of a lower one.
    assert home.rows("SELECT name, placed_z_m, placed_z_is_provisional FROM floor ORDER BY id") == [
        ("Ground", 1, 0),
        ("Garden", 0.5, 0),
        ("Upstairs", 3.8, 1),
    ]
    assert notes == [("surface_below_a_lower_floor", "upstairs", "0.9", "3.8")]


def test_a_stored_floor_with_nothing_on_it_is_in_the_report(home) -> None:
    home.floor("ground", 0)
    notes = home.upgrade(model={"floors": [{"id": "main", "name": "Main Floor"}, {"id": "loft", "name": "Loft"}]})
    assert home.rows("SELECT name FROM floor") == [("Ground",)]
    assert notes == [("floor_with_nothing_on_it", "loft", None, None)]


def test_two_floors_with_one_level_share_their_surface(home) -> None:
    home.floor("ground", 0)
    home.floor("garden", 0)
    home.floor("upstairs", 1)
    home.upgrade()
    assert sorted(home.rows("SELECT name, placed_z_m FROM floor")) == [("Garden", 0), ("Ground", 0), ("Upstairs", 2.8)]


def test_a_stored_level_counts_when_home_assistant_does_not_give_every_floor_one(home) -> None:
    home.floor("one", 4)
    home.floor("two", None)
    home.floor("cellar", None)
    home.floor("zeta", None)
    home.floor("beta", None)
    notes = home.upgrade(model={"floors": [{"id": "one", "level": 2}, {"id": "two", "level": 1}]})
    # The word `cellar` has a usual level. The two other ones come above all others, in the order of their names.
    assert home.rows("SELECT name, level FROM floor ORDER BY level") == [
        ("Cellar", -1),
        ("Two", 1),
        ("One", 2),
        ("Beta", 3),
        ("Zeta", 4),
    ]
    assert notes == [("floor_level_guessed", "beta", None, "3"), ("floor_level_guessed", "zeta", None, "4")]


def test_a_floor_that_only_a_room_names_gets_a_row_with_no_floor_of_home_assistant(home) -> None:
    home.floor("ground", 0)
    home.area("Kitchen", "ground")
    home.area("Deck")
    home.upgrade(model={"floors": [{"id": "ground"}]}, __outside__={"Deck": drawing()})
    assert home.rows("SELECT name, home_assistant_floor_id, level FROM floor ORDER BY name") == [
        ("Ground", "ground", 0),
        ("Outside", None, 0),
    ]


def test_the_old_versions_first_floor_alone_says_nothing_about_a_room(home) -> None:
    home.floor("ground", 0)
    home.floor("upstairs", 1)
    home.area("Kitchen")
    home.upgrade(model={"floors": [{"id": "main"}], "room_meta": {"Kitchen": {"floor_id": "main"}}})
    assert home.rows("SELECT name FROM floor ORDER BY name") == [("Ground",), ("Upstairs",)]
    assert home.rows("SELECT floor_id FROM room") == [(None,)]


def test_the_old_first_floor_says_nothing_even_when_another_room_is_drawn_on_it(home) -> None:
    home.floor("ground", 0)
    home.area("Kitchen")
    home.area("Hall")
    home.upgrade(model={"room_meta": {"Kitchen": {"floor_id": "main"}}}, main={"Hall": drawing()})
    assert home.rows("SELECT r.name, f.name FROM room r LEFT JOIN floor f ON f.id = r.floor_id ORDER BY 1") == [
        ("Hall", "main"),
        ("Kitchen", None),
    ]


def test_without_home_assistants_floors_the_stored_floor_of_a_room_counts(home) -> None:
    home.area("Kitchen")
    home.area("Bath")
    floors = [{"id": "main", "name": "Main"}, {"id": "up", "name": "Up", "level": 1}]
    rooms = {"Kitchen": {"floor_id": "main"}, "Bath": {"floor_id": "up"}}
    home.upgrade(model={"floors": floors, "room_meta": rooms})
    assert home.rows("SELECT r.name, f.name FROM room r JOIN floor f ON f.id = r.floor_id ORDER BY 1") == [
        ("Bath", "Up"),
        ("Kitchen", "Main"),
    ]


def test_a_home_with_no_floor_in_home_assistant_keeps_its_own(home) -> None:
    home.area("Kitchen")
    home.upgrade(
        model={"floors": [{"id": "main", "name": "Main Floor"}], "room_meta": {"Kitchen": {"floor_id": "main"}}}
    )
    assert home.rows("SELECT f.name, r.name FROM room r JOIN floor f ON f.id = r.floor_id") == [
        ("Main Floor", "Kitchen")
    ]


# -- the rooms ------------------------------------------------------------------------------------------------------------


def test_a_room_gets_its_area_its_outline_and_its_values(home) -> None:
    home.floor("ground", 0)
    home.floor("upstairs", 1)
    home.area("Kitchen", "ground")
    home.area("Attic", None)
    values = {
        "floor_id": "ground",
        "color": "#AABBCC",
        "height_m": 4.5,
        "floor_raise_m": 0.5,
        "surface": "pavers_2ft",
        "space": "covered",
    }
    points = [[0.1, 0.2], [4.123, 0], [4, 3]]
    notes = home.upgrade(
        model={"room_meta": {"Kitchen": values}},
        ground={"Kitchen": drawing(points, committed_at="2026-01-02T03:04:05+00:00")},
    )
    assert notes == []
    assert home.rows(
        "SELECT r.name, f.name, home_assistant_area_id, outline_creation_method, outline_shape, bottom_z_m, top_z_m, enclosure_type, color,"
        " floor_material, r.created_ms, r.retired_ms FROM room r LEFT JOIN floor f ON f.id = r.floor_id ORDER BY r.name"
    ) == [
        # Two floors exist, so nothing says where this room is until a person draws it.
        ("Attic", None, "attic", None, None, None, None, None, None, None, NOW, None),
        (
            "Kitchen",
            "Ground",
            "kitchen",
            "drawn",
            "polygon",
            0.5,
            5.0,
            "covered",
            "#aabbcc",
            "pavers_2ft",
            1767323045000,
            None,
        ),
    ]
    assert home.rows("SELECT outline_position, x_m, y_m FROM room_corner ORDER BY 1") == [
        (0, 0.1, 0.2),
        (1, 4.123, 0),
        (2, 4, 3),
    ]


def test_a_round_room_has_its_center_and_a_point_to_the_right(home) -> None:
    home.floor("ground", 0)
    home.area("Tower")
    home.upgrade(
        ground={"Tower": {"type": "circle", "cx_m": 2, "cy_m": 3, "r_m": 1.5, "committed_by": "external_import"}}
    )
    assert home.rows("SELECT outline_shape, outline_creation_method FROM room") == [("circle", "import")]
    assert home.rows("SELECT outline_position, x_m, y_m FROM room_corner ORDER BY 1") == [(0, 2, 3), (1, 3.5, 3)]


def test_an_area_with_no_floor_is_on_the_only_floor(home) -> None:
    home.floor("ground", 0)
    home.area("Kitchen")
    home.upgrade()
    assert home.rows("SELECT f.name FROM room r JOIN floor f ON f.id = r.floor_id") == [("Ground",)]


def test_a_name_that_no_area_has_becomes_a_retired_room(home) -> None:
    home.floor("ground", 0)
    home.area("Kitchen", "ground")
    model = {"room_meta": {"Old kitchen": {"floor_id": "ground"}}}
    notes = home.upgrade(model=model, ground={"Drawn room": drawing()})
    assert home.rows("SELECT name, retired_ms, outline_shape FROM room ORDER BY name") == [
        ("Drawn room", NOW, "polygon"),
        ("Kitchen", None, None),
        ("Old kitchen", NOW, None),
    ]
    assert notes == [("room_has_no_area", "Drawn room", None, None), ("room_has_no_area", "Old kitchen", None, None)]


def test_a_home_that_uses_no_areas_keeps_its_rooms_in_use(home) -> None:
    model = {
        "fabric_sync_mode": "manual",
        "floors": [{"id": "main", "name": "Main"}],
        "room_meta": {"Kitchen": {"floor_id": "main"}},
    }
    assert home.upgrade(model=model) == []
    assert home.rows("SELECT name, home_assistant_area_id, retired_ms FROM room") == [("Kitchen", None, None)]


def test_a_room_with_two_drawings_keeps_one_and_the_report_names_the_other(home) -> None:
    for level, key in enumerate(("ground", "upstairs")):
        home.floor(key, level)
    home.area("Hall", "upstairs")
    home.area("Stairs")
    notes = home.upgrade(
        ground={"Hall": drawing(revision=9), "Stairs": drawing(revision=1)},
        upstairs={"Hall": drawing(revision=1), "Stairs": drawing(revision=2)},
    )
    # Home Assistant decides for the hall, and the newer drawing for the stairs.
    assert home.rows("SELECT r.name, f.name FROM room r JOIN floor f ON f.id = r.floor_id ORDER BY 1") == [
        ("Hall", "Upstairs"),
        ("Stairs", "Upstairs"),
    ]
    assert notes == [
        ("outline_on_another_floor", "Hall", "ground", "upstairs"),
        ("outline_on_another_floor", "Stairs", "ground", "upstairs"),
    ]


def test_a_drawing_stays_on_its_floor_when_the_area_is_on_another_one(home) -> None:
    for level, key in enumerate(("ground", "upstairs")):
        home.floor(key, level)
    home.area("Hall", "upstairs")
    notes = home.upgrade(ground={"Hall": drawing()})
    assert home.rows("SELECT f.name FROM room r JOIN floor f ON f.id = r.floor_id") == [("Ground",)]
    assert notes == [("area_on_another_floor", "Hall", "ground", "upstairs")]


@pytest.mark.parametrize(
    "broken",
    [
        drawing([[0, 0], [1, 1]]),
        drawing([[0, 0], [1, 1], [2, "x"], [3, 3]]),
        drawing([[0, 0], [1, 1], [2]]),
        {"type": "circle", "cx_m": 1, "cy_m": 1, "r_m": 0},
        "no drawing",
    ],
)
def test_an_outline_that_nothing_can_read_is_in_the_report_and_the_room_stays(home, broken) -> None:
    home.floor("ground", 0)
    home.area("Kitchen", "ground")
    assert home.upgrade(ground={"Kitchen": broken}) == [("outline_not_readable", "Kitchen", None, None)]
    assert home.rows("SELECT outline_shape, (SELECT count(*) FROM room_corner) FROM room") == [(None, 0)]


def test_only_a_color_that_a_person_chose_is_kept(home) -> None:
    home.floor("ground", 0)
    for name in ("One", "Two", "Three"):
        home.area(name, "ground")
    colors = {"One": upgrade_house._computed_color("One"), "Two": "#123456", "Three": "rgb(1, 2, 3)"}
    notes = home.upgrade(
        model={"room_meta": {name: {"floor_id": "ground", "color": color} for name, color in colors.items()}}
    )
    assert home.rows("SELECT name, color FROM room ORDER BY name") == [
        ("One", None),
        ("Three", None),
        ("Two", "#123456"),
    ]
    assert notes == [("color_not_readable", "Three", "rgb(1, 2, 3)", None)]


# -- the outdoor floor ----------------------------------------------------------------------------------------------------


def test_the_old_outdoor_floor_is_home_assistants_floor_with_that_key(home) -> None:
    home.floor("ground", 0)
    home.floor("outside", 0)
    home.area("Deck")
    home.area("Shed")
    notes = home.upgrade(
        model={"room_meta": {"Shed": {"floor_id": "__outside__"}}},
        finishes={"floors": {"outside": {"outside": "#102030"}}},
        __outside__={"Deck": drawing()},
    )
    assert notes == []
    assert home.rows("SELECT home_assistant_floor_id, outside_wall_color FROM floor ORDER BY name") == [
        ("ground", None),
        ("outside", "#102030"),
    ]
    assert home.rows("SELECT r.name, f.name FROM room r JOIN floor f ON f.id = r.floor_id ORDER BY 1") == [
        ("Deck", "Outside"),
        ("Shed", "Outside"),
    ]


# -- the finishes ---------------------------------------------------------------------------------------------------------


def walls(home: Home) -> list[str | None]:
    return [color for (color,) in home.rows("SELECT wall_color FROM room_corner ORDER BY outline_position")]


def test_a_room_keeps_its_finishes(home) -> None:
    home.floor("ground", 0)
    home.area("Kitchen", "ground")
    finish = {"floor": "tile", "floor_colour": "#010203", "wall": "#040506", "walls": {"1": "#070809"}}
    notes = home.upgrade(finishes={"rooms": {"Kitchen": finish}}, ground={"Kitchen": drawing()})
    assert notes == []
    assert home.rows("SELECT floor_material, floor_color, wall_color FROM room") == [("tile", "#010203", "#040506")]
    assert walls(home) == [None, "#070809", None, None]


@pytest.mark.parametrize(
    ("points", "colored"),
    [
        # The old view turned an outline that goes the other way around.
        ([[0, 0], [0, 3], [4, 3], [4, 0]], 1),
        # It left out a corner that is almost at the place of another one.
        ([[0, 0], [0.01, 0], [4, 0], [4, 3], [0, 3]], 2),
        ([[0, 0], [4, 0], [4, 3], [0, 3]], 1),
    ],
)
def test_the_color_of_a_wall_goes_to_the_wall_that_the_old_view_showed(home, points, colored) -> None:
    home.floor("ground", 0)
    home.area("Kitchen", "ground")
    home.upgrade(finishes={"rooms": {"Kitchen": {"walls": {"1": "#aaaaaa"}}}}, ground={"Kitchen": drawing(points)})
    assert [position for position, color in enumerate(walls(home)) if color] == [colored]


@pytest.mark.parametrize(
    ("points", "count"),
    [
        # A last corner close to the first one only closes the outline.
        ([[0, 0], [4, 0], [4, 3], [0, 3], [0.05, 0.1]], 4),
        # Where the outline has right angles there, it is a step, and the step has a wall of its own.
        ([[0, 0], [4, 0], [4, 3], [-0.1, 3], [-0.1, 0]], 5),
    ],
)
def test_a_closing_corner_is_no_wall_and_a_small_step_is_one(home, points, count) -> None:
    home.floor("ground", 0)
    home.area("Kitchen", "ground")
    finish = {"walls": {str(number): "#aaaaaa" for number in range(6)}}
    notes = home.upgrade(finishes={"rooms": {"Kitchen": finish}}, ground={"Kitchen": drawing(points)})
    assert notes == [("color_of_no_wall", "Kitchen", "#aaaaaa", None)] * (6 - count)
    assert [color is not None for color in walls(home)] == [True] * count + [False] * (5 - count)


def test_a_round_wall_has_one_color(home) -> None:
    home.floor("ground", 0)
    for name in ("One", "Two"):
        home.area(name, "ground")
    whole = {str(part): "#aaaaaa" for part in range(24)}
    circle = {"type": "circle", "cx_m": 2, "cy_m": 3, "r_m": 1.5}
    notes = home.upgrade(
        finishes={"rooms": {"One": {"walls": whole}, "Two": {"wall": "#bbbbbb", "walls": {"0": "#cccccc"}}}},
        ground={"One": circle, "Two": circle},
    )
    assert home.rows("SELECT room_id, outline_position, wall_color FROM room_corner ORDER BY 1, 2") == [
        (1, 0, None),
        (1, 1, "#aaaaaa"),
        (2, 0, None),
        (2, 1, None),
    ]
    assert notes == [("colors_of_a_round_wall", "Two", '["#cccccc"]', None)]


def test_a_finish_with_no_wall_or_no_room_is_in_the_report(home) -> None:
    home.floor("ground", 0)
    for name in ("Hall", "Kitchen"):
        home.area(name, "ground")
    color = {"walls": {"7": "#aaaaaa"}}
    notes = home.upgrade(
        finishes={"rooms": {"Kitchen": color, "Hall": color, "Gone": {"floor": "wood"}}},
        ground={"Kitchen": drawing()},
    )
    assert notes == [
        ("finish_of_a_deleted_room", "Gone", None, None),
        ("color_of_no_wall", "Hall", "#aaaaaa", None),
        ("color_of_no_wall", "Kitchen", "#aaaaaa", None),
    ]


@pytest.mark.parametrize(
    ("name", "floor", "space", "shown", "other"),
    [
        ("Kitchen", "ground", None, "wood", "pavers_2ft"),
        ("Back Deck", "ground", None, "pavers_2ft", "wood"),
        ("Back Deck", "ground", "indoor", "wood", "pavers_2ft"),
        ("Kitchen", "ground", "covered", "pavers_2ft", "wood"),
        ("Kitchen", "garden", None, "pavers_2ft", "wood"),
    ],
)
def test_the_pavers_count_only_outdoors(home, name, floor, space, shown, other) -> None:
    home.floor(floor, 0)
    home.area(name, floor)
    value = {"floor_id": floor, "surface": "pavers_2ft"} | ({"space": space} if space else {})
    notes = home.upgrade(model={"room_meta": {name: value}}, finishes={"rooms": {name: {"floor": "wood"}}})
    assert home.rows("SELECT floor_material FROM room") == [(shown,)]
    assert notes == [("second_floor_material", name, other, None)]


def test_a_name_from_the_past_gets_one_retired_room(home) -> None:
    """A later part asks for the room that an old record names, twice with one name."""
    asked = []

    def _later_part(run) -> None:
        asked.extend(
            [
                run.house.room_of_the_past(run, "Former office", "ground"),
                run.house.room_of_the_past(run, "Former office"),
                run.house.room_of_the_past(run, "Kitchen"),
            ]
        )

    home.floor("ground", 0)
    home.area("Kitchen", "ground")
    parts = upgrade.LATER_PARTS
    upgrade.LATER_PARTS = (*parts, _later_part)
    try:
        home.upgrade()
    finally:
        upgrade.LATER_PARTS = parts
    assert asked[0] == asked[1]
    assert home.rows("SELECT id, name, retired_ms, floor_id FROM room ORDER BY id") == [
        (asked[2], "Kitchen", None, 1),
        (asked[0], "Former office", NOW, 1),
    ]


def test_a_finish_that_nothing_can_read_is_in_the_report(home) -> None:
    home.floor("ground", 0)
    home.area("Kitchen", "ground")
    finish = {
        "floor": "#102030",
        "floor_colour": "red",
        "wall": 5,
        "walls": {"0": "#ABCDEF", "1": "blue", "x": "#aaaaaa"},
    }
    notes = home.upgrade(
        finishes={"rooms": {"Kitchen": finish}, "floors": {"ground": {"outside": "green"}}},
        ground={"Kitchen": drawing()},
    )
    assert notes == [
        ("color_not_readable", "ground", "green", None),
        ("color_not_readable", "Kitchen", "blue", None),
        ("material_not_known", "Kitchen", "#102030", None),
        ("color_not_readable", "Kitchen", "red", None),
        ("color_not_readable", "Kitchen", "5", None),
    ]
    assert home.rows("SELECT floor_material, floor_color, wall_color FROM room") == [(None, None, None)]
    assert walls(home) == ["#abcdef", None, None, None]


@pytest.mark.parametrize(("height", "top"), [(0, None), (-2, None), (2.5, 2.5), (900, 100)])
def test_a_room_with_no_height_has_no_top(home, height, top) -> None:
    home.floor("ground", 0)
    home.area("Kitchen", "ground")
    assert home.upgrade(model={"room_meta": {"Kitchen": {"floor_id": "ground", "height_m": height}}}) == []
    assert home.rows("SELECT top_z_m FROM room") == [(top,)]


def test_a_room_above_every_height_has_no_top(home) -> None:
    home.floor("ground", 0)
    home.area("Kitchen", "ground")
    value = {"floor_id": "ground", "height_m": 2.5, "floor_raise_m": 1e6}
    assert home.upgrade(model={"room_meta": {"Kitchen": value}}) == []
    assert home.rows("SELECT bottom_z_m, top_z_m FROM room") == [(100, None)]
