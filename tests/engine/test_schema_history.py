# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The history of the configuration: what each change records in it, and what an undo does (storage/schema.sql, part 1)."""
from __future__ import annotations

import math
import sqlite3

import pytest
from schema_db import new_database
from schema_history import act, columns_of, lists, record, undo, undo_to

HOUSE = """
    INSERT INTO floor (id, name, storey_number) VALUES (1, 'Ground', 0), (2, 'Upstairs', 1);
    INSERT INTO floorplan (id, name, floor_id, placement_is_provisional, placed_origin_x_m, placed_origin_y_m, placed_width_m, placed_height_m, placed_ms,
            floorplan_image_id, image_width_pixels, image_height_pixels, created_ms, updated_ms) VALUES (1, 'One', 1, 0, 0, 0, 10.1, 8.7, 1, 1, 100, 80, 1, 1);
    INSERT INTO room (id, floor_id, name, outline_created_by, drawn_on_floorplan_id) VALUES (1, 1, 'Kitchen', 'person', 1), (2, 1, 'Hall', 'person', 1);
    INSERT INTO room_corner (room_id, outline_position, x_m, y_m) VALUES (1, 0, 0.1, 0.7), (1, 1, 3.3, 0.7), (1, 2, 3.3, 2.9), (2, 0, 4.1, 0.3), (2, 1, 6.7, 0.3), (2, 2, 6.7, 5.9);
    INSERT INTO device (id, known, created_ms) VALUES (1, 1, 1), (2, 0, 1);
    INSERT INTO device_alert (device_id, on_arrival) VALUES (1, 1);
    INSERT INTO device_alert_room VALUES (1, 1), (1, 2);
    INSERT INTO receiver (id, feed_source_id, placed_floor_id, placed_x_m, placed_y_m, drawn_on_floorplan_id) VALUES (1, 'r1', 1, 0.1, 0.2, 1);
    INSERT INTO calibration_point (id, floor_id, x_m, y_m, collected_ms, drawn_on_floorplan_id) VALUES (1, 1, 1.1, 1.3, 1, 1);
    INSERT INTO calibration_receiver_level (calibration_point_id, receiver_id, median_rssi_dbm, mean_rssi_dbm, rssi_standard_deviation_db, sample_count)
        VALUES (1, 1, -60.1, -60.3, 1.7, 9)
"""


def move_floorplan(db: sqlite3.Connection) -> None:
    """Turn floorplan 1 by 0.3 and make it larger, with each thing on it. No place has a whole number after it."""
    along, across = 1.07 * math.cos(0.3), 1.07 * math.sin(0.3)
    db.execute("UPDATE floorplan SET placed_rotation_radians = placed_rotation_radians + 0.3, placed_width_m = placed_width_m * 1.07 WHERE id = 1")
    for table, x, y in (("room_corner", "x_m", "y_m"), ("receiver", "placed_x_m", "placed_y_m"), ("calibration_point", "x_m", "y_m")):
        db.execute(f"UPDATE {table} SET {x} = {x} * ?1 - {y} * ?2, {y} = {x} * ?2 + {y} * ?1", (along, across))


def add_corner(db: sqlite3.Connection) -> None:
    """Put a corner between two others, so that each later one gets another key."""
    db.execute("UPDATE room_corner SET outline_position = outline_position + 1000 WHERE room_id = 2 AND outline_position >= 1")
    db.execute("UPDATE room_corner SET outline_position = outline_position - 999 WHERE room_id = 2 AND outline_position >= 1000")
    db.execute("INSERT INTO room_corner (room_id, outline_position, x_m, y_m) VALUES (2, 1, 5.5, 0.1)")


def delete_floorplan(db: sqlite3.Connection) -> None:
    for table in ("room", "receiver", "calibration_point"):
        db.execute(f"UPDATE {table} SET drawn_on_floorplan_id = NULL")
    db.execute("DELETE FROM floorplan")


ACTS = {
    "floorplan_move": move_floorplan,
    "room_rename": lambda db: db.execute("UPDATE room SET name = 'Cooking' WHERE id = 1"),
    "calibration_point_delete": lambda db: db.execute("DELETE FROM calibration_point"),
    "room_corner_add": add_corner,
    "device_alert_delete": lambda db: db.execute("DELETE FROM device_alert"),
    "floorplan_delete": delete_floorplan,
    "room_delete": lambda db: db.execute("DELETE FROM room WHERE id = 1"),
    "setting_change": lambda db: db.execute("INSERT INTO setting VALUES ('made_up_setting', 0.1), ('other_made_up_setting', 3)"),
}


@pytest.fixture
def db():
    connection = new_database()
    record(connection)
    connection.execute("INSERT INTO floorplan_image VALUES (1, x'00'), (2, x'01')")
    with act(connection, "house_setup"):
        for statement in HOUSE.split(";"):
            connection.execute(statement)
    yield connection
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == [], "a foreign key references a deleted row"
    connection.close()


def state(db: sqlite3.Connection) -> dict[str, list[str]]:
    """Each row of each table that the history follows, with the exact value and type of each column."""
    named = lists()
    return {table: sorted(map(repr, db.execute(f"SELECT * FROM {table}"))) for table in named["needs an act"] + named["recorded with an act"]}


def test_each_table_is_in_one_of_the_three_lists() -> None:
    with new_database() as db:
        tables = {name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}
    listed = [table for tables_of_list in lists().values() for table in tables_of_list]
    assert len(lists()) == 3
    assert sorted(listed) == sorted(tables)


def test_the_history_holds_no_large_file_and_no_phone_key(db) -> None:
    named = lists()
    for table in named["needs an act"] + named["recorded with an act"]:
        assert [c[1] for c in db.execute(f"PRAGMA table_info({table})") if c[2] == "BLOB"] == [], table
    assert "identifier_phone_key" in named["never recorded"]


def test_a_change_holds_the_value_before_it_and_after_it(db) -> None:
    with act(db, "receiver_change") as number:
        db.execute("UPDATE receiver SET placed_x_m = 0.123456789012345, name = 'Shelf' WHERE id = 1")
    change = db.execute("SELECT id, table_name, row_key, change_type FROM config_change WHERE config_act_id = ?", (number,)).fetchall()
    assert [tuple(c)[1:] for c in change] == [("receiver", "[1]", "update")]
    values = db.execute("SELECT column_name, before_value, after_value FROM config_change_value WHERE config_change_id = ? ORDER BY 1", (change[0][0],)).fetchall()
    assert values == [("name", None, "Shelf"), ("placed_x_m", 0.1, 0.123456789012345)]


def test_an_update_that_changes_nothing_records_no_change(db) -> None:
    with act(db, "receiver_change") as number:
        db.execute("UPDATE receiver SET placed_x_m = placed_x_m")
    assert db.execute("SELECT count(*) FROM config_change WHERE config_act_id = ?", (number,)).fetchone() == (0,)


def test_a_row_that_a_foreign_key_deletes_is_in_the_history(db) -> None:
    with act(db, "device_alert_delete") as number:
        db.execute("DELETE FROM device_alert")
    deleted = db.execute("SELECT table_name, row_key FROM config_change WHERE config_act_id = ? AND change_type = 'delete' ORDER BY 1, 2", (number,)).fetchall()
    assert deleted == [("device_alert", "[1]"), ("device_alert_room", "[1,1]"), ("device_alert_room", "[1,2]")]


def test_a_change_with_no_act_is_refused_and_the_engines_own_write_is_not(db) -> None:
    acts = db.execute("SELECT count(*) FROM config_change").fetchone()
    for statement in ("INSERT INTO room (name) VALUES ('Hall 2')", "UPDATE room SET name = 'x'", "DELETE FROM device_alert"):
        with pytest.raises(sqlite3.IntegrityError, match="a change of the configuration needs an act"):
            db.execute(statement)
    db.execute("INSERT INTO device (known, created_ms) VALUES (0, 1)")
    db.execute("INSERT INTO setting VALUES ('made_up_setting', 1)")
    assert db.execute("SELECT count(*) FROM config_change").fetchone() == acts


def test_the_undo_reaches_each_point_and_an_undo_can_be_undone(db) -> None:
    points = [state(db)]
    for word, change in ACTS.items():
        with act(db, word):
            change(db)
        points.append(state(db))
    for point in range(len(ACTS), 0, -1):
        assert undo_to(db, point) == []
        assert state(db) == points[point - 1], point
    # An undo is an act too, so its own undo repeats the change.
    newest = db.execute("SELECT max(id) FROM config_act").fetchone()[0]
    assert undo(db, [newest]) == []
    assert state(db) == points[1]


def test_one_undo_undoes_all_acts(db) -> None:
    before = state(db)
    for word, change in ACTS.items():
        with act(db, word):
            change(db)
    assert undo_to(db, 1) == []
    assert state(db) == before


def test_one_undo_undoes_a_group_of_acts(db) -> None:
    before = state(db)
    with act(db, "ai_room") as first:
        db.execute("INSERT INTO room (id, floor_id, name) VALUES (3, 1, 'Pantry')")
    with act(db, "ai_stairs", first=first):
        db.execute("INSERT INTO house3d_piece (id, placed_floor_id, creation_method, placed_x_m, placed_y_m) VALUES (1, 1, 'build', 1, 1)")
    group = [i for (i,) in db.execute("SELECT id FROM config_act WHERE id = ?1 OR first_config_act_id = ?1", (first,))]
    assert undo(db, group) == []
    assert state(db) == before


def test_the_undo_of_an_older_act_keeps_what_a_later_act_updated(db) -> None:
    with act(db, "floorplan_move") as moved:
        move_floorplan(db)
    with act(db, "receiver_move"):
        db.execute("UPDATE receiver SET placed_x_m = 7.7")
    assert undo(db, [moved]) == [("receiver", "[1]", "changed later")]
    assert db.execute("SELECT placed_x_m, (SELECT x_m FROM room_corner WHERE room_id = 1 AND outline_position = 0) FROM receiver").fetchone() == (7.7, 0.1)


def test_the_undo_creates_no_row_whose_place_another_row_has(db) -> None:
    with act(db, "room_corner_delete") as deleted:
        db.execute("DELETE FROM room_corner WHERE room_id = 1 AND outline_position = 2")
    with act(db, "room_corner_add"):
        db.execute("INSERT INTO room_corner (room_id, outline_position, x_m, y_m) VALUES (1, 2, 9.9, 9.9)")
    assert undo(db, [deleted]) == [("room_corner", "[3]", "place taken")]


def test_a_new_room_with_a_measured_history_is_retired(db) -> None:
    with act(db, "room_add") as added:
        db.execute("INSERT INTO room (id, floor_id, name) VALUES (3, 1, 'Pantry')")
    db.execute("INSERT INTO history_room_span (device_id, room_id, start_ms, end_ms, start_reason) VALUES (1, 3, 5, 6, 'arrival')")
    assert undo(db, [added]) == [("room", "[3]", "retired")]
    assert db.execute("SELECT retired_ms IS NOT NULL FROM room WHERE id = 3").fetchone() == (1,)


def test_a_foreign_key_to_a_row_that_no_undo_creates_follows_its_own_delete_rule(db) -> None:
    # Device 2 is not known, so the engine deletes it by itself and with no act.
    with act(db, "receiver_change"):
        db.execute("UPDATE receiver SET device_id = 2")
        db.execute("INSERT INTO identifier_address_refusal VALUES (2, '5A:5A:5A:00:00:11', 1)")
    with act(db, "receiver_clear_device") as cleared:
        db.execute("UPDATE receiver SET device_id = NULL")
        db.execute("DELETE FROM identifier_address_refusal")
    db.execute("DELETE FROM device WHERE id = 2")
    assert sorted(undo(db, [cleared])) == [("identifier_address_refusal", '[2,"5A:5A:5A:00:00:11"]', "parent deleted"), ("receiver", "[1]", "parent deleted")]
    assert db.execute("SELECT device_id, (SELECT count(*) FROM identifier_address_refusal) FROM receiver").fetchone() == (None, 0)


def test_the_undo_of_a_cut_finds_the_old_image(db) -> None:
    with act(db, "floorplan_image_cut") as cut:
        db.execute("UPDATE floorplan SET floorplan_image_id = 2, image_width_pixels = 90")
    # The retention deletes an image that neither a floorplan nor the history references.
    db.execute("DELETE FROM floorplan_image WHERE id NOT IN (SELECT floorplan_image_id FROM floorplan WHERE floorplan_image_id IS NOT NULL)"
               " AND id NOT IN (SELECT coalesce(v.before_value, v.after_value) FROM config_change_value v WHERE v.column_name = 'floorplan_image_id')")
    assert undo(db, [cut]) == []
    assert db.execute("SELECT floorplan_image_id, image_width_pixels FROM floorplan").fetchone() == (1, 100)


def test_the_undo_of_a_measurement_waits_for_the_points_on_the_floorplan(db) -> None:
    with act(db, "floorplan_add"):
        db.execute("INSERT INTO floorplan (id, name, floor_id, placed_origin_x_m, placed_origin_y_m, placed_width_m, placed_height_m, placed_ms, image_width_pixels,"
                   " image_height_pixels, created_ms, updated_ms) VALUES (2, 'Two', 1, 0, 0, 5, 5, 1, 10, 10, 1, 1)")
    with act(db, "floorplan_measure") as measured:
        db.execute("UPDATE floorplan SET placement_is_provisional = 0 WHERE id = 2")
        db.execute("INSERT INTO floorplan_reference_measurement (floorplan_id, measurement_number, first_point_x_fraction, first_point_y_fraction, second_point_x_fraction,"
                   " second_point_y_fraction, distance_m) VALUES (2, 0, 0, 0, 1, 0, 9)")
    with act(db, "calibration_point_add") as point:
        db.execute("INSERT INTO calibration_point (id, floor_id, x_m, y_m, collected_ms, drawn_on_floorplan_id) VALUES (2, 1, 1, 1, 9, 2)")
    before = state(db)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY constraint failed"):
        undo(db, [measured])
    assert state(db) == before
    assert undo(db, [measured, point]) == []


def test_a_fault_undoes_the_whole_act(db) -> None:
    before = state(db), db.execute("SELECT count(*) FROM config_act").fetchone()
    with pytest.raises(sqlite3.IntegrityError), act(db, "fault"):
        db.execute("UPDATE room SET name = 'x' WHERE id = 1")
        db.execute("UPDATE room SET floor_id = 99 WHERE id = 1")
    assert (state(db), db.execute("SELECT count(*) FROM config_act").fetchone()) == before


def test_the_history_records_each_column_of_each_followed_table(db) -> None:
    triggers = {name: sql for name, sql in db.execute("SELECT name, sql FROM sqlite_temp_master WHERE type = 'trigger'")}
    named = lists()
    for table in named["needs an act"] + named["recorded with an act"]:
        for event in ("create", "update", "delete"):
            missing = [c for c in columns_of(db, table)[0] if f"SELECT '{c}'," not in triggers[f"config_{table}_{event}"]]
            assert missing == [], f"{table} {event}"


def test_the_delete_of_an_old_act_deletes_its_changes_and_keeps_the_later_acts(db) -> None:
    with act(db, "room_rename") as first:
        db.execute("UPDATE room SET name = 'Cooking' WHERE id = 1")
    undo(db, [first])
    db.execute("DELETE FROM config_act WHERE id <= ?", (first,))
    assert db.execute("SELECT undoes_config_act_id, (SELECT count(*) FROM config_change), (SELECT count(*) FROM config_change_value) FROM config_act").fetchall() == [(None, 1, 1)]
    assert db.execute("SELECT name FROM room WHERE id = 1").fetchone() == ("Kitchen",)
