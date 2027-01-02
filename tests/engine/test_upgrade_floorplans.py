# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the floorplans are upgraded (upgrade_floorplans.py), with made-up store files and images."""

from __future__ import annotations

import math
import zlib
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from padspan_engine import upgrade, upgrade_floorplans
from padspan_engine.storage.connection import connect
from padspan_engine.upgrade_run import Facts
from test_upgrade import store

NOW = 1_800_000_000_000
SQUARE = [[0, 0], [4, 0], [4, 2], [0, 2]]
LENGTH = {"p1": [0, 0.5], "p2": [1, 0.5], "distance_m": 8, "px_per_meter": 50, "angle_deg": 0, "date": "2026-03-04"}


def png(width: int, height: int, pixels: bytes | None = None) -> bytes:
    """A PNG file with 4 bytes for each pixel. With no pixels, each one is red."""
    data = pixels if pixels is not None else (b"\0" + b"\xff\0\0\xff" * width) * height
    header = width.to_bytes(4, "big") + height.to_bytes(4, "big") + bytes((8, 6, 0, 0, 0))
    chunks = ((b"IHDR", header), (b"IDAT", zlib.compress(data)), (b"IEND", b""))
    return b"\x89PNG\r\n\x1a\n" + b"".join(
        len(content).to_bytes(4, "big") + name + content + zlib.crc32(name + content).to_bytes(4, "big")
        for name, content in chunks
    )


def sheet(width: int, height: int) -> bytes:
    """A blank floor as the old version painted it: white, with a gray line and a dark edge."""
    dark, gray, white = (bytes((value, value, value, 255)) for value in (0x30, 0xD8, 0xFF))
    middle = b"\0" + dark + gray + white * (width - 3) + dark
    return png(width, height, b"\0" + dark * width + middle * (height - 2) + b"\0" + dark * width)


class Home:
    """A made-up home with two floors."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.data = folder / "padspan_ha"
        self.floors = ["ground", "upstairs"]
        self.areas: list[str] = []
        self.hidden: list[str] = []
        self.corrections: dict[str, Any] = {}

    def image(self, name: str, content: bytes, folder: str = "padspan_ha/maps") -> None:
        path = self.folder / folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def upgrade(
        self, *plans: dict[str, Any], placed: dict[str, Any] | None = None, rooms: dict[str, Any] | None = None
    ) -> list[tuple]:
        """Runs the upgrade with these outlines on the ground floor. Gives the notes: the type, the key, the name and the
        old value."""
        drawings = {
            name: shape if isinstance(shape, dict) else {"type": "poly", "points_m": shape}
            for name, shape in (rooms or {}).items()
        }
        store(self.folder, "maps", {"maps": list(plans)})
        store(self.folder, "model", {"map_transforms": placed or {}, "scan_corrections": self.corrections})
        store(self.folder, "fabric", {"floors": {"ground": {"rooms": drawings}}})
        store(self.folder, "settings", {"hidden_map_ids": self.hidden})
        facts = Facts(
            tuple({"floor_id": key, "name": key, "level": level} for level, key in enumerate(self.floors)),
            tuple({"area_id": name.lower(), "name": name, "floor_id": None} for name in self.areas),
        )
        notes = upgrade.run_upgrade(self.folder, self.data, NOW, facts=facts)
        return [
            (note.note_type, note.key, note.name, note.old_value)
            for note in notes.found
            if note.store != "padspan_ha.settings" and note.note_type != "room_has_no_area"
        ]

    def rows(self, query: str) -> list[tuple]:
        with closing(connect(self.data / "padspan.db", read_only=True)) as db:
            return db.execute(query).fetchall()

    def placements(self) -> list[tuple]:
        return [
            tuple(round(value, 6) for value in row)
            for row in self.rows(
                "SELECT placed_origin_x_m, placed_origin_y_m, placed_width_m, placed_depth_m, placed_rotation_degrees,"
                " placed_shear_degrees, placement_is_provisional FROM floorplan ORDER BY id"
            )
        ]


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def plan(key: str = "a", **more: Any) -> dict[str, Any]:
    return {
        "id": key,
        "name": f"Plan {key}",
        "floor_id": "ground",
        "created": "2026-01-02T03:04:05+00:00",
        "image": {"filename": f"{key}.png", "width": 40, "height": 20, "missing": True},
        "room_bounds": {},
    } | more


def placed(x: float = 0, y: float = 0, width: float = 8, depth: float = 4, **more: Any) -> dict[str, Any]:
    return {"origin_x_m": x, "origin_y_m": y, "scale_x_m": width, "scale_y_m": depth, "rotation_rad": 0} | more


def notes_but_images(notes: list[tuple]) -> list[tuple]:
    """The notes of a test whose floorplans have no image file, without the note that says so."""
    return [note for note in notes if note[0] != "image_file_missing"]


# -- the floorplan and its image ------------------------------------------------------------------------------------------


def test_a_measured_floorplan_keeps_its_place_its_image_and_its_known_lengths(home) -> None:
    content = png(40, 20)
    home.image("a.png", content)
    home.hidden = ["a", "gone"]
    lengths = [LENGTH, LENGTH | {"p2": [0, 0], "distance_m": 2.5, "date": None, "source": "scan"}]
    notes = home.upgrade(
        plan(name="First floor", size_note_hidden=True),
        placed={"a": placed(1, 2, rotation_rad=0.5, shear_rad=0.1, reference_measurements=lengths)},
    )
    assert notes == []
    assert home.rows(
        "SELECT name, floor_id, floorplan_type, hidden, scale_confirmed, image_needs_line_up, created_ms, width_pixels,"
        " height_pixels, image FROM floorplan p JOIN floorplan_image i ON i.id = p.floorplan_image_id".replace(
            "created_ms", "p.created_ms"
        )
    ) == [("First floor", 1, "scale_drawing", 1, 1, 0, 1767323045000, 40, 20, content)]
    assert home.placements() == [(1, 2, 8, 4, round(math.degrees(0.5), 6), round(math.degrees(0.1), 6), 0)]
    assert home.rows(
        "SELECT known_length_number, first_point_x_fraction, first_point_y_fraction, second_point_x_fraction,"
        " second_point_y_fraction, length_m, measurement_method, created_ms FROM floorplan_known_length"
    ) == [(1, 0, 0.5, 1, 0.5, 8, "user", 1772582400000), (2, 0, 0.5, 0, 0, 2.5, "scan", NOW)]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ({}, "scale_drawing"),
        ({"kind": "sketch"}, "sketch"),
        ({"kind": "scan", "scan": {"source": "roomplan"}}, "scan"),
        ({"kind": "scan", "scan": {"source": "dxf"}}, "drawing_file"),
        ({"kind": "blank"}, "blank"),
        ({"kind": "blank", "starter": {"rooms": {}, "made": 1}}, "starter_house"),
    ],
)
def test_a_floorplan_has_a_type(home, old, new) -> None:
    home.upgrade(plan(**old))
    assert home.rows("SELECT floorplan_type FROM floorplan") == [(new,)]


def test_a_floorplan_with_the_filled_in_name_has_none(home) -> None:
    home.upgrade(plan(name="Untitled Map"))
    assert home.rows("SELECT name FROM floorplan") == [(None,)]


def test_an_image_in_the_old_public_folder_is_found(home) -> None:
    home.image("a.png", png(3, 2), "www/padspan_ha/maps")
    assert home.upgrade(plan()) == []
    assert home.rows("SELECT width_pixels, height_pixels, length(image) > 0 FROM floorplan_image") == [(3, 2, 1)]


def test_a_floorplan_without_its_file_keeps_its_size(home) -> None:
    secret = home.folder / "made-up.png"
    secret.write_bytes(png(1, 1))
    notes = home.upgrade(
        plan("a"),
        plan("b", image={"filename": "../../made-up.png"}),
        placed={"b": placed(width=10, depth=5)},
    )
    assert notes == [
        ("image_file_missing", "a", "Plan a", "a.png"),
        ("image_file_missing", "b", "Plan b", "../../made-up.png"),
    ]
    assert home.rows("SELECT width_pixels, height_pixels, image FROM floorplan_image") == [
        (40, 20, None),
        (1000, 500, None),
    ]


def test_an_image_that_the_database_cannot_hold_is_in_the_report(home, monkeypatch) -> None:
    home.image("a.png", b"\xff\xd8 a JPEG file")
    home.image("b.png", png(40, 20))
    monkeypatch.setattr(upgrade_floorplans, "LARGEST_IMAGE_BYTES", 50)
    assert home.upgrade(plan("a"), plan("b")) == [
        ("image_is_no_png", "a", "Plan a", "a.png"),
        ("image_too_large", "b", "Plan b", "b.png"),
    ]
    assert home.rows("SELECT image FROM floorplan_image") == [(None,), (None,)]


def test_a_blank_floor_has_no_image_and_no_known_length(home) -> None:
    home.image("a.png", sheet(40, 20))
    measured = placed(reference_measurements=[LENGTH | {"source": "blank"}])
    assert home.upgrade(plan(kind="blank"), placed={"a": measured}) == []
    assert home.rows("SELECT floorplan_type, floorplan_image_id, placement_is_provisional FROM floorplan") == [
        ("blank", None, 0)
    ]
    assert home.rows("SELECT count(*) FROM floorplan_known_length") == [(0,)]


@pytest.mark.parametrize(
    "content",
    [
        png(4, 2),
        png(4, 2, (b"\0" + b"\x80\x90\xa0\xff" * 4) * 2),
        png(4, 2, (b"\0" + b"\xff\xff\xff\xff\0\0\0\xff" * 2) * 2),
        sheet(4, 3)[:41] + b"broken",
    ],
)
def test_a_blank_floor_with_an_image_from_a_person_keeps_the_image(home, content) -> None:
    home.image("a.png", content)
    home.upgrade(plan(kind="blank", starter={"rooms": {}}))
    assert home.rows("SELECT floorplan_type, image FROM floorplan JOIN floorplan_image") == [("scale_drawing", content)]


def test_a_known_length_that_gives_no_scale_is_in_the_report(home) -> None:
    lengths = [LENGTH | {"p2": [0, 0.5]}, LENGTH | {"distance_m": 0}, LENGTH | {"p1": None}, LENGTH]
    notes = home.upgrade(plan(), placed={"a": placed(reference_measurements=lengths)})
    assert notes_but_images(notes) == [("known_length_not_readable", "a", "Plan a", None)] * 3
    assert home.rows("SELECT known_length_number, length_m FROM floorplan_known_length") == [(1, 8)]


def test_the_floorplan_of_a_vacuum_waits_for_the_vacuums(home) -> None:
    store(home.folder, "vacuum.2", {"link": {"map_id": "b"}})
    home.upgrade(plan("a"), plan("b"))
    assert home.rows("SELECT name FROM floorplan") == [("Plan a",)]


# -- the placement --------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "record",
    [
        placed(1, 2, 8, 4, rotation_rad=0.3, shear_rad=0.2),
        placed(1, 2, -8, 4, rotation_rad=0.3),
        placed(1, 2, 8, -4, rotation_rad=-0.3, shear_rad=0.2),
        placed(1, 2, -8, -4, shear_rad=-0.4),
        placed(1, 2, 8, 4, shear_rad=math.pi),
    ],
)
def test_a_mirrored_floorplan_keeps_each_place(home, record) -> None:
    """The new columns have no negative length. The old formula gives where each corner must be."""
    home.upgrade(plan(), placed={"a": record})
    x0, y0, width, depth, turn, shear, _ = home.placements()[0]
    assert width > 0 and depth > 0 and 0 <= turn < 360 and -90 <= shear < 270
    for x, y in ((0, 0), (1, 0), (0, 1), (1, 1)):
        new = upgrade_floorplans.Placement(None, x0, y0, width, depth, turn, shear, False).place(x, y)
        rotation, lean = record["rotation_rad"], record.get("shear_rad", 0)
        along, down = x * record["scale_x_m"], y * record["scale_y_m"]
        old = (
            1 + along * math.cos(rotation) - down * math.sin(rotation + lean),
            2 + along * math.sin(rotation) + down * math.cos(rotation + lean),
        )
        assert new == pytest.approx(old, abs=1e-4)


@pytest.mark.parametrize(
    "record", [None, placed(width=0), placed(depth=None), placed(x=None), placed(shear_rad=math.pi / 2)]
)
def test_a_floorplan_that_nobody_placed_covers_the_rooms_of_its_floor(home, record) -> None:
    home.upgrade(plan(), placed={"a": record} if record else {}, rooms={"Kitchen": [[1, 1], [5, 1], [5, 4], [1, 4]]})
    # The image has two times the width of its height, so it covers the 3m of depth with 6m of width.
    assert home.placements() == [(0, 1, 6, 3, 0, 0, 1)]


def test_a_floorplan_with_known_rooms_lies_over_these_rooms(home) -> None:
    traced = {"Kitchen": {"type": "poly", "points": [[0.5, 0], [1, 0], [1, 0.5], [0.5, 0.5]]}}
    home.upgrade(plan(room_bounds=traced), rooms={"Kitchen": SQUARE, "Shed": [[50, 50], [60, 50], [60, 60]]})
    assert home.placements() == [(-4, 0, 8, 4, 0, 0, 1)]


def test_an_outline_with_no_area_says_nothing_about_the_place(home) -> None:
    traced = {"Kitchen": {"type": "poly", "points": [[0.5, 0], [1, 0], [0.7, 0]]}}
    home.upgrade(plan(room_bounds=traced), rooms={"Kitchen": SQUARE})
    assert home.placements() == [(0, 0, 4, 2, 0, 0, 1)]


def test_a_floorplan_on_an_empty_floor_has_the_usual_width(home) -> None:
    home.upgrade(plan(floor_id="upstairs"), rooms={"Kitchen": SQUARE})
    assert home.placements() == [(0, 0, 12, 6, 0, 0, 1)]


def test_a_floorplan_on_no_known_floor_has_none(home) -> None:
    notes = home.upgrade(plan(floor_id="cellar"))
    assert notes_but_images(notes) == [("floorplan_on_no_floor", "a", "Plan a", "cellar")]
    assert home.rows("SELECT floor_id FROM floorplan") == [(None,)]


@pytest.mark.parametrize(
    ("old", "record", "mark"),
    [
        ({}, placed(reference_measurements=[LENGTH]), 0),
        ({}, placed(), 1),
        ({}, None, 1),
        ({"kind": "blank"}, placed(reference_measurements=[LENGTH]), 1),
    ],
)
def test_a_floor_with_a_measured_floorplan_is_lined_up(home, old, record, mark) -> None:
    home.upgrade(plan(floor_id="upstairs", **old), placed={"a": record} if record else {})
    assert home.rows("SELECT line_up_is_provisional FROM floor ORDER BY level") == [(0,), (mark,)]


# -- the outlines on a floorplan ------------------------------------------------------------------------------------------


def poly(*points: tuple[float, float]) -> dict[str, Any]:
    return {"type": "poly", "points": [list(point) for point in points]}


def corners(home: Home) -> list[tuple]:
    return home.rows("SELECT round(x_m, 6), round(y_m, 6) FROM room_corner ORDER BY room_id, outline_position")


def test_a_room_that_only_a_floorplan_shows_gets_its_outline_from_it(home) -> None:
    home.areas = ["Hall", "Tower"]
    traced = {"Hall": poly((0, 0), (0.5, 0), (0.5, 1)), "Tower": {"type": "circle", "cx": 0.5, "cy": 0.5, "r": 0.1}}
    notes = home.upgrade(plan(room_bounds=traced), placed={"a": placed(1, 2)})
    assert notes_but_images(notes) == []
    assert home.rows("SELECT name, floor_id, outline_shape, outline_creation_method, retired_ms FROM room") == [
        ("Hall", 1, "polygon", "drawn", None),
        ("Tower", 1, "circle", "drawn", None),
    ]
    # The middle between the width and the depth is 6m, and the radius is a tenth of it.
    assert corners(home) == [(1, 2), (5, 2), (5, 6), (5, 4), (5.6, 4)]


def test_a_measured_floorplan_counts_before_an_older_guess(home) -> None:
    home.areas = ["Hall"]
    traced = {"Hall": poly((0, 0), (1, 0), (1, 1))}
    notes = home.upgrade(
        plan("old", created="2025-01-01T00:00:00+00:00", room_bounds=traced),
        plan("z", created="2026-04-01T00:00:00+00:00", room_bounds=traced),
        plan("new", created="2026-05-01T00:00:00+00:00", room_bounds=traced),
        placed={"new": placed(2, 2), "z": placed(1, 1)},
    )
    assert corners(home) == [(1, 1), (9, 1), (9, 5)]
    assert notes_but_images(notes) == [("outline_on_the_floorplan_differs", "new", "Hall", "Plan new")]


@pytest.mark.parametrize(
    ("trace", "shape", "differs"),
    [
        (poly((0, 0), (0.5, 0), (0.5, 0.5), (0, 0.5)), SQUARE, False),
        (poly((0.01, 0), (0.5, 0), (0.5, 0.5), (0, 0.5)), SQUARE, False),
        (poly((0, 0), (0.5, 0), (0.5, 0.5)), SQUARE, True),
        (poly((0, 0), (0.5, 0), (0.5, 0.5), (0, 0.5), (0, 0.25)), SQUARE, True),
        ({"type": "circle", "cx": 0.25, "cy": 0.25, "r": 0.1}, SQUARE, True),
        (
            {"type": "circle", "cx": 0.25, "cy": 0.25, "r": 0.1},
            {"type": "circle", "cx_m": 2, "cy_m": 1, "r_m": 0.6},
            False,
        ),
        (
            {"type": "circle", "cx": 0.25, "cy": 0.25, "r": 0.1},
            {"type": "circle", "cx_m": 2, "cy_m": 1, "r_m": 0.9},
            True,
        ),
    ],
)
def test_an_outline_that_differs_from_the_houses_is_in_the_report(home, trace, shape, differs) -> None:
    home.areas = ["Hall"]
    notes = home.upgrade(plan(room_bounds={"Hall": trace}), placed={"a": placed()}, rooms={"Hall": shape})
    expected = [("outline_on_the_floorplan_differs", "a", "Hall", "Plan a")] if differs else []
    assert notes_but_images(notes) == expected
    assert len(corners(home)) == (4 if shape is SQUARE else 2)


def test_an_outline_of_a_room_on_another_floor_is_in_the_report(home) -> None:
    home.areas = ["Hall"]
    traced = {"Hall": poly((0, 0), (0.5, 0), (0.5, 0.5), (0, 0.5))}
    notes = home.upgrade(plan(floor_id="upstairs", room_bounds=traced), placed={"a": placed()}, rooms={"Hall": SQUARE})
    assert notes_but_images(notes) == [("outline_on_the_floorplan_differs", "a", "Hall", "Plan a")]


def test_an_outline_on_a_guessed_placement_proves_no_difference(home) -> None:
    home.areas = ["Hall"]
    notes = home.upgrade(plan(room_bounds={"Hall": poly((0, 0), (1, 0), (1, 1))}), rooms={"Hall": SQUARE})
    assert notes_but_images(notes) == []


def test_an_outline_with_no_place_is_in_the_report(home) -> None:
    home.areas = ["Hall"]
    traced = {"Hall": poly((0, 0), (1, 0), (1, 1)), "Broken": poly((0, 0), (1, 0))}
    notes = home.upgrade(plan(floor_id="cellar", room_bounds=traced), placed={"a": placed()})
    assert notes_but_images(notes) == [
        ("floorplan_on_no_floor", "a", "Plan a", "cellar"),
        ("outline_on_no_floor", "a", "Hall", "Plan a"),
        ("outline_not_readable", "a", "Broken", "Plan a"),
    ]
    assert home.rows("SELECT name, outline_shape FROM room") == [("Hall", None)]


@pytest.mark.parametrize(
    ("box", "method"),
    [
        (SQUARE, "starter_house"),
        ([[0, 0], [4, 0], [4, 2], [0, 2.1]], "import"),
        ([[0, 0], [4, 0], [4, 2]], "import"),
    ],
)
def test_a_box_of_the_starter_house_is_one_until_a_person_changes_it(home, box, method) -> None:
    home.areas = ["Hall"]
    hall = {"type": "poly", "points_m": SQUARE, "committed_by": "external_import"}
    home.upgrade(plan(kind="blank", starter={"rooms": {"Hall": box}}), rooms={"Hall": hall})
    assert home.rows("SELECT outline_creation_method FROM room") == [(method,)]
