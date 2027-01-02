# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the furniture, the stairs and the furniture libraries are upgraded (upgrade_furniture.py), with made-up store files."""

from __future__ import annotations

import json
from typing import Any

import pytest

from test_upgrade_devices import NOW, Home


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def recipe(kind: str = "sofa", **more: Any) -> dict[str, Any]:
    return {"kind": kind, "params": {}, "colors": [], "width_m": 2.0, "depth_m": 0.9, "height_m": 0.8} | more


def piece(stored: dict[str, Any] | None = None, **more: Any) -> dict[str, Any]:
    """A piece as the old version stored it."""
    place = {"floor_id": "ground", "x_m": 1.0, "y_m": 2.0, "z_m": 0.0, "rotation": 0.0}
    record = {"recipe": stored or recipe(), "origin": "build", "label": "", "entity_id": None}
    return record | {"library_id": None, "submission_id": None} | place | more


def upgrade(home: Home, *pieces: dict[str, Any], **stores: Any) -> list[tuple]:
    numbered = {f"fur_0000000{number}": found for number, found in enumerate(pieces, 1)}
    return home.upgrade(house3d={"pieces": numbered} | stores)


def objects(home: Home, columns: str) -> list[tuple]:
    return home.rows(f"SELECT {columns} FROM house_object ORDER BY id")


# -- a piece --------------------------------------------------------------------------------------------------------------


def test_a_piece_keeps_its_place_its_form_and_its_name(home) -> None:
    form = recipe(
        "Corner sofa!", params={"seats": 3}, details={"brand": "Made up"}, colors=["#AABBCC", "red", "#000001"]
    )
    stored = piece(form, label=" Old sofa ", z_m=0.5, rotation=90.0, updated_at="2026-01-02T03:04:05+00:00")
    assert upgrade(home, stored) == []
    assert objects(
        home, "name, creation_method, form_type, width_m, depth_m, height_m, parameters, details, created_ms"
    ) == [("Old sofa", "editor", "corner_sofa", 2, 0.9, 0.8, '{"seats": 3}', '{"brand": "Made up"}', 1_767_323_045_000)]
    columns = (
        "floor_id, placed_x_m, placed_y_m, placed_z_m, placed_rotation_degrees, placed_z_is_provisional, entity_id"
    )
    assert objects(home, columns) == [(1, 1, 2, 0.5, 90, 0, None)]
    assert home.rows("SELECT color_position, color FROM house_object_color ORDER BY 1") == [
        (0, "#aabbcc"),
        (2, "#000001"),
    ]


def test_a_plain_piece_has_no_name_no_settings_and_no_details(home) -> None:
    upgrade(home, piece(recipe("???"), z_m=None, rotation=None))
    assert objects(home, "name, form_type, parameters, details, placed_z_m, placed_rotation_degrees, created_ms") == [
        (None, "box", None, None, 0, 0, NOW)
    ]


def test_a_piece_that_shows_an_entity_is_one_object_with_both(home) -> None:
    upgrade(home, piece(entity_id="light.desk"))
    assert home.rows(
        "SELECT home_assistant_entity_id, form_type FROM house_object o JOIN entity e ON e.id = o.entity_id"
    ) == [("light.desk", "sofa")]


def test_each_way_to_create_a_piece_keeps_its_word_and_its_share(home) -> None:
    pieces = [
        piece(origin="photo", library_id="shared-1", submission_id="sent-1"),
        piece(origin="library", library_id="shared-2", submission_id="sent-1"),
        piece(origin="import"),
        piece(origin="made up"),
    ]
    upgrade(home, *pieces)
    assert objects(home, "creation_method, shared_library_item_id, shared_library_submission_id") == [
        ("photo", None, "sent-1"),
        ("shared_library", "shared-2", None),
        ("import", None, None),
        ("editor", None, None),
    ]


def test_a_piece_that_no_row_can_hold_goes_to_the_list(home) -> None:
    home.floors = ("Ground", "Upper")
    pieces = [
        piece(floor_id="gone", label="Bed"),
        piece(x_m=None),
        piece(y_m="made up"),
        piece(recipe(width_m=0)),
        piece(recipe(depth_m=None)),
    ]
    notes = [note for note in upgrade(home, *pieces) if note[0].startswith("piece")]
    assert notes == [("piece_on_no_floor", "fur_00000001", "Bed", "gone")] + [
        ("piece_not_readable", f"fur_0000000{number}", None, "ground") for number in (2, 3, 4, 5)
    ]
    assert objects(home, "id") == []


# -- the stairs -----------------------------------------------------------------------------------------------------------


def stairs(**settings: Any) -> dict[str, Any]:
    return piece(recipe("stairs", params=settings))


def stairs_rows(home: Home, columns: str) -> list[tuple]:
    return home.rows(f"SELECT {columns} FROM house_object_stairs ORDER BY house_object_id")


def test_stairs_lead_to_a_floor_of_the_house(home) -> None:
    home.floors = ("Ground", "Middle", "Upper")
    upgrade(home, stairs(), stairs(to_floor="upper", tread=3), stairs(to_floor="ground"), stairs(to_floor="gone"))
    assert home.rows(
        "SELECT f.name, o.height_m, parameters FROM house_object_stairs s JOIN house_object o ON o.id = s.house_object_id"
        " LEFT JOIN floor f ON f.id = to_floor_id ORDER BY o.id"
    ) == [("Middle", None, None), ("Upper", None, '{"tread": 3}'), (None, 0.8, None), (None, 0.8, None)]


def test_stairs_on_the_highest_floor_lead_nowhere(home) -> None:
    upgrade(home, stairs())
    assert stairs_rows(home, "to_floor_id, stairs_shape, stairs_style, turn_direction") == [
        (None, "straight", None, None)
    ]


@pytest.mark.parametrize(
    ("settings", "row"),
    [
        ({"rail": "none"}, ("straight", None, None, None, None)),
        ({"shape": "l", "turn": "right", "rail": "inner", "style": "open"}, ("l", "open", "right", "right", None)),
        ({"shape": "l", "turn": "right", "rail": "outer"}, ("l", None, "right", "left", None)),
        ({"shape": "u", "rail": "inner", "rail_style": "topless"}, ("u", None, "left", "left", "no_top_rail")),
        ({"shape": "u", "rail": "outer", "rail_style": "balustrade"}, ("u", None, "left", "right", "balustrade")),
        ({"rail": "both", "rail_style": "made_up"}, ("straight", None, None, "both", None)),
        ({"rail": "none", "rail_style": "single_bar"}, ("straight", None, None, None, None)),
        ({"rail": "auto"}, ("straight", None, None, "both", "single_bar")),
        ({"style": "open"}, ("straight", "open", None, "both", "balustrade")),
        ({"shape": "l", "style": "floating"}, ("l", "floating", "left", "both", "balustrade")),
        ({"shape": "l"}, ("l", None, "left", "right", "single_bar")),
        ({"shape": "l2"}, ("l2", None, "left", "left", "balustrade")),
        ({"shape": "l", "style": "open"}, ("l", "open", "left", "left", "balustrade")),
        ({"shape": "Made up!", "style": 3, "rail": "none"}, ("straight", None, None, None, None)),
    ],
)
def test_stairs_keep_their_shape_and_their_railing(home, settings, row) -> None:
    upgrade(home, stairs(**settings))
    assert stairs_rows(home, "stairs_shape, stairs_style, turn_direction, railing_sides, railing_style") == [row]


# -- the furniture libraries ----------------------------------------------------------------------------------------------


def library(home: Home, folder: str, content: Any) -> None:
    path = home.folder / "padspan_ha/models" / folder / "catalog.json"
    path.parent.mkdir(parents=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")


def item(number: int, **more: Any) -> dict[str, Any]:
    size = {"width_m": 0.6, "depth_m": 0.5, "height_m": 1.2}
    return {"key": f"kitchen/{number}", "id": f"stove-{number}", "name": "Stove"} | size | more


def test_a_library_keeps_its_models(home) -> None:
    whole = item(1, category="Kitchen", creator="Made up", license="CC0")
    items = [whole, item(2, name=None), item(3, id="stove-1"), item(4, width_m=0), "broken"]
    library(home, "kitchen", {"library": "kitchen", "name": "Kitchen", "items": items})
    notes = upgrade(home, piece(recipe("model", params={"model": "kitchen/3"})))
    assert home.rows("SELECT library_name FROM furniture_model_library") == [("Kitchen",)]
    assert home.rows(
        "SELECT library_model_id, name, category, manufacturer, license, width_m, depth_m, height_m, model_sha256 FROM furniture_model"
    ) == [
        ("stove-1", "Stove", "Kitchen", "Made up", "CC0", 0.6, 0.5, 1.2, None),
        ("stove-2", "stove-2", None, None, None, 0.6, 0.5, 1.2, None),
    ]
    assert notes == [
        ("model_not_readable", "kitchen/4", "stove-4", None),
        ("model_not_readable", "None", "None", None),
    ]
    assert objects(home, "furniture_model_id, parameters, width_m") == [(1, None, 2)]


def test_a_piece_with_the_size_of_its_model_has_no_size_of_its_own(home) -> None:
    library(home, "kitchen", {"items": [item(1)]})
    size = {"width_m": 0.6, "depth_m": 0.5, "height_m": 1.2}
    own = recipe("model", params={"model": "kitchen/1", "finish": "oak"}, **size)
    upgrade(home, piece(own), piece({**own, "height_m": 1.3}))
    assert objects(home, "furniture_model_id, width_m, depth_m, height_m, parameters") == [
        (1, None, None, None, '{"finish": "oak"}'),
        (1, 0.6, 0.5, 1.3, '{"finish": "oak"}'),
    ]
    assert home.rows("SELECT library_name FROM furniture_model_library") == [("kitchen",)]


def test_a_piece_whose_model_is_missing_keeps_its_size(home) -> None:
    notes = upgrade(home, piece(recipe("model", params={"model": "gone/1"}), label="Stove"))
    assert notes == [("model_not_found", "fur_00000001", "Stove", "gone/1")]
    assert objects(home, "form_type, furniture_model_id, width_m, parameters") == [
        ("model", None, 2, '{"model": "gone/1"}')
    ]


def test_two_libraries_with_one_name_and_a_broken_one(home) -> None:
    library(home, "a", {"name": "Kitchen", "items": []})
    library(home, "b", {"name": "Kitchen", "items": []})
    library(home, "c", "{broken")
    library(home, "d", {"items": "broken"})
    # A home can have a library and no store for the 3D house. The note then goes under another file.
    assert home.upgrade() == [("library_not_readable", "c", None, None), ("library_not_readable", "d", None, None)]
    assert home.rows("SELECT library_name FROM furniture_model_library") == [("Kitchen",), ("Kitchen (b)",)]
    assert home.rows("SELECT DISTINCT store_file_name FROM upgrade_note WHERE record_type = 'furniture_library'") == [
        ("padspan_ha.settings",)
    ]


# -- the furniture of a room scan -----------------------------------------------------------------------------------------


def test_a_piece_that_a_person_kept_from_a_scan_answers_its_suggestion(home) -> None:
    found = {"label": "Table", "rotation": 0.0, "recipe": recipe("table"), "height_guessed": True}
    scan = {
        "source": "roomplan",
        "rooms": [],
        "furniture": [found | {"at": at} for at in ([0.25, 0.5], [0.5, 0.5], [0.75, 0.5])],
    }
    image = {"filename": "a.png", "width": 40, "height": 20, "missing": True}
    plan = {
        "id": "a",
        "name": "Scan",
        "floor_id": "ground",
        "kind": "scan",
        "image": image,
        "room_bounds": {},
        "scan": scan,
    }
    placed = {"origin_x_m": 0, "origin_y_m": 0, "scale_x_m": 8, "scale_y_m": 4, "rotation_rad": 0}
    pieces = {
        "fur_00000001": piece(recipe("table"), origin="import", x_m=2.01, y_m=2.0, height_guessed=True),
        "fur_00000002": piece(recipe("sofa"), origin="import", x_m=4.0, y_m=2.0),
        "fur_00000003": piece(recipe("table"), origin="build", x_m=4.0, y_m=2.0),
        "fur_00000004": piece(recipe("table"), origin="import", x_m=6.1, y_m=2.0),
    }
    home.upgrade(maps={"maps": [plan]}, model={"map_transforms": {"a": placed}}, house3d={"pieces": pieces})
    assert home.rows("SELECT suggestion_number, house_object_id, answer FROM floorplan_suggestion ORDER BY 1") == [
        (1, 1, "new"),
        (2, None, None),
        (3, None, None),
    ]
    assert objects(home, "height_m")[0] == (None,)
