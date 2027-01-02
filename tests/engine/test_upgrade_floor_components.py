# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the walls, the doors and the windows are upgraded (upgrade_floor_components.py), with made-up store files."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from padspan_engine import upgrade
from padspan_engine.storage.connection import connect
from padspan_engine.upgrade_run import Facts, word_lists
from test_upgrade import store

NOW = 1_800_000_000_000
# Two rooms side by side, seen from above with the y going down: the kitchen is on the left.
KITCHEN = [[0, 0], [4, 0], [4, 3], [0, 3]]
HALL = [[4, 0], [8, 0], [8, 3], [4, 3]]
DOOR = {"kind": "door", "floor_id": "ground", "a_m": [4, 1], "b_m": [4, 2], "head_m": 2, "hinge": "left", "swing": "in"}


class Home:
    """A made-up home with one floor and two rooms, and the parts that a test adds."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.data = folder / "padspan_ha"
        self.rooms: dict[str, Any] = {"Kitchen": KITCHEN, "Hall": HALL}
        self.values: dict[str, Any] = {}
        self.floors = ["ground"]
        self.classes: dict[str, str] = {}

    def upgrade(self, *walls: dict[str, Any], openings: dict[str, Any] | None = None) -> list[tuple]:
        """Runs the upgrade. Gives the notes: the type, the key, the old and the new value."""
        rooms = {name: {"type": "poly", "points_m": points} for name, points in self.rooms.items()}
        store(self.folder, "model", {"room_meta": self.values})
        store(self.folder, "fabric", {"floors": {"ground": {"rooms": rooms}}, "rf_barriers_m": list(walls)})
        store(self.folder, "house3d", {"schema": 1, "openings": openings or {}})
        facts = Facts(
            tuple({"floor_id": key, "name": key, "level": level} for level, key in enumerate(self.floors)),
            tuple({"area_id": name.lower(), "name": name, "floor_id": "ground"} for name in self.rooms),
            self.classes,
        )
        notes = upgrade.run_upgrade(self.folder, self.data, NOW, facts=facts)
        return [
            (note.note_type, note.key, note.old_value, note.new_value)
            for note in notes.found
            if note.store != "padspan_ha.settings"
        ]

    def rows(self, query: str) -> list[tuple]:
        with closing(connect(self.data / "padspan.db", read_only=True)) as db:
            return db.execute(query).fetchall()

    def parts(self, columns: str) -> list[tuple]:
        return self.rows(f"SELECT {columns} FROM floor_component ORDER BY id")

    def line(self, component: int = 1) -> list[tuple]:
        return self.rows(
            f"SELECT x_m, y_m FROM floor_component_point WHERE floor_component_id = {component} ORDER BY line_position"
        )


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def wall(points: Any = ((1, 1), (2, 1)), **more: Any) -> dict[str, Any]:
    return {
        "id": "bar_1",
        "name": "Wall 1",
        "material": "custom",
        "attenuation_dbm": 6,
        "floor_id": "ground",
        "points_m": [list(point) for point in points],
        "invert_state": False,
    } | more


# -- the walls ------------------------------------------------------------------------------------------------------------


def test_a_wall_keeps_its_line_its_name_and_its_material(home) -> None:
    notes = home.upgrade(wall(((1, 1), (2, 1), (2, 1), (2, 2)), name="Chimney", material="brick", attenuation_dbm=4))
    assert notes == []
    assert home.parts(
        "name, floor_id, floor_component_type, creation_method, material, attenuation_db, bottom_z_m, top_z_m"
    ) == [("Chimney", 1, "built_wall", "drawn", "brick", None, None, None)]
    assert home.line() == [(1, 1), (2, 1), (2, 2)]


@pytest.mark.parametrize(
    ("material", "loss", "stored"),
    [
        ("brick", 4, ("brick", None)),
        ("brick", 9, ("brick", 9)),
        ("concrete", 8, ("concrete", None)),
        ("metal", 12, ("metal", None)),
        ("wood", 6, ("wood", None)),
        ("custom", 6, (None, None)),
        ("custom", 3, (None, 3)),
        ("", None, (None, None)),
    ],
)
def test_a_wall_has_a_loss_only_when_a_person_typed_one(home, material, loss, stored) -> None:
    assert home.upgrade(wall(material=material, attenuation_dbm=loss)) == []
    assert home.parts("material, attenuation_db") == [stored]


@pytest.mark.parametrize(("loss", "stored"), [(45, 30), (-2, 0)])
def test_a_loss_outside_its_range_becomes_the_nearest_one(home, loss, stored) -> None:
    assert home.upgrade(wall(attenuation_dbm=loss)) == [("loss_out_of_range", "bar_1", str(loss), f"{stored}.0")]
    assert home.parts("attenuation_db") == [(stored,)]


def test_a_material_that_nobody_knows_goes_into_the_name(home) -> None:
    assert home.upgrade(wall(material="Bamboo")) == [("material_not_known", "bar_1", "bamboo", None)]
    assert home.parts("name, material") == [("Wall 1 (bamboo)", None)]


def test_a_wall_that_has_no_place_is_in_the_report(home) -> None:
    home.floors = ["ground", "upstairs"]
    notes = home.upgrade(
        wall(id="one", floor_id="cellar"), wall(id="two", points_m=[[1, 1]]), wall(id="three", points_m=[[1, 1], [2]])
    )
    assert notes == [
        ("wall_on_no_floor", "one", "cellar", None),
        ("wall_line_not_readable", "two", None, None),
        ("wall_line_not_readable", "three", None, None),
    ]
    assert home.parts("id") == []


def test_in_a_home_with_one_floor_each_wall_is_on_it(home) -> None:
    assert home.upgrade(wall(floor_id="main")) == []
    assert home.parts("floor_id") == [(1,)]


# -- the walls that Enclose made ------------------------------------------------------------------------------------------


def enclosed(name: str, corners: list[list[float]], **more: Any) -> list[dict[str, Any]]:
    """One wall for each side, as Enclose made them. Its numbers differ a little from the outline's."""
    ends = zip(corners, [*corners[1:], corners[0]], strict=True)
    return [
        wall(
            ((x0 + 0.01, y0), (x1, y1 - 0.01)),
            id=f"{name} {number}",
            name=f"{name} wall {number}",
            attenuation_dbm=3,
            **more,
        )
        for number, ((x0, y0), (x1, y1)) in enumerate(ends, 1)
    ]


def test_the_walls_of_an_enclosed_room_become_the_rooms_loss(home) -> None:
    sides = enclosed("Kitchen", KITCHEN)
    sides[1]["points_m"].reverse()
    assert home.upgrade(wall(attenuation_dbm=3), *sides) == []
    assert home.rows("SELECT name, wall_attenuation_db FROM room ORDER BY id") == [("Kitchen", 3), ("Hall", None)]
    assert home.parts("name") == [("Wall 1",)]


def test_two_enclosed_rooms_each_take_their_own_wall_at_the_shared_side(home) -> None:
    assert home.upgrade(*enclosed("Hall", HALL), *enclosed("Kitchen", KITCHEN)) == []
    assert home.rows("SELECT wall_attenuation_db FROM room") == [(3,), (3,)]
    assert home.parts("id") == []


def test_an_enclosed_room_leaves_the_wall_of_another_room_at_its_side(home) -> None:
    home.upgrade(enclosed("Hall", HALL)[3], *enclosed("Kitchen", KITCHEN))
    assert home.parts("name") == [("Hall wall 4",)]


@pytest.mark.parametrize(
    "change", [{"attenuation_dbm": 4}, {"material": "brick"}, {"linked_entity_id": "binary_sensor.door"}]
)
def test_a_room_with_one_other_wall_was_not_enclosed(home, change) -> None:
    sides = enclosed("Kitchen", KITCHEN)
    home.upgrade(*sides[:3], sides[3] | change)
    assert home.rows("SELECT wall_attenuation_db FROM room") == [(None,), (None,)]
    assert len(home.parts("id")) == 4


# -- what a wall on the map is --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("old", "sensor_class", "component_type"),
    [
        ({"name": "Door to the yard"}, None, "door"),
        ({"name": "Gate"}, None, "door"),
        ({"name": "Doorbell wall"}, None, "built_wall"),
        ({"name": "Big Windows"}, None, "window"),
        ({"material": "glass"}, None, "window"),
        ({"material": "open"}, None, "open_edge"),
        ({"linked_entity_id": "binary_sensor.a"}, None, "door"),
        ({"linked_entity_id": "binary_sensor.a"}, "window", "window"),
        ({"linked_entity_id": "binary_sensor.a", "name": "Window"}, "garage_door", "door"),
        ({"linked_entity_id": "binary_sensor.a", "name": "Window"}, "opening", "door"),
        ({"linked_entity_id": "binary_sensor.a", "name": "Window"}, None, "window"),
        ({"linked_entity_id": "lock.a", "name": "Window"}, None, "door"),
        ({"linked_entity_id": "binary_sensor.a", "material": "open"}, None, "door"),
        ({"linked_opener_entity_id": "cover.a"}, None, "door"),
    ],
)
def test_a_wall_becomes_what_the_old_version_showed(home, old, sensor_class, component_type) -> None:
    home.classes = {"binary_sensor.a": sensor_class} if sensor_class else {}
    home.upgrade(wall(**old))
    assert home.parts("floor_component_type") == [(component_type,)]


def test_an_opening_keeps_a_loss_that_no_material_says(home) -> None:
    """Without a loss and a material, an opening counts as the wall around it."""
    home.upgrade(wall(name="Door"), wall(name="Door", material="metal", attenuation_dbm=12))
    assert home.parts("material, attenuation_db") == [(None, 6), ("metal", None)]


def test_an_open_edge_has_no_loss_and_keeps_its_railing(home) -> None:
    edge = {"material": "open", "attenuation_dbm": 6}
    home.upgrade(wall(**edge, rail="glass"), wall(**edge, rail="none"), wall(**edge), wall(rail="glass"))
    assert home.parts("material, attenuation_db, railing_type, top_z_m") == [
        (None, None, "glass", None),
        (None, None, "none", None),
        (None, None, None, None),
        (None, None, None, None),
    ]


def test_an_opening_with_a_corner_becomes_one_for_each_part(home) -> None:
    notes = home.upgrade(wall(((1, 1), (2, 1), (2, 2)), material="open", name="Gallery"))
    assert notes == [("opening_in_parts", "bar_1", None, "2")]
    assert home.parts("name, floor_component_type") == [("Gallery", "open_edge"), ("Gallery", "open_edge")]
    assert [home.line(1), home.line(2)] == [[(1, 1), (2, 1)], [(2, 1), (2, 2)]]


# -- the entities ---------------------------------------------------------------------------------------------------------


def test_a_door_has_its_entities_by_their_job(home) -> None:
    linked = {
        "linked_entity_id": "binary_sensor.door",
        "linked_opener_entity_id": "cover.door",
        "linked_lock_entity_id": "lock.door",
        "invert_state": True,
    }
    assert home.upgrade(wall(**linked), wall(**linked)) == []
    assert home.rows(
        "SELECT floor_component_id, component_job, home_assistant_entity_id, state_inverted"
        " FROM floor_component_entity JOIN entity e ON e.id = entity_id ORDER BY 1, 2"
    ) == [
        (number, job, entity, inverted)
        for number in (1, 2)
        for job, entity, inverted in (
            ("lock", "lock.door", 0),
            ("opener", "cover.door", 0),
            ("state", "binary_sensor.door", 1),
        )
    ]
    assert home.rows("SELECT count(*) FROM entity") == [(3,)]


def test_a_lock_in_the_place_of_a_sensor_has_the_job_of_a_lock(home) -> None:
    home.upgrade(wall(linked_entity_id="lock.door", invert_state=True))
    assert home.rows("SELECT component_job, state_inverted FROM floor_component_entity") == [("lock", 0)]


def test_a_door_has_one_lock_and_the_report_names_the_other(home) -> None:
    linked = {"linked_entity_id": "lock.one", "linked_lock_entity_id": "lock.two"}
    assert home.upgrade(wall(**linked)) == [("second_lock", "bar_1", "lock.one", "lock.two")]
    assert home.rows("SELECT home_assistant_entity_id FROM entity") == [("lock.two",)]


def test_a_text_that_is_no_entity_id_is_in_the_report(home) -> None:
    assert home.upgrade(wall(linked_entity_id="Front door")) == [
        ("entity_id_not_readable", "bar_1", "Front door", None)
    ]
    assert home.rows("SELECT count(*) FROM entity") == [(0,)]


# -- the heights ----------------------------------------------------------------------------------------------------------


def test_an_opening_has_its_heights_or_the_usual_ones(home) -> None:
    home.upgrade(
        wall(id="a", name="Window"),
        wall(id="b", name="Window"),
        wall(id="c", name="Window"),
        wall(id="d", name="Door"),
        wall(id="e", name="Window"),
        openings={
            "e": {"head_m": 0.5},
            "a": {"sill_m": 0.4, "head_m": 1.9},
            "b": {"sill_m": 2.5},
            "d": {"head_m": 2.4},
        },
    )
    assert home.parts("bottom_z_m, bottom_z_is_provisional, top_z_m, top_z_is_provisional") == [
        (0.4, 0, 1.9, 0),
        (2.5, 0, 2.6, 1),
        (0.9, 1, 2.1, 1),
        (None, 0, 2.4, 0),
        (0.25, 1, 0.5, 0),
    ]


@pytest.mark.parametrize(
    ("raised", "top"),
    [({"Kitchen": 0.5}, 2.03), ({"Kitchen": 0.5, "Hall": 0.5}, 2.53), ({"Hall": -0.4, "Kitchen": -0.4}, 1.63)],
)
def test_the_heights_count_from_the_surface_where_the_opening_is(home, raised, top) -> None:
    home.values = {name: {"floor_id": "ground", "floor_raise_m": raise_m} for name, raise_m in raised.items()}
    home.upgrade(wall(((4, 1), (4, 2)), name="Door"))
    assert home.parts("round(top_z_m, 3)") == [(top,)]


def test_a_door_from_a_raised_room_to_a_deck_is_on_the_raised_surface(home) -> None:
    home.values = {"Kitchen": {"floor_id": "ground", "floor_raise_m": 0.5}, "Hall": {"space": "open"}}
    home.upgrade(wall(((4, 1), (4, 2)), name="Door"))
    assert home.parts("round(top_z_m, 3)") == [(2.53,)]


def test_a_door_from_a_raised_room_to_the_outside_is_on_the_raised_surface(home) -> None:
    home.values = {"Kitchen": {"floor_id": "ground", "floor_raise_m": 0.5}}
    home.upgrade(wall(((0, 2), (0, 1)), name="Door"))
    assert home.parts("round(top_z_m, 3)") == [(2.53,)]


# -- the openings in the 3D house -----------------------------------------------------------------------------------------


def test_an_opening_that_only_the_3d_house_has_gets_no_loss(home) -> None:
    window = {"kind": "window", "floor_id": "ground", "a_m": [0, 1], "b_m": [0, 2], "sill_m": 1, "head_m": 2}
    doorway = {"kind": "doorway", "floor_id": "ground", "a_m": [1, 0], "b_m": [2, 0], "head_m": 2.2}
    notes = home.upgrade(
        openings={
            "win_00000001": window,
            "door_00000001": DOOR,
            "doorway_00000001": doorway,
            "doorway_00000002": doorway | {"head_m": 10},
        }
    )
    assert notes == []
    assert home.parts(
        "floor_component_type, name, material, attenuation_db, bottom_z_m, top_z_m, top_z_is_provisional, railing_type"
    ) == [
        ("door", None, None, None, None, 2, 0, None),
        ("doorway", None, None, None, None, 2.2, 0, None),
        ("open_edge", None, None, None, None, None, 0, "none"),
        ("window", None, None, None, 1, 2, 0, None),
    ]


def test_a_door_keeps_the_facts_that_only_a_door_has(home) -> None:
    style = {
        "type": "barn",
        "slide": "both",
        "face": "out",
        "panels": 2,
        "glass": True,
        "color": "#123456",
        "shown": "shut",
        "link": "cover.barn",
    }
    home.upgrade(wall(name="Door"), openings={"door_00000001": DOOR | style})
    assert home.rows(
        "SELECT floor_component_id, door_type, hinge_side, swing_direction, slide_direction, facing_direction, panel_count, glazed, color,"
        " shown_state FROM floor_component_door"
    ) == [(2, "barn", "left", "in", "both", "out", 2, 1, "#123456", "closed")]
    assert home.rows("SELECT floor_component_id, component_job, state_inverted FROM floor_component_entity") == [
        (2, "state", 0)
    ]


def test_a_door_in_both_stores_becomes_one(home) -> None:
    on_the_map = wall(((4, 1), (4, 2)), name="Hall door", linked_entity_id="binary_sensor.door")
    notes = home.upgrade(on_the_map, openings={"door_00000001": DOOR | {"type": "pocket", "link": "cover.door"}})
    assert notes == [("entity_from_the_map", "bar_1", "cover.door", "binary_sensor.door")]
    assert home.parts("name, attenuation_db, top_z_m") == [("Hall door", 6, 2)]
    assert home.rows("SELECT door_type FROM floor_component_door") == [("pocket",)]


def test_a_door_in_both_stores_has_the_place_from_the_map(home) -> None:
    on_the_map = wall(((4.2, 1.1), (4.2, 2.1)), name="Door")
    assert home.upgrade(on_the_map, openings={"door_00000001": DOOR}) == [
        ("place_from_the_map", "door_00000001", None, None)
    ]
    assert sorted(home.line()) == [(4.2, 1.1), (4.2, 2.1)]


def test_the_facts_that_a_door_of_the_map_has_count_first(home) -> None:
    on_the_map = wall(((4, 1), (4, 2)), name="Door")
    home.upgrade(on_the_map, openings={"bar_1": {"hinge": "right"}, "door_00000001": DOOR})
    assert home.rows("SELECT hinge_side, swing_direction FROM floor_component_door") == [("right", "in")]


@pytest.mark.parametrize(
    ("points", "name"),
    [
        (((4, 1), (4.4, 1.9)), "Door"),
        (((4.5, 1), (4.5, 2)), "Door"),
        (((4, 1.6), (4, 2.6)), "Door"),
        (((3.5, 1.5), (4.5, 1.5)), "Door"),
        (((4, 1), (4, 2)), "Window"),
    ],
)
def test_two_openings_at_other_places_or_of_other_types_stay_two(home, points, name) -> None:
    home.upgrade(wall(points, name=name), openings={"door_00000001": DOOR})
    assert len(home.parts("id")) == 2


def test_two_doors_of_the_3d_house_in_one_door_of_the_map_stay_two(home) -> None:
    home.upgrade(wall(((4, 1), (4, 2)), name="Door"), openings={"door_00000001": DOOR, "door_00000002": DOOR})
    assert len(home.parts("id")) == 2


def test_facts_of_the_3d_house_with_no_opening_are_in_the_report(home) -> None:
    home.floors = ["ground", "upstairs"]
    notes = home.upgrade(
        wall(id="plain"),
        openings={
            "gone": {"hinge": "left"},
            "plain": {"hinge": "left"},
            "door_00000001": DOOR | {"floor_id": "cellar"},
            "door_00000002": DOOR | {"b_m": None},
        },
    )
    assert notes == [
        ("opening_is_now_a_wall", "plain", None, None),
        ("opening_on_no_floor", "door_00000001", "cellar", None),
        ("opening_line_not_readable", "door_00000002", "ground", None),
        ("opening_of_a_deleted_wall", "gone", None, None),
    ]
    assert home.parts("floor_component_type") == [("built_wall",)]


# -- the side of a door that is `in` --------------------------------------------------------------------------------------


def test_a_door_between_two_rooms_looks_as_before(home) -> None:
    """The kitchen is the first room, so `in` was its side. The line goes so that the kitchen is on its right."""
    home.upgrade(openings={"door_00000001": DOOR})
    assert home.line() == [(4, 1), (4, 2)]


def test_a_door_line_turns_around_when_the_first_room_was_on_its_left(home) -> None:
    home.rooms = {"Hall": HALL, "Kitchen": KITCHEN}
    home.upgrade(openings={"door_00000001": DOOR})
    assert home.line() == [(4, 2), (4, 1)]


@pytest.mark.parametrize("outdoors", ["Hall", "Kitchen"])
def test_a_door_to_an_outdoor_room_keeps_its_line(home, outdoors) -> None:
    home.rooms = {"Hall": HALL, "Kitchen": KITCHEN}
    home.values = {outdoors: {"floor_id": "ground", "space": "open"}}
    home.upgrade(openings={"door_00000001": DOOR})
    assert home.line() == [(4, 1), (4, 2)]


def test_a_fact_of_a_door_that_no_list_knows_is_in_the_report(home) -> None:
    wrong = {"type": "magic", "swing": 5, "glass": "yes", "color": "red", "panels": 9, "sill_m": "low", "head_m": 900}
    notes = home.upgrade(openings={"door_00000001": DOOR | wrong})
    assert notes == [
        ("word_not_known", "door_00000001", "magic", None),
        ("word_not_known", "door_00000001", "5", None),
    ]
    columns = "door_type, hinge_side, swing_direction, glazed, color, panel_count"
    assert home.rows(f"SELECT {columns} FROM floor_component_door") == [(None, "left", None, None, None, 4)]
    assert home.parts("top_z_m") == [(100,)]


def test_the_word_lists_are_the_ones_of_the_schema() -> None:
    lists = word_lists()
    assert lists["floor_component_door_hinge_side"] == {"left", "right"}
    assert "hinged" in lists["floor_component_door_door_type"]


@pytest.mark.parametrize(
    ("heights", "bottom", "top"),
    [
        ({"sill_m": 1, "head_m": 2}, 1, 2),
        ({"sill_m": 1, "head_m": 0.5}, 1, 2.1),
        ({"sill_m": 1, "head_m": -2}, 1, 2.1),
        ({"sill_m": 3}, 3, 3.1),
        ({"sill_m": 1e6, "head_m": 1e6}, 99.9, 100),
    ],
)
def test_the_top_of_a_window_is_above_its_bottom(home, heights, bottom, top) -> None:
    home.upgrade(openings={"win_00000001": DOOR | {"kind": "window"} | {"head_m": None, "sill_m": None} | heights})
    assert home.parts("bottom_z_m, top_z_m") == [(pytest.approx(bottom), pytest.approx(top))]
