# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the markers, the scanners and the beacons become objects (upgrade_objects.py), with made-up store files."""

from __future__ import annotations

import math
from typing import Any

import pytest

from test_upgrade_devices import IBEACON, ONE, PHONE_KEY, THREE, TWO, Home, registry
from test_upgrade_furniture import objects, piece, recipe

CEILING_M = 2.8


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def marker(x: float | None = 1.0, y: float = 2.0, **more: Any) -> dict[str, Any]:
    """A marker as the flat map stored it, with each default."""
    look = {"color": "#fbbf24", "shape": "hex", "rotation": 0.0, "width_cm": 15.0, "height_cm": 15.0, "margin_cm": 15.0}
    return {"x_m": x, "y_m": y, "floor_id": "ground", "label": "Shown name"} | look | more


def house(rooms: dict[str, Any] | None = None, **fabric: Any) -> dict[str, Any]:
    drawn = {
        name: shape if isinstance(shape, dict) else {"type": "poly", "points_m": shape}
        for name, shape in (rooms or {}).items()
    }
    return fabric | {"floors": {"ground": {"rooms": drawn}}}


# -- the markers ----------------------------------------------------------------------------------------------------------


def test_a_marker_that_nobody_changed_has_only_its_place(home) -> None:
    assert home.upgrade(fabric=house(light_positions_m={"light.desk": marker()})) == []
    columns = "name, form_type, width_m, depth_m, placed_x_m, placed_y_m, placed_rotation_degrees, attached_to, creation_method"
    assert objects(home, columns) == [(None, None, None, None, 1, 2, 0, None, "editor")]
    assert home.rows("SELECT * FROM house_object_color") == []
    assert home.rows("SELECT home_assistant_entity_id FROM entity JOIN house_object o ON o.entity_id = entity.id") == [
        ("light.desk",)
    ]


@pytest.mark.parametrize(
    ("shape", "chosen", "kind", "form_type", "note"),
    [
        ("bar", None, None, "bar", None),
        ("hex", "hex", None, "hexagon", None),
        ("bar", "circle", None, "circle", None),
        ("bar", "auto", None, "bar", None),
        ("auto", "", None, None, None),
        ("circle", None, "pot", "pot", None),
        ("pendant", None, "pendant", "pendant", None),
        ("circle", None, "lamp", "lamp", "circle"),
        ("hex", "Made up", "9", None, None),
    ],
)
def test_the_type_of_an_object_comes_from_the_3d_house_first(home, shape, chosen, kind, form_type, note) -> None:
    notes = home.upgrade(
        {"light_shapes": {"light.desk": chosen} if chosen is not None else {}},
        fabric=house(light_positions_m={"light.desk": marker(shape=shape)}),
        house3d={"lights": {"light.desk": {"kind": kind}} if kind else {}},
    )
    assert objects(home, "form_type") == [(form_type,)]
    assert notes == ([("marker_had_another_type", "light.desk", None, note)] if note else [])


@pytest.mark.parametrize(("color", "rows"), [("#FF0000", [(0, "#ff0000")]), ("red", []), ("#FBBF24", []), (None, [])])
def test_the_color_of_a_marker_is_the_first_color(home, color, rows) -> None:
    home.upgrade(fabric=house(light_positions_m={"light.desk": marker(color=color)}))
    assert home.rows("SELECT color_position, color FROM house_object_color") == rows


@pytest.mark.parametrize(
    ("more", "width", "depth", "rotation"),
    [
        ({"width_cm": 120, "height_cm": 10}, 1.2 * math.sqrt(2 / 3), 0.1 * math.sqrt(2), 315),
        ({"width_cm": 10, "height_cm": 120}, 1.2 * math.sqrt(2), 0.1 * math.sqrt(2 / 3), 45),
        ({"width_cm": 100, "height_cm": 0}, math.sqrt(2 / 3), None, 315),
        ({"width_cm": 100, "height_cm": 0, "rotation": 90}, math.sqrt(2), None, 45),
        ({"width_cm": 29, "height_cm": 29}, None, None, 0),
        ({"width_cm": None, "rotation": 90}, None, None, 45),
    ],
)
def test_the_size_on_the_slanted_map_becomes_a_size_on_the_floor(home, more, width, depth, rotation) -> None:
    home.upgrade(fabric=house(light_positions_m={"light.desk": marker(**more)}))
    found = objects(home, "width_m, depth_m, placed_rotation_degrees")[0]
    assert [value is None for value in found] == [width is None, depth is None, False]
    assert [value or 0 for value in found] == pytest.approx([width or 0, depth or 0, rotation])


def test_a_marker_with_no_floor_goes_to_the_list(home) -> None:
    home.floors = ("Ground", "Upper")
    lights = {"light.a": marker(floor_id="gone", shape="bar"), "light.b": marker(x=None), "made up": marker()}
    notes = home.upgrade(fabric=house(light_positions_m=lights))
    assert [note for note in notes if note[0] != "floor_with_nothing_on_it"] == [
        ("thing_on_no_floor", "light.a", None, "gone"),
        ("entity_id_not_readable", "made up", None, None),
    ]
    assert objects(home, "form_type, floor_id") == [("bar", None)]


def test_an_entity_with_a_type_and_no_place_is_an_object_with_no_place(home) -> None:
    notes = home.upgrade(
        {"light_shapes": {"light.a": "perimeter", "made up": "bar"}},
        house3d={
            "lights": {"light.b": {"kind": "lamp", "z_m": 1}, "light.c": {"z_m": 2}},
            "devices": {"lock.d": {"z_m": 1}},
        },
    )
    assert objects(home, "form_type, floor_id, placed_z_m, placed_z_is_provisional") == [
        ("lamp", None, None, 0),
        ("perimeter", None, None, 0),
    ]
    assert home.rows("SELECT store_file_name FROM upgrade_note WHERE record_type = 'marker' ORDER BY 1") == [
        ("padspan_ha.house3d",),
        ("padspan_ha.house3d",),
        ("padspan_ha.settings",),
    ]
    assert notes == [
        ("height_with_no_place", "light.c", None, "2"),
        ("entity_id_not_readable", "made up", None, None),
        ("height_with_no_place", "lock.d", None, "1"),
    ]


# -- the heights ----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("fabric", "house3d", "found"),
    [
        ({}, {}, (CEILING_M - 0.25, 1)),
        ({"light_heights_m": {"light.desk": 1.1}}, {"lights": {"light.desk": {"z_m": 2}}}, (1.1, 0)),
        ({"light_heights_m": {"light.desk": None}}, {"lights": {"light.desk": {"z_m": 2}}}, (CEILING_M - 0.25, 1)),
        ({}, {"lights": {"light.desk": {"z_m": 2}}}, (2, 0)),
        ({}, {"devices": {"light.desk": {"z_m": 0}}}, (0, 0)),
        ({"light_heights_gone": ["light.desk"]}, {"lights": {"light.desk": {"z_m": 2}}}, (CEILING_M - 0.25, 1)),
    ],
)
def test_a_height_comes_from_the_map_first(home, fabric, house3d, found) -> None:
    home.upgrade(fabric=house(light_positions_m={"light.desk": marker()}, **fabric), house3d=house3d)
    assert objects(home, "placed_z_m, placed_z_is_provisional")[0] == pytest.approx(found)


@pytest.mark.parametrize(
    ("entity", "device_class", "kind", "height"),
    [
        ("light.a", None, "lamp", 0.75),
        ("light.a", None, "pendant", CEILING_M - 0.6),
        ("fan.a", None, None, CEILING_M - 0.36),
        ("lock.a", None, None, 1),
        ("binary_sensor.a", "moisture", None, 0.02),
        ("binary_sensor.a", "motion", None, 2.2),
        ("binary_sensor.a", "smoke", None, CEILING_M),
        ("sensor.a", "temperature", None, 1.5),
        ("sensor.a", None, None, 1.5),
        ("switch.a", None, None, CEILING_M - 0.25),
    ],
)
def test_a_thing_with_no_height_gets_the_usual_one(home, entity, device_class, kind, height) -> None:
    home.facts = {"entity_classes": {entity: device_class} if device_class else {}}
    lights = {entity: {"kind": kind}} if kind else {}
    home.upgrade(fabric=house(light_positions_m={entity: marker()}), house3d={"lights": lights})
    assert objects(home, "placed_z_m, placed_z_is_provisional")[0] == pytest.approx((height, 1))


# -- the furniture of an entity -------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("place", "count"),
    [(marker(1.9, 2.0), 1), (marker(2.1, 2.0), 2), (marker(1.0, 2.0, floor_id="upper"), 2), ({}, 1)],
)
def test_a_marker_beside_the_furniture_of_its_entity_is_the_same_thing(home, place, count) -> None:
    home.floors = ("Ground", "Upper")
    notes = home.upgrade(
        fabric=house(light_positions_m={"light.desk": place} if place else {}),
        house3d={
            "pieces": {
                "fur_00000001": piece(entity_id="light.desk"),
                "fur_00000002": piece(entity_id="light.other", x_m=2.1),
            },
            "lights": {"light.desk": {"kind": "lamp"}},
        },
    )
    assert len(objects(home, "id")) == 1 + count
    merged = [("marker_is_its_furniture", "light.desk", None, None)] if count == 1 else []
    assert [note for note in notes if note[0].startswith("marker")] == merged


# -- the lines of lights --------------------------------------------------------------------------------------------------


def line(home: Home) -> list[tuple]:
    return home.rows(
        "SELECT object_x_m, object_y_m, object_z_m, wire_to_next_point FROM house_object_strip_point ORDER BY house_object_id, line_position"
    )


def run(**more: Any) -> dict[str, Any]:
    return {"pts": [[1, 2, 1], [3, 2, 1.5], [3, 4, 1]], "face": "wall", "loop": False} | more


def test_a_strip_keeps_its_points_and_how_it_shines(home) -> None:
    stored = run(loop=True, sag_m=0.2, spacing_m=0.5, gaps=[1])
    home.upgrade(
        fabric=house(light_positions_m={"light.a": marker(width_cm=300)}, light_heights_m={"light.a": 0.5}),
        house3d={"lights": {"light.a": {"kind": "string", "run": stored}}},
    )
    assert home.rows("SELECT shine_direction, closed_loop, sag_m, spacing_m FROM house_object_strip") == [
        ("wall", 1, 0.2, 0.5)
    ]
    assert line(home) == [(0, 0, 0.5, 0), (2, 0, 1, 1), (2, 2, 0.5, 0)]
    columns = "form_type, placed_x_m, placed_z_m, width_m, placed_rotation_degrees, attached_to"
    assert objects(home, columns) == [("string", 1, 0.5, None, 0, None)]


def test_a_strip_on_furniture_moves_with_it(home) -> None:
    home.floors = ("Ground", "Upper")
    shelf = piece(floor_id="upper", x_m=5.0, y_m=6.0, z_m=1.0, rotation=90.0)
    stored = run(pts=[[0, 0, 0.5], [2, 0, 0.5]], piece="fur_00000001", sag_m=9, spacing_m=0)
    home.upgrade(
        fabric=house(light_positions_m={"light.a": marker()}),
        house3d={"pieces": {"fur_00000001": shelf}, "lights": {"light.a": {"run": stored}, "light.b": {"run": stored}}},
    )
    assert objects(home, "floor_id, placed_x_m, placed_y_m, placed_z_m, attached_to, placed_z_is_provisional")[1:] == [
        (2, 5, 6, 1.5, 1, 0),
        (2, 5, 6, 1.5, 1, 0),
    ]
    assert [value for row in line(home)[:2] for value in row] == pytest.approx([0, 0, 0, 0, 0, 2, 0, 0])
    assert home.rows("SELECT sag_m, spacing_m FROM house_object_strip") == [(1.5, 0.15)] * 2


@pytest.mark.parametrize(
    "more",
    [
        {"pts": []},
        {"pts": [[1, 2, 3]]},
        {"pts": [[1, 2, 3], [1, 2], [3, 4, 5]]},
        {"pts": [[1, 2, 3], None]},
        {"pts": [[number, 0, 0] for number in range(65)]},
        {"face": None},
        {"piece": "fur_0000000f"},
    ],
)
def test_a_strip_that_nothing_can_draw_goes_to_the_list(home, more) -> None:
    notes = home.upgrade(
        fabric=house(light_positions_m={"light.a": marker()}), house3d={"lights": {"light.a": {"run": run(**more)}}}
    )
    assert notes == [("strip_not_readable", "light.a", None, None)]
    assert line(home) == [] and len(objects(home, "id")) == 1


def test_a_strip_with_no_floor_goes_to_the_list(home) -> None:
    notes = home.upgrade(house3d={"lights": {"light.a": {"run": run()}}})
    assert notes == [("strip_not_readable", "light.a", None, None)]
    assert objects(home, "id") == []


SQUARE = [[0, 0], [4, 0], [4, 4], [0, 4]]


@pytest.mark.parametrize(
    ("margin", "corners"),
    [
        (50, [(0.5, 0.5), (3.5, 0.5), (3.5, 3.5), (0.5, 3.5)]),
        (0, [(0, 0), (4, 0), (4, 4), (0, 4)]),
        (None, [(0.15, 0.15), (3.85, 0.15), (3.85, 3.85), (0.15, 3.85)]),
        (900, [(1.7, 1.7), (2.3, 1.7), (2.3, 2.3), (1.7, 2.3)]),
    ],
)
@pytest.mark.parametrize("is_reversed", [False, True])
def test_a_marker_that_ran_round_a_room_becomes_a_strip(home, margin, corners, is_reversed) -> None:
    lights = {"light.a": marker(1, 2, shape="perimeter", margin_cm=margin)}
    other = [[10, 10], [12, 10], [12, 12]]
    shape = SQUARE[::-1] if is_reversed else SQUARE
    home.upgrade(fabric=house({"Kitchen": other, "Hall": shape}, light_positions_m=lights))
    assert home.rows("SELECT shine_direction, closed_loop FROM house_object_strip") == [("up", 1)]
    found = [(x + 1, y + 2) for x, y, *_ in line(home)]
    expected = corners[::-1] if is_reversed else corners
    start = min(range(4), key=lambda number: math.dist(found[number], expected[0]))
    assert [value for point in found[start:] + found[:start] for value in point] == pytest.approx(
        [value for point in expected for value in point]
    )


def test_a_strip_round_a_round_room_has_32_points(home) -> None:
    room = {"type": "circle", "cx_m": 3, "cy_m": 3, "r_m": 2}
    lights = {"light.a": marker(3, 3, shape="perimeter", margin_cm=100)}
    home.upgrade(fabric=house({"Hall": room}, light_positions_m=lights))
    found = line(home)
    assert len(found) == 32
    assert {round(math.hypot(x, y), 1) for x, y, *_ in found} == {1}


def test_a_marker_round_no_room_stays_a_point(home) -> None:
    lights = {"light.a": marker(9, 9, shape="perimeter"), "light.b": marker(1, 1, shape="bar")}
    assert home.upgrade(fabric=house({"Hall": SQUARE}, light_positions_m=lights)) == []
    assert home.rows("SELECT * FROM house_object_strip") == []


# -- the scanners and the beacons -----------------------------------------------------------------------------------------


def test_a_scanner_keeps_its_place_and_its_look(home) -> None:
    look = recipe("plug", colors=["#112233"])
    scanners = {
        ONE: {"x_m": 1, "y_m": 2, "z_m": 0.3, "floor_id": "ground"},
        TWO: {"x_m": 3, "y_m": 4, "floor_id": "ground"},
    }
    looks = {ONE: {"recipe": look, "library_id": "shared"}, "tasmota_a": {"recipe": look}}
    # The third scanner has only an offset, and a device has the first one's address.
    offsets, devices = {"scanner_offsets": {THREE: 1}}, registry(Keys=[ONE])
    stores = {"fabric": house(scanner_positions_m=scanners), "house3d": {"devices": looks}}
    assert home.upgrade(offsets, devices=devices, **stores) == []
    assert home.rows("SELECT count(*) FROM house_object") == [(3,)]
    assert home.rows(
        "SELECT feed_source_id, form_type, width_m, placed_x_m, placed_z_m, placed_z_is_provisional, creation_method"
        " FROM house_object o JOIN scanner s ON s.id = o.scanner_id ORDER BY o.id"
    ) == [
        (ONE, "plug", 2, 1, 0.3, 0, "shared_library"),
        (TWO, None, None, 3, 2.4, 1, "editor"),
        ("a", "plug", 2, None, None, 0, "editor"),
    ]


def test_a_beacon_keeps_its_place_its_height_and_its_look(home) -> None:
    pins = {
        f"ble:{ONE}": {"x_m": 1, "y_m": 2, "floor_id": "ground"},
        IBEACON: {"x_m": 3, "y_m": 4, "floor_id": "ground"},
    }
    looks = {
        f"BLE:{ONE}": {"recipe": recipe("tag")},
        f"irk:{PHONE_KEY}": {"recipe": recipe("phone")},
        "irk:1": {"recipe": recipe()},
    }
    looks["entity:device_tracker.bag"] = {"recipe": recipe("bag")}
    notes = home.upgrade(
        fabric=house(beacon_positions_m=pins, beacon_heights_m={f"ble:{ONE}": 0.4}), house3d={"devices": looks}
    )
    assert home.rows(
        "SELECT device_id, form_type, placed_x_m, placed_z_m, placed_z_is_provisional FROM house_object ORDER BY id"
    ) == [(1, "tag", 1, 0.4, 0), (2, None, 3, 1, 1), (3, "phone", None, None, 0), (4, "bag", None, None, 0)]
    assert notes == [("device_key_not_readable", "irk", None, None)]


def test_a_device_has_one_place(home) -> None:
    place = {"x_m": 1, "y_m": 2, "floor_id": "ground"}
    notes = home.upgrade(
        devices=registry(Keys=[ONE, TWO]), fabric=house(beacon_positions_m={ONE: place, TWO: place, "made up": place})
    )
    assert notes == [
        ("device_key_not_readable", "made up", None, None),
        ("device_has_another_place", TWO, "Keys", None),
    ]
    assert objects(home, "device_id") == [(1,)]


def test_the_beacon_that_a_scanner_sends_has_no_object_of_its_own(home) -> None:
    own = "ibeacon:fde3b150-2f64-43ba-aee9-867f75ee4a6f:1:2"
    home.upgrade(
        devices=registry(Own=[own]), fabric=house(beacon_positions_m={own: {"x_m": 1, "y_m": 2, "floor_id": "ground"}})
    )
    assert objects(home, "id") == []


def test_a_device_with_a_look_is_known(home) -> None:
    home.upgrade({"excluded_objects": [THREE]}, house3d={"devices": {f"ble:{THREE}": {"recipe": recipe()}}})
    assert home.rows("SELECT tracking_choice FROM device") == [("ignored",)]
