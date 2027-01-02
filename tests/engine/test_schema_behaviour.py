# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""What the database schema does by itself on a delete and a move, and what it refuses (storage/schema.sql).

Each test creates a new database with one made-up house, does one act, and reads the rows after it.
"""

from __future__ import annotations

import re
import sqlite3

import pytest

from schema_db import SCHEMA, new_database

# Two of each thing are on floor 1, inside the area that floorplan 1 shows.
HOUSE = """
    INSERT INTO floor (id, name, level, placed_z_m, height_m) VALUES (1, 'Ground', 0, 0, 2.8), (2, 'Upstairs', 1, 2.8, 2.8);
    INSERT INTO floorplan_image (id, width_pixels, height_pixels, image) VALUES (1, 100, 80, x'00'), (2, 100, 80, NULL);
    INSERT INTO floorplan (id, name, floor_id, floorplan_image_id, floorplan_type, placement_is_provisional, placed_origin_x_m, placed_origin_y_m, placed_width_m,
            placed_depth_m, placed_rotation_degrees, placed_shear_degrees) VALUES (1, 'One', 1, 1, 'scale_drawing', 1, 0, 0, 10, 8, 0, 0), (2, 'Two', 1, 2, 'scan', 1, 0, 0, 10, 8, 0, 0);
    INSERT INTO room (id, floor_id, name, outline_creation_method, outline_shape) VALUES (1, 1, 'Kitchen', 'drawn', 'polygon'), (2, 1, 'Hall', 'drawn', 'polygon');
    INSERT INTO room_corner (room_id, outline_position, x_m, y_m) VALUES (1, 0, 0, 0), (1, 1, 1, 0), (1, 2, 1, 1), (2, 0, 5, 5), (2, 1, 6, 5), (2, 2, 6, 6);
    INSERT INTO entity (id, home_assistant_entity_id) VALUES (1, 'light.strip'), (2, 'light.desk'), (3, 'binary_sensor.door'), (4, 'sensor.shelf'), (5, 'sensor.desk'),
            (6, 'person.made_up');
    INSERT INTO floor_component (id, floor_id, floor_component_type, attenuation_db, top_z_m) VALUES (1, 1, 'door', NULL, 2.1), (2, 1, 'built_wall', 6, NULL);
    INSERT INTO floor_component_point (floor_component_id, floor_component_type, line_position, x_m, y_m) VALUES (1, 'door', 0, 0, 0), (1, 'door', 1, 1, 0), (2, 'built_wall', 0, 0, 0), (2, 'built_wall', 1, 1, 0);
    INSERT INTO floor_component_door (floor_component_id, door_type) VALUES (1, 'sliding');
    INSERT INTO floor_component_entity (floor_component_id, floor_component_type, component_job, entity_id) VALUES (1, 'door', 'state', 3);
    INSERT INTO subzone (id, floor_id, name) VALUES (1, 1, 'Desk'), (2, 1, 'Sofa');
    INSERT INTO subzone_corner (subzone_id, outline_position, x_m, y_m) VALUES (1, 0, 0, 0), (1, 1, 1, 0), (1, 2, 1, 1);
    INSERT INTO scanner (id, feed_type, feed_source_id) VALUES (1, 'espresense', 'r1'), (2, 'espresense', 'r2');
    INSERT INTO device (id) VALUES (1), (2);
    -- Two tables, two strips, two sensors, two scanners and a beacon.
    INSERT INTO house_object (id, floor_id, placed_x_m, placed_y_m, placed_z_m, form_type, width_m, depth_m) VALUES (1, 1, 1, 1, 0, 'table', 1, 1), (2, 1, 5, 5, 0, 'table', 1, 1);
    INSERT INTO house_object (id, entity_id, floor_id, placed_x_m, placed_y_m, placed_z_m, attached_to) VALUES (3, 1, 1, 0, 0, 1, NULL), (4, 2, 1, 1, 1, 1, 1), (5, 4, 1, 1, 1, 2, NULL), (6, 5, 1, 2, 2, 0.8, NULL);
    INSERT INTO house_object (id, scanner_id, floor_id, placed_x_m, placed_y_m, placed_z_m) VALUES (7, 1, 1, 1, 1, 2.4), (8, 2, 1, 5, 5, 2.4);
    INSERT INTO house_object (id, device_id, floor_id, placed_x_m, placed_y_m, placed_z_m) VALUES (9, 1, 1, 1, 1, 0.5);
    INSERT INTO house_object_strip (house_object_id, shine_direction) VALUES (3, 'down'), (4, 'down');
    INSERT INTO house_object_strip_point (house_object_id, line_position, object_x_m, object_y_m, object_z_m) VALUES (3, 0, 0, 0, 0), (3, 1, 1, 0, 0), (4, 0, 0, 0, 0), (4, 1, 1, 0, 0);
    INSERT INTO calibration_sender (id, device_id) VALUES (1, 1);
"""
# Each table with a place that can follow a floorplan.
PLACES = ["room_corner", "floor_component_point", "subzone_corner", "house_object", "calibration_point"]
POINT = "INSERT INTO calibration_point (id, floor_id, x_m, y_m, z_m, measured_ms, calibration_sender_id) VALUES (1, 1, 1, 1, 1, 1, 1)"
DELETE_FLOORPLAN = "DELETE FROM floorplan WHERE id = 1"


@pytest.fixture
def db():
    """The house, with a provisional place for each floorplan: nobody measured one."""
    connection = new_database()
    connection.executescript(HOUSE)
    yield connection
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == [], "a foreign key references a deleted row"
    connection.close()


@pytest.fixture
def measured(db):
    """The house after a person measured floorplan 1."""
    db.execute("UPDATE floorplan SET placement_is_provisional = 0 WHERE id = 1")
    return db


def row(db: sqlite3.Connection, sql: str) -> tuple:
    return tuple(db.execute(sql).fetchone())


def refused(db: sqlite3.Connection, sql: str) -> str:
    with pytest.raises(sqlite3.IntegrityError) as error:
        db.execute(sql)
    return str(error.value)


# -- a floorplan -----------------------------------------------------------------------------------------------------


def test_no_row_holds_a_floorplan_beside_its_place(db) -> None:
    # A place says which floorplans it is on. So a person can drag each thing to another floorplan and to another floor.
    keepers = {
        table
        for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        for key in db.execute(f"PRAGMA foreign_key_list({table})")
        if key[2] == "floorplan"
    }
    assert keepers == {
        "floorplan_ai_question",
        "floorplan_ai_read",
        "floorplan_suggestion",
        "floorplan_file",
        "floorplan_known_length",
        "floorplan_vacuum_map",
    }
    db.execute(
        "UPDATE house_object SET floor_id = 2, placed_x_m = 7, placed_y_m = 7, placed_z_m = 3.3 WHERE device_id = 1"
    )
    assert row(db, "SELECT floor_id, placed_x_m FROM house_object WHERE device_id = 1") == (2, 7.0)


def test_the_places_that_can_follow_a_floorplan_are_a_whole_list(db) -> None:
    # The engine's move of a floorplan updates the places in each of these tables. A new table with a place belongs in one of the lists.
    of_a_time = {"positioning_device_location", "accuracy_finding_answer", "floor"}
    found = set()
    for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        columns = {column[1] for column in db.execute(f"PRAGMA table_info({table})")}
        if columns & {"x_m", "placed_x_m"}:
            found.add(table)
    assert found == {*PLACES, *of_a_time}


def test_a_query_gives_the_things_on_a_floorplan(db) -> None:
    # Floorplan 1 shows x from 0 to 10 and y from 0 to 8 of floor 1. Its image is not rotated.
    inside = (
        "SELECT count(o.scanner_id), count(o.device_id), count(o.entity_id), count(*) FROM house_object o JOIN floorplan f ON f.floor_id = o.floor_id"
        " AND o.placed_x_m BETWEEN 0 AND 10 AND o.placed_y_m BETWEEN 0 AND 8 WHERE f.id = 1"
    )
    assert row(db, inside) == (2, 1, 4, 9)
    db.execute("UPDATE house_object SET placed_x_m = 12 WHERE scanner_id = 2")
    assert row(db, inside) == (1, 1, 4, 8)


def test_the_delete_of_a_floorplan_keeps_each_thing(measured) -> None:
    measured.execute(POINT)
    assert refused(measured, "DELETE FROM floorplan_image WHERE id = 1") == "FOREIGN KEY constraint failed"
    before = {table: row(measured, f"SELECT count(*) FROM {table}") for table in PLACES}
    measured.execute(DELETE_FLOORPLAN)
    assert {table: row(measured, f"SELECT count(*) FROM {table}") for table in before} == before
    assert row(measured, "SELECT placed_x_m, placed_z_m FROM house_object WHERE scanner_id = 1") == (1.0, 2.4)
    # The engine keeps the image for an undo, and the retention deletes it later.
    assert row(measured, "SELECT count(*) FROM floorplan_image") == (2,)
    measured.execute("DELETE FROM floorplan_image WHERE id = 1")


def test_a_floorplan_with_a_provisional_place_takes_no_measured_fact(db) -> None:
    measurement = (
        "INSERT INTO floorplan_known_length (floorplan_id, known_length_number, first_point_x_fraction, first_point_y_fraction, second_point_x_fraction,"
        " second_point_y_fraction, length_m) VALUES (1, 1, 0, 0, 1, 0, 9)"
    )
    assert refused(db, measurement) == "FOREIGN KEY constraint failed"
    db.execute("UPDATE floorplan SET placement_is_provisional = 0 WHERE id = 1")
    db.execute(measurement)
    db.execute(POINT)
    db.execute(DELETE_FLOORPLAN)
    assert row(
        db, "SELECT (SELECT count(*) FROM floorplan_known_length), (SELECT count(*) FROM calibration_point)"
    ) == (0, 1)


# -- a place in three dimensions ----------------------------------------------------------------------------------------

# An outline and a line are flat, and the thing that they belong to has a bottom and a top. A floorplan lies on its floor. A
# vacuum measures at one height, so a room offset has no z. An AI proposes a new placement of a floorplan.
FLAT = {
    "room_corner",
    "subzone_corner",
    "floor_component_point",
    "floorplan",
    "floorplan_suggestion_placement",
    "calibration_room_offset",
}


def test_each_place_in_the_house_has_three_numbers(db) -> None:
    flat = set()
    for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        columns = {column[1] for column in db.execute(f"PRAGMA table_info({table})")}
        for x in columns:
            if (
                x.endswith("x_m")
                and not x.startswith(("map_", "before_room_offset_"))
                and x[:-3] + "z_m" not in columns
            ):
                flat.add(table)
    assert flat == FLAT


# The column that holds a place on a floor, in each form that a table can have.
ON_A_FLOOR = {"x_m", "placed_x_m", "placed_origin_x_m", "camera_target_x_m", "offset_x_m", "bottom_z_m"}
# A rule of each of these tables refuses a place with no floor. `test_schema_rules.py` has the cases.
REFUSES_A_PLACE_WITH_NO_FLOOR = {"room", "house_object", "accuracy_finding_answer"}


def test_each_place_is_tied_to_a_floor(db) -> None:
    """A table with a place names the floor, or belongs to a row that does. The head lists each table in which a row can have no floor."""
    tables = [table for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()]
    columns = {
        table: {column[1]: column[3] for column in db.execute(f"PRAGMA table_info({table})")} for table in tables
    }
    parents = {
        table: {key[2] for key in db.execute(f"PRAGMA foreign_key_list({table})")} - {"author"} for table in tables
    }
    with_place = {table for table in tables if ON_A_FLOOR & set(columns[table])} - {"floor"}
    for table in with_place:
        assert "floor_id" in columns[table] or any("floor_id" in columns[parent] for parent in parents[table]), table
    can_lack_it = {table for table in with_place if columns[table].get("floor_id") == 0} - REFUSES_A_PLACE_WITH_NO_FLOOR
    head = re.search(
        r"-- +In these tables, a row can have no floor\. .*?:\n-- +(.*?)\n", SCHEMA.read_text(encoding="utf-8")
    )
    assert can_lack_it == set(head[1].split())


def test_everything_on_a_floor_moves_with_it(db) -> None:
    # A person lines up floor 1: one row changes, and each place in the house follows, turned around the origin of the floor.
    db.execute(POINT)
    places = """
        WITH place (thing, floor_id, x, y, z) AS (
            SELECT 'corner ' || c.id, r.floor_id, c.x_m, c.y_m, ifnull(r.bottom_z_m, 0) FROM room_corner c JOIN room r ON r.id = c.room_id
            UNION ALL SELECT 'end ' || p.id, f.floor_id, p.x_m, p.y_m, ifnull(f.bottom_z_m, 0) FROM floor_component_point p JOIN floor_component f ON f.id = p.floor_component_id
            UNION ALL SELECT 'zone ' || c.id, s.floor_id, c.x_m, c.y_m, ifnull(s.bottom_z_m, 0) FROM subzone_corner c JOIN subzone s ON s.id = c.subzone_id
            UNION ALL SELECT 'object ' || id, floor_id, placed_x_m, placed_y_m, placed_z_m FROM house_object WHERE floor_id IS NOT NULL
            UNION ALL SELECT 'plan ' || id, floor_id, placed_origin_x_m, placed_origin_y_m, 0 FROM floorplan
            UNION ALL SELECT 'point ' || id, floor_id, x_m, y_m, z_m FROM calibration_point)
        SELECT p.thing, f.id, f.placed_x_m + p.x * cos(radians(f.placed_rotation_degrees)) - p.y * sin(radians(f.placed_rotation_degrees)),
               f.placed_y_m + p.x * sin(radians(f.placed_rotation_degrees)) + p.y * cos(radians(f.placed_rotation_degrees)), f.placed_z_m + p.z
        FROM place p JOIN floor f ON f.id = p.floor_id ORDER BY p.thing"""
    before = db.execute(places).fetchall()
    assert {thing.split()[0] for thing, *_ in before} == {"corner", "end", "zone", "object", "plan", "point"}
    changes = db.total_changes
    db.execute(
        "UPDATE floor SET placed_x_m = 2, placed_y_m = -1, placed_z_m = 0.5, placed_rotation_degrees = 90 WHERE id = 1"
    )
    assert db.total_changes == changes + 1
    for (thing, floor, x, y, z), after in zip(before, db.execute(places).fetchall(), strict=True):
        assert after[:2] == (thing, floor)
        assert after[2:] == pytest.approx((2 - y, -1 + x, z + 0.5) if floor == 1 else (x, y, z)), thing


def test_the_height_of_stairs_is_the_gap_between_two_floors(db) -> None:
    db.execute("UPDATE house_object SET form_type = 'stairs' WHERE id = 2")
    db.execute("INSERT INTO house_object_stairs (house_object_id, stairs_shape, to_floor_id) VALUES (2, 'straight', 2)")
    height = (
        "SELECT upper.placed_z_m - (lower.placed_z_m + o.placed_z_m) FROM house_object o JOIN house_object_stairs s ON s.house_object_id = o.id"
        " JOIN floor lower ON lower.id = o.floor_id JOIN floor upper ON upper.id = s.to_floor_id"
    )
    assert row(db, height) == (2.8,)
    # A higher floor is one update, and the stairs are right after it.
    db.execute("UPDATE floor SET placed_z_m = 3.1 WHERE id = 2")
    assert row(db, height) == (3.1,)


# -- the size of an image, and who and when -------------------------------------------------------------------------------


def test_a_floorplan_has_the_size_of_its_image_also_where_the_file_is_missing(db) -> None:
    size = "SELECT i.width_pixels, i.height_pixels, i.image FROM floorplan f JOIN floorplan_image i ON i.id = f.floorplan_image_id WHERE f.id = 2"
    assert row(db, size) == (100, 80, None)
    assert (
        refused(db, "UPDATE floorplan SET floorplan_image_id = NULL WHERE id = 2")
        == "CHECK constraint failed: floorplan_image_fits_type"
    )


def test_the_script_takes_no_row_that_does_not_say_who_and_when() -> None:
    db = new_database(as_written=True)
    engine = db.execute("INSERT INTO author (author_type) VALUES ('engine')").lastrowid
    whole = {"name": "'Made-up room'", "created_ms": 5, "created_by": engine, "updated_ms": 5, "updated_by": engine}
    for column in [*whole][1:]:
        some = {c: v for c, v in whole.items() if c != column}
        statement = f"INSERT INTO room ({', '.join(some)}) VALUES ({', '.join(map(str, some.values()))})"
        assert refused(db, statement) == f"NOT NULL constraint failed: room.{column}"
    db.execute(f"INSERT INTO room ({', '.join(whole)}) VALUES ({', '.join(map(str, whole.values()))})")
    assert refused(db, "UPDATE room SET updated_by = 9") == "FOREIGN KEY constraint failed"
    assert refused(db, "DELETE FROM author") == "FOREIGN KEY constraint failed"
    # The engine is one author, and so is each user.
    assert (
        refused(db, "INSERT INTO author (author_type) VALUES ('engine')")
        == "UNIQUE constraint failed: index 'author_identity'"
    )


# -- a session of the AI ---------------------------------------------------------------------------------------------


@pytest.fixture
def proposed(measured):
    """A session with a read of each of the two floorplans, and a suggestion with each of two answers."""
    measured.executescript(
        """
        INSERT INTO configuration_act (id, act_type, acted_by, acted_ms) VALUES (1, 'floorplan_ai_accept', 1, 8);
        INSERT INTO floorplan_ai_session (id, session_type, first_act_id, start_ms) VALUES (1, 'stairs_and_lights', 1, 1);
        INSERT INTO floorplan_ai_read (floorplan_ai_session_id, read_number, floorplan_id, start_ms) VALUES (1, 1, 1, 1), (1, 2, 2, 1);
        INSERT INTO floorplan_suggestion (id, source_type, floorplan_ai_session_id, floorplan_id, suggestion_number, suggestion_type, found_in_read_count, x_fraction, y_fraction, basis_sha256,
                house_object_id, answer, form_type, width_m, depth_m, rotation_degrees, stairs_shape)
            VALUES (1, 'ai', 1, 1, 1, 'stairs', 1, 0.5, 0.5, printf('%064d', 0), 1, 'new', NULL, 1, 3, 0, 'straight'),
                (2, 'ai', 1, 2, 2, 'light', 1, 0.2, 0.2, printf('%064d', 0), NULL, 'wrong', 'pendant', NULL, NULL, NULL, NULL);"""
    )
    return measured


def test_the_delete_of_a_session_keeps_what_a_person_called_wrong(proposed) -> None:
    # A suggestion with another answer refuses the delete of its session.
    assert (
        refused(proposed, "DELETE FROM floorplan_ai_session")
        == "CHECK constraint failed: floorplan_suggestion_without_session_is_wrong"
    )
    proposed.execute("DELETE FROM floorplan_suggestion WHERE answer IS NOT 'wrong'")
    proposed.execute("DELETE FROM floorplan_ai_session")
    assert proposed.execute("SELECT id, floorplan_ai_session_id FROM floorplan_suggestion").fetchall() == [(2, None)]
    assert row(
        proposed, "SELECT (SELECT count(*) FROM floorplan_ai_read), (SELECT count(*) FROM configuration_act)"
    ) == (0, 1)


def test_the_delete_of_an_old_act_keeps_its_session(proposed) -> None:
    proposed.execute("DELETE FROM configuration_act")
    assert row(proposed, "SELECT id, first_act_id FROM floorplan_ai_session") == (1, None)


def test_the_delete_of_a_floorplan_deletes_what_the_ai_read_and_proposed_on_it(proposed) -> None:
    proposed.execute(DELETE_FLOORPLAN)
    assert proposed.execute("SELECT read_number FROM floorplan_ai_read").fetchall() == [(2,)]
    assert proposed.execute("SELECT id FROM floorplan_suggestion").fetchall() == [(2,)]


def test_a_suggestion_has_the_facts_of_its_own_type_alone(proposed) -> None:
    placement = (
        "INSERT INTO floorplan_suggestion_placement (floorplan_suggestion_id, placed_origin_x_m, placed_origin_y_m, placed_width_m, placed_depth_m,"
        " placed_rotation_degrees, placed_shear_degrees) VALUES (1, 0, 0, 10, 8, 90, 0)"
    )
    assert refused(proposed, placement) == "FOREIGN KEY constraint failed"
    point = "INSERT INTO floorplan_suggestion_point (floorplan_suggestion_id, suggestion_type, line_position, x_fraction, y_fraction) VALUES (1, 'door', 0, 0.5, 0.5)"
    assert refused(proposed, point) == "FOREIGN KEY constraint failed"
    assert refused(proposed, "UPDATE floorplan_suggestion SET suggestion_type = 'railing' WHERE id = 1").startswith(
        "CHECK constraint failed: floorplan_suggestion_"
    )


def test_a_wrong_railing_outlives_the_suggested_stairs_that_it_stands_beside(proposed) -> None:
    proposed.executescript("""
        INSERT INTO floorplan_suggestion (id, source_type, floorplan_ai_session_id, floorplan_id, suggestion_number, suggestion_type, found_in_read_count, x_fraction, y_fraction, basis_sha256,
                stairs_suggestion_id, answer, wrong_reason)
            VALUES (3, 'ai', 1, 1, 3, 'railing', 1, 0.5, 0.5, printf('%064d', 0), 1, 'wrong', 'nothing_there');
        DELETE FROM floorplan_suggestion WHERE answer IS NOT 'wrong';
        DELETE FROM floorplan_ai_session;""")
    assert row(
        proposed,
        "SELECT floorplan_ai_session_id, stairs_suggestion_id, wrong_reason FROM floorplan_suggestion WHERE id = 3",
    ) == (None, None, "nothing_there")


def test_a_read_that_failed_keeps_the_part_that_the_ai_gave(proposed) -> None:
    proposed.execute(
        "UPDATE floorplan_ai_read SET end_ms = 9, ai_answer = '{}', failure_code = 'timeout' WHERE read_number = 1"
    )
    proposed.execute("UPDATE floorplan_ai_read SET end_ms = 9, failure_code = 'timeout' WHERE read_number = 2")


def test_only_a_session_that_lines_up_floorplans_asks_a_question(proposed) -> None:
    question = "INSERT INTO floorplan_ai_question (floorplan_ai_session_id, question_number, floorplan_id, question_type, other_floorplan_id) VALUES ({}, 1, 1, 'same_corners', 2)"
    assert refused(proposed, question.format(1)) == "FOREIGN KEY constraint failed"
    proposed.execute("INSERT INTO floorplan_ai_session (id, session_type, start_ms) VALUES (2, 'line_up', 1)")
    proposed.execute(question.format(2))


def test_a_suggestion_outlives_the_door_that_it_became(proposed) -> None:
    proposed.executescript("""
        INSERT INTO floor_component (id, floor_id, floor_component_type, top_z_m) VALUES (91, 1, 'door', 2.1);
        INSERT INTO floorplan_suggestion (id, source_type, floorplan_ai_session_id, floorplan_id, suggestion_number, suggestion_type, found_in_read_count, x_fraction, y_fraction, basis_sha256,
                floor_component_id, answer)
            VALUES (4, 'ai', 1, 1, 4, 'door', 2, 0.5, 0.5, printf('%064d', 0), 91, 'new');
        DELETE FROM floor_component WHERE id = 91;""")
    assert row(proposed, "SELECT floor_component_id, answer FROM floorplan_suggestion WHERE id = 4") == (None, "new")


def test_the_rooms_and_the_furniture_of_a_file_are_suggestions_with_no_session(db) -> None:
    db.executescript("""
        INSERT INTO floorplan_suggestion (id, source_type, floorplan_id, suggestion_number, suggestion_type, x_fraction, y_fraction, source_name, height_m, form_type, width_m, depth_m, rotation_degrees)
            VALUES (1, 'file', 2, 1, 'room', 0.5, 0.5, 'Made-up room', 2.5, NULL, NULL, NULL, NULL), (2, 'file', 2, 2, 'furniture', 0.2, 0.2, NULL, NULL, 'sofa', 2, 1, 90);
        INSERT INTO floorplan_suggestion_point (floorplan_suggestion_id, suggestion_type, line_position, x_fraction, y_fraction) VALUES (1, 'room', 0, 0, 0), (1, 'room', 1, 1, 0), (1, 'room', 2, 1, 1);
        UPDATE floorplan_suggestion SET room_id = 1, answer = 'change' WHERE id = 1;
        UPDATE floorplan_suggestion SET house_object_id = 2, answer = 'new' WHERE id = 2;""")
    again = (
        "INSERT INTO floorplan_suggestion (source_type, floorplan_id, suggestion_number, suggestion_type, x_fraction, y_fraction)"
        " VALUES ('file', 2, 1, 'room', 0.1, 0.1)"
    )
    assert (
        refused(db, again)
        == "UNIQUE constraint failed: floorplan_suggestion.floorplan_id, floorplan_suggestion.suggestion_number"
    )
    # A person deletes the sofa later. The suggestion keeps its answer, so the viewer does not show it again.
    db.execute("DELETE FROM house_object WHERE id = 2")
    assert row(db, "SELECT house_object_id, answer FROM floorplan_suggestion WHERE id = 2") == (None, "new")


def test_a_suggestion_outlives_the_stairs_that_it_became(proposed) -> None:
    proposed.execute("DELETE FROM house_object WHERE id = 1")
    assert row(proposed, "SELECT house_object_id, answer FROM floorplan_suggestion WHERE id = 1") == (None, "new")


# -- a device ----------------------------------------------------------------------------------------------------------


@pytest.fixture
def identified(db):
    """Device 1 has each kind of identifier, and rows of other parts reference it."""
    db.executescript(
        """
        INSERT INTO identifier_address (id, address, device_id, device_proof, device_proven_ms, first_heard_ms, last_heard_ms) VALUES (1, '5A:5A:5A:00:00:01', 1, 'first_address', 1, 1, 1);
        INSERT INTO identifier_address (id, address, first_heard_ms, last_heard_ms) VALUES (2, '5A:5A:5A:00:00:02', 1, 1), (3, '5A:5A:5A:00:00:03', 1, 1);
        INSERT INTO identifier_address_guess (identifier_address_id, device_id, guess_rule, confirmed_by_user, tag_near_owner) VALUES (2, 1, 'findmy', 0, 1), (3, 2, 'address_rotation', 1, NULL);
        INSERT INTO identifier_advertised_identity (id, identity_type, uuid, major, minor) VALUES (1, 'ibeacon', '00000000-0000-0000-0000-000000000000', 1, 1);
        INSERT INTO identifier_advertised_identity_device (identifier_advertised_identity_id, device_id, takes_changing_addresses) VALUES (1, 1, 0);
        INSERT INTO identifier_entity (entity_id, device_id) VALUES (3, 1);
        INSERT INTO notification_rule (device_id, notifies_on_arrival) VALUES (1, 1);
        INSERT INTO notification_rule_room (device_id, room_id) VALUES (1, 1);
        INSERT INTO calibration_point (id, x_m, y_m, measured_ms, creation_method, calibration_sender_id) VALUES (1, 1, 1, 1, 'stationary_beacon', 1), (2, 1, 1, 1, 'spot', 1);
        INSERT INTO presence_automation (id, trigger_event, device_id, entity_action, entity_id, entity_domain) VALUES (1, 'arrival', 1, 'turn_on', 2, 'light'), (2, 'arrival', 2, 'turn_on', 2, 'light');
        INSERT INTO positioning_room_span (device_id, start_ms, end_ms, room_id, start_reason) VALUES (1, 1, 2, 1, 'arrival');"""
    )
    return db


# Each kind of row that the engine deletes or clears by its name before it deletes device 1.
STEPS_OF_A_DEVICE = [
    "UPDATE identifier_address SET device_id = NULL, device_proof = NULL, device_proven_ms = NULL WHERE device_id = 1",
    "DELETE FROM notification_rule WHERE device_id = 1",
    "DELETE FROM identifier_identity_resolving_key WHERE device_id = 1",
    "DELETE FROM presence_automation WHERE device_id = 1",
    "DELETE FROM house_object WHERE device_id = 1",
    "DELETE FROM viewer_director_subject WHERE device_id = 1",
    "DELETE FROM client_locate_carried_device WHERE device_id = 1",
    "DELETE FROM positioning_room_span WHERE device_id = 1",
    "DELETE FROM positioning_device_location WHERE device_id = 1",
]


def test_a_persons_work_and_the_history_refuse_the_delete_of_a_device(identified) -> None:
    db = identified
    db.executescript("""
        INSERT INTO identifier_identity_resolving_key (device_id, identity_resolving_key, phone_name) VALUES (1, '00000000000000000000000000000001', 'Made-up phone');
        INSERT INTO person (id, entity_id) VALUES (1, 6);
        UPDATE device SET person_id = 1 WHERE id = 1;
        INSERT INTO viewer_director_subject (list_position, device_id, trigger_event) VALUES (0, 1, 'arrival');
        INSERT INTO client_locate_carried_device (used_by, device_id) VALUES (1, 1);
        INSERT INTO positioning_device_location (device_id, solved_ms, room_id) VALUES (1, 1, 1);""")
    for step in STEPS_OF_A_DEVICE:
        assert refused(db, "DELETE FROM device WHERE id = 1") == "FOREIGN KEY constraint failed", step
        assert db.execute(step).rowcount == 1, step
    db.execute("DELETE FROM device WHERE id = 1")


def test_the_delete_of_a_person_keeps_the_devices_with_no_person(identified) -> None:
    db = identified
    db.executescript("""
        INSERT INTO person (id, entity_id) VALUES (1, 6);
        UPDATE device SET person_id = 1;
        INSERT INTO person_figure VALUES (1, 'editor', 'simple', 1.75, 'medium', 'short', 0, 0, 0, 'hoodie', 'shorts',
            '#3a2a1a', '#c8956d', '#5b3a26', '#224466', '#333333', '#2b2b2f', 1, 1, 1, 1);
        DELETE FROM person;""")
    assert db.execute("SELECT DISTINCT person_id FROM device").fetchall() == [(None,)]
    assert row(db, "SELECT count(*) FROM person_figure") == (0,)


def test_the_delete_of_a_device_deletes_its_parts_and_keeps_the_rest(identified) -> None:
    db = identified
    for step in STEPS_OF_A_DEVICE:
        db.execute(step)
    db.execute(
        "DELETE FROM calibration_point WHERE creation_method = 'stationary_beacon' AND calibration_sender_id = (SELECT id FROM calibration_sender WHERE device_id = 1)"
    )
    db.execute("DELETE FROM device WHERE id = 1")
    # The engine keeps its address with no proof. The delete also deletes the guess for the device, and not the other guess.
    assert row(db, "SELECT device_id, device_proof, device_proven_ms FROM identifier_address WHERE id = 1") == (
        None,
        None,
        None,
    )
    assert db.execute("SELECT device_id FROM identifier_address_guess").fetchall() == [(2,)]
    # The identity stays with no device until the retention deletes it, so that an undo can give it back.
    assert row(
        db,
        "SELECT (SELECT count(*) FROM identifier_advertised_identity), (SELECT count(*) FROM identifier_advertised_identity_device)",
    ) == (1, 0)
    assert row(
        db, "SELECT (SELECT count(*) FROM notification_rule_room), (SELECT count(*) FROM identifier_entity)"
    ) == (0, 0)
    # An automatic point is the device's own. A point that a person created keeps its sender, which has no device now.
    assert db.execute("SELECT id, calibration_sender_id FROM calibration_point").fetchall() == [(2, 1)]
    assert db.execute("SELECT id, device_id FROM calibration_sender").fetchall() == [(1, None)]
    assert db.execute("SELECT id, device_id FROM presence_automation").fetchall() == [(2, 2)]
    assert row(db, "SELECT count(*) FROM positioning_room_span") == (0,)


# The spans of device 1 and of the one that was merged into it. From the merged one, a reader takes the times with no span of
# device 1.
SPANS_OF_A_MERGE = """
    WITH kept AS (SELECT start_ms, end_ms, room_id FROM positioning_room_span WHERE device_id = 1),
         edges AS (SELECT start_ms AS at FROM positioning_room_span WHERE device_id IN (1, 2) UNION SELECT end_ms FROM positioning_room_span WHERE device_id IN (1, 2)),
         pieces AS (SELECT at AS start_ms, lead(at) OVER (ORDER BY at) AS end_ms FROM edges)
    SELECT p.start_ms, p.end_ms, ifnull((SELECT k.room_id FROM kept AS k WHERE k.start_ms <= p.start_ms AND k.end_ms >= p.end_ms), m.room_id)
    FROM pieces AS p LEFT JOIN positioning_room_span AS m ON m.device_id = 2 AND m.start_ms <= p.start_ms AND m.end_ms >= p.end_ms
    WHERE p.end_ms IS NOT NULL ORDER BY 1"""


def test_a_reader_takes_the_spans_of_a_merged_device_where_the_kept_one_has_none(db) -> None:
    db.executescript(
        """
        UPDATE device SET merged_into = 1 WHERE id = 2;
        INSERT INTO positioning_room_span (device_id, start_ms, end_ms, room_id, start_reason) VALUES (1, 10, 20, 1, 'arrival'), (2, 5, 30, 2, 'arrival');"""
    )
    assert db.execute(SPANS_OF_A_MERGE).fetchall() == [(5, 10, 2), (10, 20, 1), (20, 30, 2)]


def test_the_newest_span_with_a_room_gives_the_last_room(db) -> None:
    db.executescript(
        """
        INSERT INTO positioning_room_span (device_id, start_ms, end_ms, room_id, start_reason)
            VALUES (1, 1, 4, 2, 'arrival'), (1, 4, 6, 1, 'room_change'), (1, 6, 8, NULL, 'room_change'), (2, 1, 3, 1, 'arrival');"""
    )
    last = (
        "SELECT room_id, end_ms FROM positioning_room_span AS s JOIN device AS d ON d.id = s.device_id WHERE s.device_id = 1 AND room_id IS NOT NULL"
        " AND end_ms > ifnull(d.last_room_cleared_ms, 0) ORDER BY start_ms DESC LIMIT 1"
    )
    assert row(db, last) == (1, 6)
    # The retention keeps that span of each device, however old it is.
    db.execute(
        "DELETE FROM positioning_room_span AS h WHERE end_ms < 100 AND start_ms IS NOT"
        " (SELECT max(start_ms) FROM positioning_room_span WHERE device_id = h.device_id AND room_id IS NOT NULL)"
    )
    assert db.execute("SELECT device_id, start_ms FROM positioning_room_span ORDER BY 1").fetchall() == [(1, 4), (2, 1)]
    # A person clears the last room, and the history keeps the span.
    db.execute("UPDATE device SET last_room_cleared_ms = 9 WHERE id = 1")
    assert db.execute(last).fetchall() == []
    assert row(db, "SELECT count(*) FROM positioning_room_span WHERE device_id = 1") == (1,)


def test_the_newest_row_of_the_history_says_where_a_device_was_last(identified) -> None:
    identified.executescript(
        """
        INSERT INTO positioning_device_location (device_id, solved_ms, room_id, room_confidence_fraction) VALUES (1, 1, 1, 0.5), (1, 5, 2, 0.8725), (1, 3, 1, 0.5), (2, 1, 1, 0.5);"""
    )
    last = "SELECT solved_ms, room_id, room_confidence_fraction FROM positioning_device_location WHERE device_id = 1 ORDER BY solved_ms DESC LIMIT 1"
    # The engine rounds nothing, so the confidence keeps its fraction.
    assert row(identified, last) == (5, 2, 0.8725)
    # The key gives the row with no scan of the table.
    assert "SEARCH" in row(identified, "EXPLAIN QUERY PLAN " + last)[3]
    # The retention deletes each older row and keeps the newest one of each device, however old it is.
    identified.execute(
        "DELETE FROM positioning_device_location AS h WHERE solved_ms < 100"
        " AND solved_ms < (SELECT max(solved_ms) FROM positioning_device_location WHERE device_id = h.device_id)"
    )
    assert identified.execute("SELECT device_id, solved_ms FROM positioning_device_location ORDER BY 1").fetchall() == [
        (1, 5),
        (2, 1),
    ]


# What makes a device known, in the row of the device itself.
@pytest.mark.parametrize(
    "fact",
    [
        "name = 'Keys'",
        "tracking_choice = 'followed'",
        "tracking_choice = 'ignored'",
        "stationary = 1",
        "guest_tag = 1",
        "switches_room_lights = 0",
        "alone_in_beacon_report = 1",
        "rssi_at_1m_dbm = -59",
        "expected_room_id = 1",
        "identity_resolving_key_notice_dismissed = 1",
        "person_id = 1",
        "vacuum_id = 1",
    ],
)
def test_a_fact_of_a_person_makes_a_device_known(db, fact) -> None:
    db.executescript(
        "INSERT INTO device (id) VALUES (9); INSERT INTO person (id, entity_id) VALUES (1, 6);"
        "INSERT INTO vacuum (id, list_position, network_address) VALUES (1, 0, 'one.made.up');"
    )
    known = "SELECT count(*) FROM device_known WHERE id = 9"
    assert row(db, known) == (0,)
    db.execute(f"UPDATE device SET {fact} WHERE id = 9")
    assert row(db, known) == (1,)


def test_the_known_devices_are_the_ones_that_a_row_of_a_person_references(db) -> None:
    (view,) = row(db, "SELECT sql FROM sqlite_master WHERE name = 'device_known'")
    # The engine itself clears or deletes these before it deletes a device by itself.
    own = {"identifier_address", "positioning_device_location", "positioning_room_span"}
    holders = {
        table
        for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        for key in db.execute(f"PRAGMA foreign_key_list({table})")
        if key[2] == "device" and key[6] == "RESTRICT"
    }
    # A sender keeps its points when its device is deleted, so its foreign key clears itself. Its device is known all the same.
    assert set(re.findall(r"FROM (\w+)", view)) - {"device"} == holders - own - {"device"} | {"calibration_sender"}
    # Another row of `device` holds one too: a device into which another one was merged is known, and the merged one is not.
    db.executescript("INSERT INTO device (id) VALUES (8); INSERT INTO device (id, merged_into) VALUES (9, 8);")
    assert db.execute("SELECT id FROM device_known WHERE id > 7").fetchall() == [(8,)]
    assert refused(db, "DELETE FROM device WHERE id = 8") == "FOREIGN KEY constraint failed"


@pytest.mark.parametrize(
    ("table", "key", "child", "setup"),
    [
        (
            "notification_rule",
            "device_id",
            "notification_rule_room",
            "INSERT INTO notification_rule (device_id, notifies_on_arrival) VALUES (2, 1); INSERT INTO notification_rule_room (device_id, room_id) VALUES (2, 1), (2, 2);",
        ),
        (
            "notification_rule",
            "device_id",
            "notification_rule_recipient",
            "INSERT INTO notification_recipient (id, home_assistant_notify_action) VALUES (1, 'notify.one'), (2, 'notify.two');"
            " INSERT INTO notification_rule (device_id) VALUES (2); INSERT INTO notification_rule_recipient (device_id, notification_recipient_id) VALUES (2, 1), (2, 2);",
        ),
        (
            "light_room_rule",
            "room_id",
            "light_room_rule_entity",
            "INSERT INTO light_room_rule (room_id) VALUES (2); INSERT INTO light_room_rule_entity (room_id, entity_id, entity_domain) VALUES (2, 1, 'light'), (2, 2, 'light');",
        ),
    ],
)
def test_a_merge_gives_a_row_with_its_own_rows_to_the_kept_thing(db, table, key, child, setup) -> None:
    db.executescript(setup)
    db.execute(f"UPDATE {table} SET {key} = 1 WHERE {key} = 2")
    assert db.execute(f"SELECT DISTINCT {key} FROM {child}").fetchall() == [(1,)]
    assert row(db, f"SELECT count(*) FROM {child}") == (2,)


def test_a_proof_deletes_a_guess(identified) -> None:
    identified.execute(
        "UPDATE identifier_address SET device_id = 2, device_proof = 'ibeacon', device_proven_ms = 5 WHERE id = 3"
    )
    assert identified.execute("SELECT identifier_address_id FROM identifier_address_guess").fetchall() == [(2,)]


# -- the foreign keys between the parts ----------------------------------------------------------------------------------


def test_a_row_that_switches_an_entity_cannot_have_another_domain_than_the_entity(db) -> None:
    # Entity 3 is a binary sensor, and each row says that it is a light. So no such row can hide a lock behind another word.
    db.executescript(
        "INSERT INTO light_room_rule (room_id) VALUES (1); INSERT INTO light_day_curve (id) VALUES (1); INSERT INTO light_group (id, name, light_day_curve_id) VALUES (1, 'Team', 1);"
    )
    for statement in (
        "INSERT INTO presence_automation (device_id, trigger_event, entity_action, entity_id, entity_domain) VALUES (1, 'arrival', 'turn_on', 3, 'light')",
        "INSERT INTO light_room_rule_entity (room_id, entity_id, entity_domain) VALUES (1, 3, 'light')",
        "UPDATE light_group SET wall_control_id = 3, wall_control_domain = 'switch'",
        "INSERT INTO light_group_member (light_group_id, entity_id, entity_domain, member_role) VALUES (1, 3, 'light', 'full')",
        "INSERT INTO entity_house_job (house_job, entity_id, entity_domain) VALUES ('weather', 3, 'weather')",
    ):
        assert refused(db, statement) == "FOREIGN KEY constraint failed", statement


def test_a_stay_that_runs_has_a_guest_tag_alone(db) -> None:
    db.execute("UPDATE device SET guest_tag = 1 WHERE id = 1")
    stay = "INSERT INTO guest_stay (id, device_id, name, start_ms) VALUES (1, {}, 'Made-up guest', 1)"
    assert refused(db, stay.format(2)) == "FOREIGN KEY constraint failed"
    db.execute(stay.format(1))
    assert refused(db, "UPDATE guest_stay SET device_id = 2") == "FOREIGN KEY constraint failed"
    assert refused(db, "UPDATE device SET guest_tag = 0 WHERE id = 1") == "FOREIGN KEY constraint failed"
    # After the stay, an update can clear the mark of the device, and the stay cannot run again without it.
    assert refused(db, "DELETE FROM device WHERE id = 1") in (
        "FOREIGN KEY constraint failed",
        "CHECK constraint failed: guest_stay_running_has_device",
    )
    db.execute("UPDATE guest_stay SET end_ms = 9, end_reason = 'user'")
    db.execute("UPDATE device SET guest_tag = 0 WHERE id = 1")
    again = "UPDATE guest_stay SET end_ms = NULL, end_reason = NULL"
    assert refused(db, again) == "FOREIGN KEY constraint failed"


def test_the_report_of_an_ended_stay_outlives_its_tag_and_the_history(db) -> None:
    db.executescript("""
        UPDATE device SET guest_tag = 1 WHERE id = 1;
        INSERT INTO room (id, name, retired_ms) VALUES (3, 'Made-up old room', 1);
        INSERT INTO guest_stay (id, device_id, name, start_ms, end_ms, end_reason) VALUES (1, 1, 'Made-up guest', 1, 90, 'user');
        INSERT INTO guest_stay_off_limits_room (guest_stay_id, room_id) VALUES (1, 3);
        INSERT INTO guest_stay_room_span (id, guest_stay_id, room_id, start_ms, end_ms, start_reason)
            VALUES (1, 1, 1, 10, 20, 'arrival'), (2, 1, 3, 20, 24, 'room_change'), (3, 1, 1, 60, 75, 'arrival');
        INSERT INTO guest_stay_notification (guest_stay_room_span_id, notification_type, created_ms) VALUES (1, 'arrival', 10), (2, 'off_limits_room', 23), (2, 'departure', 29);
        DELETE FROM house_object WHERE device_id = 1;
        DELETE FROM device WHERE id = 1;""")
    # The rows give the whole report: the first arrival, the last departure, each time out and back, and the time in each room.
    assert row(
        db,
        "SELECT device_id, (SELECT min(start_ms) FROM guest_stay_room_span), (SELECT max(end_ms) FROM guest_stay_room_span) FROM guest_stay",
    ) == (None, 10, 75)
    away = (
        "SELECT departure, return FROM (SELECT lag(end_ms) OVER (ORDER BY start_ms) departure, start_ms return, start_reason FROM guest_stay_room_span)"
        " WHERE start_reason = 'arrival' AND departure IS NOT NULL"
    )
    assert db.execute(away).fetchall() == [(24, 60)]
    times = "SELECT r.name, sum(t.end_ms - t.start_ms) FROM guest_stay_room_span t JOIN room r ON r.id = t.room_id GROUP BY r.id ORDER BY 2 DESC"
    assert db.execute(times).fetchall() == [("Kitchen", 25), ("Made-up old room", 4)]
    # The alert references the exact time in the room. The delete of the room from the list keeps it.
    db.execute("DELETE FROM guest_stay_off_limits_room")
    alert = "SELECT t.start_ms, t.end_ms, r.name FROM guest_stay_notification a JOIN guest_stay_room_span t ON t.id = a.guest_stay_room_span_id JOIN room r ON r.id = t.room_id WHERE a.notification_type = 'off_limits_room'"
    assert db.execute(alert).fetchall() == [(20, 24, "Made-up old room")]
    # A person deletes the stay.
    db.execute("DELETE FROM guest_stay")
    assert row(
        db, "SELECT (SELECT count(*) FROM guest_stay_room_span), (SELECT count(*) FROM guest_stay_notification)"
    ) == (0, 0)


def test_an_old_stay_keeps_what_the_pre_engine_version_counted(db) -> None:
    db.executescript(
        """
        UPDATE device SET guest_tag = 1 WHERE id = 1;
        INSERT INTO guest_stay (id, device_id, name, start_ms, end_ms, end_reason) VALUES (1, 1, 'Made-up guest', 1, 90, 'user');
        INSERT INTO guest_stay_pre_engine_total (guest_stay_id, first_arrival_ms, last_departure_ms, return_count, departure_count, notification_count) VALUES (1, 5, 80, 2, 3, 4);
        INSERT INTO guest_stay_pre_engine_total_room (guest_stay_id, room_id, duration_ms) VALUES (1, 1, 40), (1, 2, 20);"""
    )
    assert row(
        db,
        "SELECT first_arrival_ms, last_departure_ms, return_count, departure_count, notification_count FROM guest_stay_pre_engine_total",
    ) == (5, 80, 2, 3, 4)
    db.execute("DELETE FROM guest_stay")
    assert row(
        db,
        "SELECT (SELECT count(*) FROM guest_stay_pre_engine_total), (SELECT count(*) FROM guest_stay_pre_engine_total_room)",
    ) == (0, 0)


def test_two_vacuums_in_use_have_two_tags(db) -> None:
    db.execute(
        "INSERT INTO vacuum (id, list_position, network_address) VALUES (1, 0, 'one.made.up'), (2, 1, 'two.made.up')"
    )
    db.execute("UPDATE device SET vacuum_id = 1 WHERE id = 1")
    assert refused(db, "UPDATE device SET vacuum_id = 1 WHERE id = 2") == "UNIQUE constraint failed: device.vacuum_id"
    db.execute("UPDATE device SET vacuum_id = 2 WHERE id = 2")
    # A device is on one vacuum only, because its row has one column for it.
    db.execute("DELETE FROM vacuum WHERE id = 2")
    assert row(db, "SELECT vacuum_id FROM device WHERE id = 2") == (None,)


def test_a_room_can_have_no_floor_until_a_person_draws_it(db) -> None:
    db.execute("INSERT INTO room (id, name, home_assistant_area_id) VALUES (3, 'Garage', 'garage')")
    assert (
        refused(db, "UPDATE room SET outline_creation_method = 'drawn', outline_shape = 'polygon' WHERE id = 3")
        == "CHECK constraint failed: room_outline_needs_floor"
    )
    db.execute(
        "UPDATE room SET floor_id = 1, outline_creation_method = 'drawn', outline_shape = 'polygon' WHERE id = 3"
    )


def test_a_wled_light_stays_until_it_has_its_own_sync_configuration_again(db) -> None:
    db.executescript("""
        INSERT INTO light_wled (id, mac_address, wled_sync_controls) VALUES (1, '5A:5A:5A:00:00:21', 0);
        INSERT INTO light_wled_original_sync (light_wled_id, sync_configuration) VALUES (1, '{}');""")
    assert refused(db, "DELETE FROM light_wled") == "FOREIGN KEY constraint failed"
    db.executescript("DELETE FROM light_wled_original_sync; DELETE FROM light_wled;")


def test_a_recipient_is_one_place_and_each_place_is_one_recipient(db) -> None:
    db.execute("INSERT INTO entity (id, home_assistant_entity_id) VALUES (7, 'notify.made_up_phone')")
    db.execute(
        "INSERT INTO notification_recipient (id, notify_entity_id, notify_entity_domain) VALUES (1, 7, 'notify')"
    )
    both = "UPDATE notification_recipient SET home_assistant_notify_action = 'notify.x'"
    assert refused(db, both) == "CHECK constraint failed: notification_recipient_has_one_way"
    again = "INSERT INTO notification_recipient (notify_entity_id, notify_entity_domain) VALUES (7, 'notify')"
    assert refused(db, again) == "UNIQUE constraint failed: notification_recipient.notify_entity_id"
    # Entity 2 is a light, and the row says that it is a notify entity.
    assert refused(db, "UPDATE notification_recipient SET notify_entity_id = 2") == "FOREIGN KEY constraint failed"


def test_a_recipient_stays_while_a_rule_or_a_stay_sends_to_it(db) -> None:
    db.executescript("""
        INSERT INTO notification_recipient (id, home_assistant_notify_action) VALUES (1, 'notify.one'), (2, 'notify.two');
        INSERT INTO notification_rule (device_id, notifies_on_arrival) VALUES (1, 1);
        INSERT INTO notification_rule_recipient (device_id, notification_recipient_id) VALUES (1, 1), (1, 2);
        INSERT INTO guest_stay (id, name, start_ms, end_ms, end_reason) VALUES (1, 'Made-up guest', 1, 90, 'user');
        INSERT INTO guest_stay_recipient (guest_stay_id, notification_recipient_id) VALUES (1, 2);""")
    assert refused(db, "DELETE FROM notification_recipient WHERE id = 1") == "FOREIGN KEY constraint failed"
    db.execute("DELETE FROM notification_rule")
    db.execute("DELETE FROM notification_recipient WHERE id = 1")
    assert refused(db, "DELETE FROM notification_recipient WHERE id = 2") == "FOREIGN KEY constraint failed"
    db.execute("DELETE FROM guest_stay")
    db.execute("DELETE FROM notification_recipient WHERE id = 2")


def test_the_old_key_of_a_device_goes_with_the_device(db) -> None:
    db.executescript(
        "INSERT INTO device (id) VALUES (9); INSERT INTO upgrade_automation_key (key_type, pre_engine_key, device_id) VALUES ('event', 'made_up_key', 9);"
    )
    assert (
        refused(
            db,
            "INSERT INTO upgrade_automation_key (key_type, pre_engine_key, device_id) VALUES ('attribute', 'made_up_key', 99)",
        )
        == "FOREIGN KEY constraint failed"
    )
    db.execute("DELETE FROM device WHERE id = 9")
    assert row(db, "SELECT count(*) FROM upgrade_automation_key") == (0,)


def test_the_bridge_computes_the_old_id_of_a_distance_sensor_from_two_keys(db) -> None:
    db.executescript(
        """
        INSERT INTO device (id) VALUES (9);
        INSERT INTO scanner (id, feed_type, feed_source_id) VALUES (9, 'espresense', 'made_up_scanner');
        INSERT INTO upgrade_bridge_key (thing_type, pre_engine_key, device_id) VALUES ('device', 'made_up_key', 9);
        INSERT INTO upgrade_bridge_key (thing_type, pre_engine_key, scanner_id) VALUES ('scanner', 'made_up_key', 9);"""
    )
    assert refused(
        db, "INSERT INTO upgrade_bridge_key (thing_type, pre_engine_key, device_id) VALUES ('device', 'made_up_key', 1)"
    ).startswith("UNIQUE constraint failed")
    assert (
        refused(
            db,
            "INSERT INTO upgrade_bridge_key (thing_type, pre_engine_key, vacuum_id) VALUES ('vacuum', 'made_up_key', 99)",
        )
        == "FOREIGN KEY constraint failed"
    )
    pairs = """SELECT d.pre_engine_key || '__dist__' || s.pre_engine_key, d.device_id, s.scanner_id
        FROM upgrade_bridge_key d JOIN upgrade_bridge_key s ON s.thing_type = 'scanner' WHERE d.thing_type = 'device'"""
    assert row(db, pairs) == ("made_up_key__dist__made_up_key", 9, 9)
    db.execute("DELETE FROM device WHERE id = 9")
    assert row(db, "SELECT group_concat(thing_type) FROM upgrade_bridge_key") == ("scanner",)


def test_the_house_has_one_standard_curve_and_a_group_needs_a_curve(db) -> None:
    db.execute("INSERT INTO light_day_curve (id) VALUES (1)")
    assert "light_day_curve_standard" in refused(db, "INSERT INTO light_day_curve (id) VALUES (2)")
    db.execute("INSERT INTO light_group (name, light_day_curve_id) VALUES ('Team', 1)")
    assert (
        refused(db, "INSERT INTO light_group (name) VALUES ('Team 2')")
        == "NOT NULL constraint failed: light_group.light_day_curve_id"
    )


def test_two_devices_can_send_one_eddystone_uid_only_after_a_proof(db) -> None:
    db.execute(
        f"INSERT INTO identifier_advertised_identity (id, identity_type, namespace, instance) VALUES (1, 'eddystone', '{'0' * 20}', '{'0' * 12}')"
    )
    device = "INSERT INTO identifier_advertised_identity_device (identifier_advertised_identity_id, device_id) VALUES (1, {})"
    db.execute(device.format(1))
    assert refused(db, device.format(2)) == "an identity with no proof has one device"
    db.execute("UPDATE identifier_advertised_identity SET shared = 1")
    db.execute(device.format(2))


def test_two_topics_that_differ_by_the_letter_case_alone_are_two_scanners(db) -> None:
    scanner = "INSERT INTO scanner (feed_type, feed_source_id) VALUES ('tasmota', '{}')"
    db.execute(scanner.format("Kitchen"))
    db.execute(scanner.format("kitchen"))
    assert (
        refused(db, scanner.format("kitchen")) == "UNIQUE constraint failed: scanner.feed_type, scanner.feed_source_id"
    )


def test_an_answer_about_a_room_goes_with_the_room(db) -> None:
    db.execute("INSERT INTO room (id, name) VALUES (8, 'Cellar'), (9, 'Attic')")
    db.execute(
        "INSERT INTO accuracy_finding_answer (answer, finding_type, room_id, other_room_id) VALUES ('ignore', 'open_edge', 8, 9)"
    )
    db.execute("DELETE FROM room WHERE id = 9")
    assert row(db, "SELECT count(*) FROM accuracy_finding_answer") == (0,)


def test_an_event_of_a_device_starts_one_action_on_an_entity(db) -> None:
    automation = "INSERT INTO presence_automation (device_id, trigger_event, entity_action, entity_id, entity_domain) VALUES (1, 'arrival', '{}', 2, 'light')"
    db.execute(automation.format("turn_on"))
    assert refused(db, automation.format("turn_off")).startswith(
        "UNIQUE constraint failed: presence_automation.device_id"
    )


def test_each_user_has_one_device_that_they_carry_on_the_locate_screen(db) -> None:
    db.execute(
        "INSERT INTO author (id, author_type, home_assistant_user_id, name) VALUES (2, 'user', 'made-up-user-2', 'Second made-up person')"
    )
    choice = "INSERT INTO client_locate_carried_device (used_by, device_id) VALUES "
    db.execute(choice + "(1, 1), (2, 2)")
    assert refused(db, choice + "(2, 1)") == "UNIQUE constraint failed: client_locate_carried_device.used_by"
    # An AI that acts for a user is another author, and it carries no device.
    db.execute("INSERT INTO author (id, author_type, home_assistant_user_id) VALUES (3, 'ai', 'made-up-user-2')")
    assert refused(db, choice + "(3, 1)") == "FOREIGN KEY constraint failed"


def test_a_delete_of_a_walk_deletes_its_points_and_its_scores_and_no_other_point(db) -> None:
    db.executescript("""
        INSERT INTO calibration_walk (id, walk_type, room_id) VALUES (1, 'room', 1), (2, 'camera', NULL);
        INSERT INTO calibration_point (id, floor_id, x_m, y_m, z_m, measured_ms, calibration_sender_id, creation_method, calibration_walk_id)
            VALUES (1, 1, 1, 1, 1, 1, 1, 'walk', 1), (2, 1, 1, 1, 1.2, 1, 1, 'walk', 2), (3, 2, 1, 1, 4, 1, 1, 'walk', 2), (4, 1, 1, 1, 1, 1, 1, 'spot', NULL);
        INSERT INTO accuracy_calibration_score (calibration_walk_id, test_moment, test_method, test_spot_count, correct_room_count)
            VALUES (1, 'after', 'nearest_points', 5, 4), (2, 'after', 'nearest_points', 5, 5);
        DELETE FROM calibration_walk WHERE id = 2;""")
    assert db.execute("SELECT id FROM calibration_point ORDER BY id").fetchall() == [(1,), (4,)]
    assert db.execute("SELECT calibration_walk_id FROM accuracy_calibration_score").fetchall() == [(1,)]


def test_each_walk_has_one_score_for_each_moment_and_method(db) -> None:
    db.execute("INSERT INTO calibration_walk (id, walk_type, room_id) VALUES (1, 'room', 1), (2, 'camera', NULL)")
    score = "INSERT INTO accuracy_calibration_score (calibration_walk_id, test_moment, test_method, test_spot_count, correct_room_count) VALUES (1, '{}', '{}', 5, 4)"
    for moment in ("before", "after"):
        for method in ("nearest_points", "trained_model"):
            db.execute(score.format(moment, method))
    assert refused(db, score.format("after", "trained_model")).startswith("UNIQUE constraint failed")
    # Another walk has its own score.
    db.execute(score.format("after", "trained_model").replace("(1, ", "(2, "))


def test_a_retired_floor_or_room_frees_the_ids_that_other_systems_gave_it(db) -> None:
    db.executescript(
        "UPDATE floor SET home_assistant_floor_id = 'upstairs' WHERE id = 2;"
        "UPDATE room SET home_assistant_area_id = 'hall', espresense_room_id = 'hall' WHERE id = 2;"
    )
    espresense = "UPDATE room SET espresense_room_id = 'hall' WHERE id = 1"
    assert refused(db, espresense) == "UNIQUE constraint failed: room.espresense_room_id"
    floor = "INSERT INTO floor (name, level, placed_z_m, height_m, home_assistant_floor_id) VALUES ('New', 2, 5.6, 2.8, 'upstairs')"
    room = "INSERT INTO room (floor_id, name, home_assistant_area_id) VALUES (1, 'New', 'hall')"
    assert refused(db, floor) == "UNIQUE constraint failed: floor.home_assistant_floor_id"
    assert refused(db, room) == "UNIQUE constraint failed: room.home_assistant_area_id"
    db.executescript("UPDATE floor SET retired_ms = 9 WHERE id = 2; UPDATE room SET retired_ms = 9 WHERE id = 2;")
    db.execute(floor)
    db.execute(room)
    db.execute(espresense)


def test_a_relay_that_goes_takes_the_list_of_its_parts(db) -> None:
    db.execute("INSERT INTO relay (id, relay_type) VALUES (1, 'two_direction_opener')")
    db.execute(
        "INSERT INTO relay_part (relay_id, part_type, home_assistant_id) VALUES (1, 'script', 'blind_open'), (1, 'script', 'blind_close'), (1, 'template_entry', 'made-up-entry')"
    )
    # The entity comes last. After a stop before it, the row still names each part that exists.
    db.execute("UPDATE relay SET entity_id = 3")
    db.execute("DELETE FROM relay")
    assert row(db, "SELECT count(*) FROM relay_part") == (0,)


def test_the_type_of_a_barrier_goes_to_its_points(db) -> None:
    db.execute(
        "UPDATE floor_component SET floor_component_type = 'window', bottom_z_m = 0.9, top_z_m = 2.1 WHERE id = 2"
    )
    assert db.execute(
        "SELECT DISTINCT floor_component_type FROM floor_component_point WHERE floor_component_id = 2"
    ).fetchall() == [("window",)]


@pytest.mark.parametrize(
    ("table", "parent", "key", "order", "more"),
    [
        ("room_corner", "room_id", 2, "outline_position", ""),
        ("subzone_corner", "subzone_id", 1, "outline_position", ""),
        ("floor_component_point", "floor_component_id", 2, "line_position", ", floor_component_type"),
        ("house_object_strip_point", "house_object_id", 4, "line_position", ", object_z_m"),
    ],
)
def test_a_new_point_moves_the_later_points_one_by_one(db, table, parent, key, order, more) -> None:
    place = "object_x_m, object_y_m" if table == "house_object_strip_point" else "x_m, y_m"
    ids = db.execute(f"SELECT id FROM {table} WHERE {parent} = {key} ORDER BY {order}").fetchall()
    later = db.execute(
        f"SELECT id FROM {table} WHERE {parent} = {key} AND {order} >= 1 ORDER BY {order} DESC"
    ).fetchall()
    assert (
        refused(db, f"UPDATE {table} SET {order} = 1 WHERE id = {ids[0][0]}")
        == f"UNIQUE constraint failed: {table}.{parent}, {table}.{order}"
    )
    db.executemany(f"UPDATE {table} SET {order} = {order} + 1 WHERE id = ?", later)
    (new,) = row(
        db,
        f"INSERT INTO {table} ({parent}, {order}, {place}{more}) SELECT {parent}, 1, 0.5, 0.5{more} FROM {table} WHERE id = {ids[0][0]} RETURNING id",
    )
    assert db.execute(f"SELECT id, {order} FROM {table} WHERE {parent} = {key} ORDER BY {order}").fetchall() == [
        (point, n) for n, point in enumerate([ids[0][0], new, *(i for (i,) in ids[1:])])
    ]


def test_a_group_that_goes_takes_its_own_rows_and_no_light(db) -> None:
    db.executescript("""
        INSERT INTO light_day_curve (id, name) VALUES (1, 'Bedroom');
        INSERT INTO light_group (id, name, light_day_curve_id) VALUES (1, 'Team', 1);
        INSERT INTO light_group_member (light_group_id, entity_id, entity_domain, member_role) VALUES (1, 1, 'light', 'full');
        INSERT INTO light_group_wake_up (light_group_id) VALUES (1);
        INSERT INTO light_group_wake_up_weekday (light_group_id, weekday, minute_of_day) VALUES (1, 0, 400);
        INSERT INTO light_group_bedtime (light_group_id) VALUES (1);
        INSERT INTO light_group_bedtime_weekday (light_group_id, weekday, minute_of_day) VALUES (1, 0, 1320);
        INSERT INTO light_day_curve_sun_event (light_day_curve_id, sun_event, fixed_minute_of_day) VALUES (1, 'sunset', 1200);
        INSERT INTO light_wled (id, mac_address, wled_sync_controls) VALUES (1, '5A:5A:5A:00:00:21', 1), (2, '5A:5A:5A:00:00:22', 0);
        INSERT INTO light_group_member (light_group_id, light_wled_id, member_role, leads_wled_sync) VALUES (1, 1, 'keeps_color', 1), (1, 2, 'keeps_color', 0);
        INSERT INTO light_wled_saved_state (light_wled_id, saved_ms, saved_state, led_setup) VALUES (2, 1, '{}', '{}');
        """)
    # The curve stays while a group uses it, and it outlives the group.
    assert refused(db, "DELETE FROM light_day_curve") == "FOREIGN KEY constraint failed"
    db.execute("DELETE FROM light_group")
    assert row(db, "SELECT count(*) FROM light_day_curve_sun_event") == (1,)
    for part in ("member", "wake_up", "wake_up_weekday", "bedtime", "bedtime_weekday"):
        assert row(db, f"SELECT count(*) FROM light_group_{part}") == (0,), part
    # Each WLED light stays, with the choice that it had before the group.
    assert db.execute("SELECT id, wled_sync_controls FROM light_wled ORDER BY id").fetchall() == [(1, 1), (2, 0)]
    assert row(db, "SELECT count(*) FROM light_wled_saved_state") == (1,)
    db.execute("DELETE FROM light_wled")
    assert row(db, "SELECT count(*) FROM light_wled_saved_state") == (0,)


def test_a_light_group_can_have_bulbs_and_wled_lights_together(db) -> None:
    member = "INSERT INTO light_group_member (light_group_id, {}, member_role{}) VALUES ({}, 'full'{})"
    db.executescript(
        """
        INSERT INTO light_day_curve (id, name) VALUES (1, 'Bedroom');
        INSERT INTO light_group (id, name, light_day_curve_id, wled_sync_group) VALUES (1, 'Team', 1, 1), (2, 'Team 2', 1, NULL);
        INSERT INTO light_wled (id, mac_address, wled_sync_controls) VALUES (1, '5A:5A:5A:00:00:21', 0), (2, '5A:5A:5A:00:00:22', 0);"""
    )
    db.execute(member.format("entity_id, entity_domain", "", "1, 1, 'light'", ""))
    db.execute(member.format("light_wled_id", ", leads_wled_sync", "1, 1", ", 1"))
    # Another light cannot lead too, and a light in one group cannot be in a second one.
    assert (
        refused(db, member.format("light_wled_id", ", leads_wled_sync", "1, 2", ", 1"))
        == "UNIQUE constraint failed: light_group_member.light_group_id"
    )
    assert (
        refused(db, member.format("light_wled_id", "", "2, 1", ""))
        == "UNIQUE constraint failed: light_group_member.light_wled_id"
    )
    assert (
        refused(db, member.format("entity_id, entity_domain", "", "2, 1, 'light'", ""))
        == "UNIQUE constraint failed: light_group_member.entity_id"
    )
    # Two groups never share a sync group, and a WLED light in a group refuses its delete.
    assert (
        refused(db, "UPDATE light_group SET wled_sync_group = 1 WHERE id = 2")
        == "UNIQUE constraint failed: light_group.wled_sync_group"
    )
    assert refused(db, "DELETE FROM light_wled WHERE id = 1") == "FOREIGN KEY constraint failed"


def test_the_two_methods_of_the_accuracy_test_stand_side_by_side(identified) -> None:
    identified.executescript("""
        INSERT INTO accuracy_test_point (calibration_point_id, test_method, answered_room_id, error_m)
            VALUES (1, 'nearest_points', 1, 0.5), (1, 'trained_model', 2, 2.5);""")
    assert row(identified, "SELECT count(*) FROM accuracy_test_point WHERE calibration_point_id = 1") == (2,)
    identified.execute("DELETE FROM calibration_point WHERE id = 1")
    assert row(identified, "SELECT count(*) FROM accuracy_test_point") == (0,)


def test_a_new_id_of_an_entity_is_one_row_and_each_link_stays(db) -> None:
    db.execute("UPDATE entity SET home_assistant_entity_id = 'binary_sensor.front_door' WHERE id = 3")
    assert row(
        db, "SELECT e.home_assistant_entity_id FROM floor_component_entity b JOIN entity e ON e.id = b.entity_id"
    ) == ("binary_sensor.front_door",)


@pytest.mark.parametrize(
    "statement",
    [
        pytest.param("DELETE FROM entity WHERE id = 3", id="an entity that a door names"),
        pytest.param(
            "UPDATE floor_component SET floor_component_type = 'window', bottom_z_m = 0.9 WHERE id = 1",
            id="the type of a floor component with a door's facts",
        ),
        pytest.param(
            "INSERT INTO floorplan_file (floorplan_id, floorplan_type) VALUES (1, 'scan')",
            id="what a file gave on a floorplan from no file",
        ),
    ],
)
def test_a_row_that_another_row_needs_stays_as_it_is(db, statement) -> None:
    assert refused(db, statement) == "FOREIGN KEY constraint failed"


def test_a_door_that_becomes_a_window_keeps_its_entities(db) -> None:
    to_window = "UPDATE floor_component SET floor_component_type = 'window', bottom_z_m = 0.9 WHERE id = 1"
    db.execute("DELETE FROM floor_component_door")
    db.execute(to_window)
    assert row(db, "SELECT floor_component_type, component_job, entity_id FROM floor_component_entity") == (
        "window",
        "state",
        3,
    )
    to_wall = "UPDATE floor_component SET floor_component_type = 'built_wall', attenuation_db = 6 WHERE id = 1"
    assert refused(db, to_wall) == "CHECK constraint failed: floor_component_entity_floor_component_type_words"
    db.execute("DELETE FROM floor_component_entity")
    db.execute(to_wall)


def test_a_piece_of_a_library_has_the_size_of_its_model(db) -> None:
    db.executescript(
        """
        INSERT INTO furniture_model_library (id, library_name) VALUES (1, 'Made-up library');
        INSERT INTO furniture_model (id, furniture_model_library_id, library_model_id, name, width_m, depth_m, height_m) VALUES (1, 1, 'sofa', 'Made-up sofa', 2.1, 0.9, 0.8);"""
    )
    assert (
        refused(db, "UPDATE house_object SET width_m = NULL, depth_m = NULL WHERE id = 1")
        == "CHECK constraint failed: house_object_alone_is_complete"
    )
    db.execute("UPDATE house_object SET width_m = NULL, depth_m = NULL, furniture_model_id = 1 WHERE id = 1")
    size = "SELECT ifnull(o.width_m, m.width_m) FROM house_object o JOIN furniture_model m ON m.id = o.furniture_model_id WHERE o.id = 1"
    assert row(db, size) == (2.1,)
    # A new import corrects the size of each piece that shows the model.
    db.execute("UPDATE furniture_model SET width_m = 2.2 WHERE id = 1")
    assert row(db, size) == (2.2,)


def test_a_strip_keeps_its_points_after_the_delete_of_the_object_that_it_hangs_on(db) -> None:
    db.execute("DELETE FROM house_object WHERE id = 1")
    assert row(
        db,
        "SELECT attached_to, (SELECT count(*) FROM house_object_strip_point p WHERE p.house_object_id = o.id) FROM house_object o WHERE id = 4",
    ) == (None, 2)


def test_a_strip_moves_with_one_update(db) -> None:
    place = (
        "SELECT o.placed_x_m + p.object_x_m * cos(radians(o.placed_rotation_degrees)), o.placed_y_m + p.object_x_m * sin(radians(o.placed_rotation_degrees))"
        " FROM house_object o JOIN house_object_strip_point p ON p.house_object_id = o.id WHERE o.id = 3 AND p.line_position = 1"
    )
    assert row(db, place) == (1.0, 0.0)
    db.execute("UPDATE house_object SET placed_x_m = 3, placed_y_m = 4, placed_rotation_degrees = 90 WHERE id = 3")
    assert row(db, place) == pytest.approx((3.0, 5.0))


def test_an_entity_is_at_each_of_its_objects_and_a_scanner_at_one(db) -> None:
    lamp = (
        "INSERT INTO house_object (entity_id, floor_id, placed_x_m, placed_y_m, placed_z_m) VALUES (5, 1, {}, 2, 1.5)"
    )
    db.execute(lamp.format(3))
    db.execute(lamp.format(4))
    assert db.execute("SELECT placed_x_m FROM house_object WHERE entity_id = 5 ORDER BY id").fetchall() == [
        (2.0,),
        (3.0,),
        (4.0,),
    ]
    assert (
        refused(db, "INSERT INTO house_object (scanner_id) VALUES (1)")
        == "UNIQUE constraint failed: house_object.scanner_id"
    )
    assert (
        refused(db, "INSERT INTO house_object (device_id) VALUES (1)")
        == "UNIQUE constraint failed: house_object.device_id"
    )


def test_each_reference_to_a_room_is_in_one_list_for_a_merge(db) -> None:
    # A new table with a room must say what a merge of two rooms does to its rows.
    document = (SCHEMA.parents[4] / "docs" / "04_DATABASE.md").read_text(encoding="utf-8")
    table = document.partition("What a merge of two rooms does to each table that references a room:\n\n")[2].partition(
        "\n\n"
    )[0]
    named = re.findall(r"`(\w+)`", table)
    tables = [name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    assert sorted(named) == sorted(
        {
            table
            for table in tables
            for key in db.execute(f"PRAGMA foreign_key_list({table})")
            if key[2] == "room" and table != "room"
        }
    )


def test_the_viewer_has_one_appearance_for_the_house_and_it_has_no_name(db) -> None:
    saved = (
        "INSERT INTO viewer_style (name, list_position, theme, strong_contrast, weather_density, light_colors_enabled, lights_fitted_to_room, glow_shape, glow_reach_fraction, glow_edge_smoothness, glow_faintness_fraction)"
        " VALUES ({}, 'studio', 0, 1, 1, 0, 'halo', 0.5, -0.2, 0)"
    )
    db.execute(saved.format("NULL, NULL"))
    db.execute(saved.format("'Evening', 0"))
    db.execute(saved.format("'Party', 1"))
    assert "viewer_style_of_house" in refused(db, saved.format("NULL, NULL"))


def test_an_appearance_shows_the_layers_that_have_a_row(db) -> None:
    db.execute(
        "INSERT INTO viewer_style (id, name, list_position, theme, strong_contrast, weather_density, light_colors_enabled, lights_fitted_to_room, glow_shape, glow_reach_fraction, glow_edge_smoothness, glow_faintness_fraction) VALUES (5, 'Evening', 0, 'plain', 0, 1, 1, 0, 'halo', 0.5, 0, 0)"
    )
    db.execute(
        "INSERT INTO viewer_style_layer (viewer_style_id, layer) VALUES (5, 'people'), (5, 'glow'), (5, 'signal_strength')"
    )
    assert db.execute("SELECT layer FROM viewer_style_layer WHERE viewer_style_id = 5 ORDER BY 1").fetchall() == [
        ("glow",),
        ("people",),
        ("signal_strength",),
    ]
    assert refused(db, "INSERT INTO viewer_style_layer (viewer_style_id, layer) VALUES (5, 'people')").startswith(
        "UNIQUE constraint failed"
    )
    db.execute("DELETE FROM viewer_style WHERE id = 5")
    assert row(db, "SELECT count(*) FROM viewer_style_layer") == (0,)


def test_the_house_has_one_view_and_it_can_show_one_floor(db) -> None:
    view = "INSERT INTO viewer_view (name, list_position, projection, camera_rotation_degrees, camera_tilt_degrees, floor_id, floor_gap_m, floor_shift_m) VALUES ({}, 'orthographic', 45, 35, {}, 3, 0)"
    db.execute(view.format("NULL, NULL", "2"))
    db.execute(view.format("'Whole house', 0", "NULL"))
    assert "viewer_view_of_house" in refused(db, view.format("NULL, NULL", "NULL"))


def test_a_tag_that_a_person_carries_has_a_form_and_no_place(db) -> None:
    db.execute("INSERT INTO house_object (device_id, form_type) VALUES (2, 'tag')")
    assert row(db, "SELECT form_type, width_m, placed_x_m FROM house_object WHERE device_id = 2") == ("tag", None, None)


def test_a_model_that_an_object_shows_refuses_its_delete(db) -> None:
    db.executescript(
        "INSERT INTO furniture_model_library (id, library_name) VALUES (1, 'Made-up library');"
        "INSERT INTO furniture_model (id, furniture_model_library_id, library_model_id, name, width_m, depth_m, height_m) VALUES (1, 1, 'sofa', 'Sofa', 2, 1, 1);"
        "UPDATE house_object SET form_type = 'model', furniture_model_id = 1 WHERE id = 1;"
    )
    assert refused(db, "DELETE FROM furniture_model") == "FOREIGN KEY constraint failed"
    db.execute("DELETE FROM house_object WHERE id = 1")
    db.execute("DELETE FROM furniture_model")


# -- a vacuum -----------------------------------------------------------------------------------------------------------


@pytest.fixture
def mapped(measured):
    """A vacuum whose map is the image of floorplan 1, with a line-up, a preset and an outing."""
    measured.executescript("""
        UPDATE floorplan SET floorplan_type = 'vacuum_map', floor_id = NULL, placed_origin_x_m = NULL, placed_origin_y_m = NULL, placed_width_m = NULL, placed_depth_m = NULL,
            placed_rotation_degrees = NULL, placed_shear_degrees = NULL WHERE id = 1;
        INSERT INTO entity (id, home_assistant_entity_id) VALUES (9, 'vacuum.made_up');
        INSERT INTO vacuum (id, list_position, entity_id, entity_domain) VALUES (1, 0, 9, 'vacuum');
        INSERT INTO vacuum_map (id, vacuum_id, manufacturer_map_id) VALUES (1, 1, '7');
        INSERT INTO floorplan_vacuum_map (floorplan_id, vacuum_map_id, map_origin_x_m, map_origin_y_m, map_width_m, map_depth_m) VALUES (1, 1, -2, -3, 8, 6);
        INSERT INTO vacuum_map_placement (vacuum_map_id, floor_id, placed_origin_x_m, placed_origin_y_m, placed_origin_z_m, placed_rotation_degrees, line_up_method, placed_ms)
            VALUES (1, 1, 1, 1, 0, 0, 'fit', 5);
        INSERT INTO vacuum_map_read (vacuum_map_id, read_ms, map_data) VALUES (1, 1, '{}');
        INSERT INTO vacuum_segment (id, vacuum_map_id, vacuum_id, manufacturer_segment_id, room_id) VALUES (1, 1, 1, '16', 1);
        INSERT INTO vacuum_preset (id, vacuum_id, name, list_position) VALUES (1, 1, 'Made-up preset', 0);
        INSERT INTO vacuum_preset_room (vacuum_preset_id, vacuum_id, list_position, room_id, vacuum_segment_id) VALUES (1, 1, 0, NULL, 1), (1, 1, 1, 2, NULL);
        INSERT INTO vacuum_outing (id, vacuum_id, vacuum_map_id, vacuum_preset_id, outing_type, start_ms, started_outside) VALUES (1, 1, 1, 1, 'segment', 6, 0);
        INSERT INTO vacuum_standstill (id, vacuum_id, vacuum_outing_id, standstill_type, vacuum_map_id, map_x_m, map_y_m) VALUES (1, 1, 1, 'pause', 1, 1.2, -0.3);
        INSERT INTO vacuum (id, list_position, network_address) VALUES (2, 1, 'two.made.up');
        INSERT INTO vacuum_map (id, vacuum_id, manufacturer_map_id) VALUES (2, 2, '1'), (3, 1, '8');""")
    return measured


def test_a_vacuums_map_keeps_its_line_up_without_its_floorplan(mapped) -> None:
    mapped.execute(DELETE_FLOORPLAN)
    assert row(
        mapped, "SELECT (SELECT count(*) FROM floorplan_vacuum_map), (SELECT count(*) FROM vacuum_map WHERE id = 1)"
    ) == (0, 1)
    assert row(mapped, "SELECT vacuum_map_id, placed_origin_x_m FROM vacuum_map_placement") == (1, 1.0)


def test_a_new_line_up_moves_what_the_vacuum_recorded_on_the_map(mapped) -> None:
    # What the vacuum measured is on its map, so no row changes, and its place in the house follows the line-up.
    place = "SELECT s.map_x_m, s.map_x_m + p.placed_origin_x_m FROM vacuum_standstill s JOIN vacuum_map_placement p USING (vacuum_map_id)"
    assert row(mapped, place) == (1.2, 2.2)
    mapped.execute("UPDATE vacuum_map_placement SET placed_origin_x_m = 0")
    assert row(mapped, place) == (1.2, 1.2)


def test_a_line_up_corrects_the_calibration_points_of_the_map_and_updates_none(mapped) -> None:
    mapped.execute(
        "INSERT INTO calibration_point (id, creation_method, measured_ms, calibration_sender_id, vacuum_outing_id, vacuum_standstill_id) VALUES (1, 'vacuum', 1, 1, 1, 1)"
    )
    place = (
        "SELECT m.floor_id, s.map_x_m + m.placed_origin_x_m, p.x_m FROM calibration_point p JOIN vacuum_standstill s ON s.id = p.vacuum_standstill_id"
        " LEFT JOIN vacuum_map_placement m USING (vacuum_map_id)"
    )
    assert row(mapped, place) == (1, 2.2, None)
    mapped.execute("UPDATE vacuum_map_placement SET floor_id = 2, placed_origin_x_m = 3")
    assert row(mapped, place) == (2, 4.2, None)
    # The undo of the only line-up leaves the point with no place, and a later line-up gives it one again.
    mapped.execute("DELETE FROM vacuum_map_placement")
    assert row(mapped, place) == (None, None, None)
    assert refused(mapped, "DELETE FROM vacuum_standstill") == "FOREIGN KEY constraint failed"


def test_an_outing_and_a_standstill_are_on_a_map_of_their_own_vacuum(mapped) -> None:
    # Map 2 belongs to vacuum 2. Map 3 belongs to the outing's own vacuum, and the outing drove on map 1.
    assert refused(mapped, "UPDATE vacuum_outing SET vacuum_map_id = 2") == "FOREIGN KEY constraint failed"
    for other in (2, 3):
        assert (
            refused(mapped, f"UPDATE vacuum_standstill SET vacuum_map_id = {other}") == "FOREIGN KEY constraint failed"
        )
    mapped.execute("UPDATE vacuum_outing SET vacuum_map_id = 3")
    assert row(mapped, "SELECT vacuum_map_id FROM vacuum_standstill") == (3,)


def test_a_wifi_level_names_a_standstill_of_its_own_vacuum(mapped) -> None:
    level = "INSERT INTO vacuum_wifi_signal_strength (vacuum_id, measured_ms, connection_state, vacuum_standstill_id) VALUES ({}, 8, 'connected', 1)"
    assert refused(mapped, level.format(2)) == "FOREIGN KEY constraint failed"
    mapped.execute(level.format(1))


def test_a_vacuums_map_has_one_floorplan_and_it_has_the_type_for_it(mapped) -> None:
    image = "INSERT INTO floorplan_vacuum_map (floorplan_id, vacuum_map_id, map_origin_x_m, map_origin_y_m, map_width_m, map_depth_m) VALUES "
    assert refused(mapped, image + "(2, 3, 0, 0, 5, 5)") == "FOREIGN KEY constraint failed"
    mapped.execute("INSERT INTO floorplan_image (id, width_pixels, height_pixels) VALUES (3, 10, 10)")
    mapped.execute(
        "INSERT INTO floorplan (id, name, floorplan_image_id, floorplan_type, placement_is_provisional) VALUES (3, 'Three', 3, 'vacuum_map', 0)"
    )
    assert (
        refused(mapped, image + "(3, 1, 0, 0, 5, 5)") == "UNIQUE constraint failed: floorplan_vacuum_map.vacuum_map_id"
    )


def test_a_merged_device_is_not_a_known_one(identified) -> None:
    known = "SELECT count(*) FROM device_known WHERE id = 1"
    assert row(identified, known) == (1,)
    identified.execute("UPDATE device SET merged_into = 2 WHERE id = 1")
    assert row(identified, known) == (0,)


def test_a_segment_that_changed_leaves_its_preset_out_of_date(mapped) -> None:
    new = "INSERT INTO vacuum_segment (vacuum_map_id, vacuum_id, manufacturer_segment_id) VALUES (1, 1, '16')"
    assert (
        refused(mapped, new)
        == "UNIQUE constraint failed: vacuum_segment.vacuum_map_id, vacuum_segment.manufacturer_segment_id"
    )
    mapped.execute("UPDATE vacuum_segment SET retired_ms = 9 WHERE id = 1")
    mapped.execute(new)
    assert row(
        mapped,
        "SELECT count(*) FROM vacuum_preset_room p JOIN vacuum_segment s ON s.id = p.vacuum_segment_id WHERE s.retired_ms IS NOT NULL",
    ) == (1,)


def test_a_preset_names_segments_of_its_own_vacuum_alone(mapped) -> None:
    # Vacuum 2 would clean a different room from the one that the person meant.
    assert (
        refused(
            mapped, "INSERT INTO vacuum_segment (vacuum_map_id, vacuum_id, manufacturer_segment_id) VALUES (2, 1, '4')"
        )
        == "FOREIGN KEY constraint failed"
    )
    mapped.execute(
        "INSERT INTO vacuum_segment (id, vacuum_map_id, vacuum_id, manufacturer_segment_id) VALUES (2, 2, 2, '4')"
    )
    for vacuum in (1, 2):
        assert (
            refused(
                mapped,
                f"INSERT INTO vacuum_preset_room (vacuum_preset_id, vacuum_id, list_position, room_id, vacuum_segment_id) VALUES (1, {vacuum}, 2, NULL, 2)",
            )
            == "FOREIGN KEY constraint failed"
        )


def test_the_rooms_of_a_preset_get_a_new_order_in_one_update_and_each_is_there_once(mapped) -> None:
    mapped.execute("UPDATE vacuum_preset_room SET list_position = 1 - list_position")
    assert mapped.execute(
        "SELECT room_id, vacuum_segment_id FROM vacuum_preset_room ORDER BY list_position"
    ).fetchall() == [(2, None), (None, 1)]
    again = "INSERT INTO vacuum_preset_room (vacuum_preset_id, vacuum_id, list_position, room_id, vacuum_segment_id) VALUES (1, 1, 2, {})"
    for entry in ("2, NULL", "NULL, 1"):
        assert refused(mapped, again.format(entry)).startswith("UNIQUE constraint failed")


def test_a_run_from_the_upgrade_can_have_no_count_of_its_targets(mapped) -> None:
    mapped.execute(
        "INSERT INTO vacuum_outing (vacuum_id, outing_type, start_ms, end_ms, end_reason, started_outside) VALUES (2, 'target', 1, 2, 'finished', 0)"
    )
    assert row(mapped, "SELECT target_count, cleaning_duration_ms FROM vacuum_outing WHERE vacuum_id = 2") == (
        None,
        None,
    )


def test_a_preset_that_goes_leaves_its_outings(mapped) -> None:
    mapped.execute("DELETE FROM vacuum_preset")
    assert row(mapped, "SELECT count(*) FROM vacuum_preset_room") == (0,)
    assert row(mapped, "SELECT id, vacuum_preset_id FROM vacuum_outing") == (1, None)


def test_a_vacuum_has_one_running_outing(mapped) -> None:
    start = "INSERT INTO vacuum_outing (vacuum_id, outing_type, start_ms, started_outside) VALUES (1, 'full', 9, 1)"
    assert refused(mapped, start) == "UNIQUE constraint failed: vacuum_outing.vacuum_id"
    mapped.execute("UPDATE vacuum_outing SET end_ms = 9, end_reason = 'docked' WHERE id = 1")
    mapped.execute(start)


def test_the_cell_of_a_standstill_is_the_square_that_holds_its_place(mapped) -> None:
    assert row(mapped, "SELECT half_meter_cell_x_index, half_meter_cell_y_index FROM vacuum_standstill") == (2, -1)


# -- the other rules -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("table", "part", "key"), [("room", "room_corner", "room_id"), ("subzone", "subzone_corner", "subzone_id")]
)
def test_a_circle_has_a_center_and_one_point(db, table, part, key) -> None:
    # A polygon becomes a circle only after its third corner is gone, and the corners take the new shape.
    circle = f"UPDATE {table} SET outline_shape = 'circle' WHERE id = 1"
    assert refused(db, circle) == f"CHECK constraint failed: {part}_circle_has_two"
    db.execute(f"DELETE FROM {part} WHERE {key} = 1 AND outline_position = 2")
    db.execute(circle)
    assert db.execute(f"SELECT DISTINCT outline_shape FROM {part} WHERE {key} = 1").fetchall() == [("circle",)]
    third = f"INSERT INTO {part} ({key}, outline_shape, outline_position, x_m, y_m) VALUES (1, '{{}}', 2, 1, 1)"
    assert refused(db, third.format("circle")) == f"CHECK constraint failed: {part}_circle_has_two"
    assert refused(db, third.format("polygon")) == "FOREIGN KEY constraint failed"


def test_a_room_with_no_outline_has_no_corner(db) -> None:
    db.execute("INSERT INTO room (id, floor_id, name) VALUES (9, 1, 'Made-up room')")
    assert (
        refused(db, "INSERT INTO room_corner (room_id, outline_position, x_m, y_m) VALUES (9, 0, 1, 1)")
        == "FOREIGN KEY constraint failed"
    )


def test_two_texts_that_differ_by_the_letter_case_alone_are_one_ingest_rule(db) -> None:
    insert = "INSERT INTO identifier_filter_rule (list_position, matched_property, matched_value, rule_action) VALUES "
    db.execute(insert + "(0, 'name', 'Keys', 'discard')")
    assert (
        refused(db, insert + "(1, 'name', 'KEYS', 'accept')")
        == "UNIQUE constraint failed: identifier_filter_rule.matched_property, identifier_filter_rule.matched_value"
    )
