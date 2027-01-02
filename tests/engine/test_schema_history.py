# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The configuration changes: what each change records, and what an undo does (storage/schema.sql, part 1)."""

from __future__ import annotations

import math
import sqlite3

import pytest

from padspan_engine.storage.configuration_changes import (
    LAST_UPDATE,
    NEEDS_ACT,
    RECORDED,
    RECORDED_WITH_ACT,
    columns_of,
    create_triggers,
)
from padspan_engine.storage.undo import acts_of_group
from schema_db import new_database
from schema_history import act, lists, undo, undo_to, write

HOUSE = """
    INSERT INTO floor (id, name, level, placed_z_m, height_m) VALUES (1, 'Ground', 0, 0, 2.8), (2, 'Upstairs', 1, 2.8, 2.8);
    INSERT INTO floorplan (id, name, floor_id, placement_is_provisional, placed_origin_x_m, placed_origin_y_m, placed_width_m, placed_depth_m,
            placed_rotation_degrees, placed_shear_degrees, floorplan_image_id) VALUES (1, 'One', 1, 0, 0, 0, 10.1, 8.7, 0, 0, 1);
    INSERT INTO room (id, floor_id, name, outline_creation_method, outline_shape) VALUES (1, 1, 'Kitchen', 'drawn', 'polygon'), (2, 1, 'Hall', 'drawn', 'polygon');
    INSERT INTO room_corner (room_id, outline_position, x_m, y_m) VALUES (1, 0, 0.1, 0.7), (1, 1, 3.3, 0.7), (1, 2, 3.3, 2.9), (2, 0, 4.1, 0.3), (2, 1, 6.7, 0.3), (2, 2, 6.7, 5.9);
    INSERT INTO device (id) VALUES (1), (2);
    INSERT INTO notification_rule (device_id, notifies_on_arrival) VALUES (1, 1);
    INSERT INTO notification_rule_room (device_id, room_id) VALUES (1, 1), (1, 2);
    INSERT INTO scanner (id, feed_type, feed_source_id) VALUES (1, 'espresense', 'r1');
    INSERT INTO house_object (id, scanner_id, floor_id, placed_x_m, placed_y_m, placed_z_m) VALUES (1, 1, 1, 0.1, 0.2, 2.4);
    INSERT INTO calibration_sender (id) VALUES (1);
    INSERT INTO calibration_point (id, floor_id, x_m, y_m, z_m, measured_ms, calibration_sender_id) VALUES (1, 1, 1.1, 1.3, 1, 1, 1);
    INSERT INTO calibration_point_signal_strength (calibration_point_id, scanner_id, median_rssi_dbm, mean_rssi_dbm, rssi_standard_deviation_db, sample_count)
        VALUES (1, 1, -60.1, -60.3, 1.7, 9)
"""


def move_floorplan(db: sqlite3.Connection) -> None:
    """Turn floorplan 1 by 0.3 radians and make it larger, with each thing on it. No place has a whole number after it."""
    along, across = 1.07 * math.cos(0.3), 1.07 * math.sin(0.3)
    db.execute(
        "UPDATE floorplan SET placed_rotation_degrees = placed_rotation_degrees + ?, placed_width_m = placed_width_m * 1.07 WHERE id = 1",
        (math.degrees(0.3),),
    )
    for table, x, y in (
        ("room_corner", "x_m", "y_m"),
        ("house_object", "placed_x_m", "placed_y_m"),
        ("calibration_point", "x_m", "y_m"),
    ):
        db.execute(f"UPDATE {table} SET {x} = {x} * ?1 - {y} * ?2, {y} = {x} * ?2 + {y} * ?1", (along, across))


def add_corner(db: sqlite3.Connection) -> None:
    """Put a corner between two others, so that each later one gets another key."""
    db.execute(
        "UPDATE room_corner SET outline_position = outline_position + 1000 WHERE room_id = 2 AND outline_position >= 1"
    )
    db.execute(
        "UPDATE room_corner SET outline_position = outline_position - 999 WHERE room_id = 2 AND outline_position >= 1000"
    )
    db.execute("INSERT INTO room_corner (room_id, outline_position, x_m, y_m) VALUES (2, 1, 5.5, 0.1)")


ACTS = {
    "floorplan_move": move_floorplan,
    "room_rename": lambda db: db.execute("UPDATE room SET name = 'Cooking' WHERE id = 1"),
    "calibration_point_delete": lambda db: db.execute("DELETE FROM calibration_point"),
    "room_corner_add": add_corner,
    "notification_rule_delete": lambda db: db.execute("DELETE FROM notification_rule"),
    "floorplan_delete": lambda db: db.execute("DELETE FROM floorplan"),
    "room_delete": lambda db: db.execute("DELETE FROM room WHERE id = 1"),
    "configuration_key_change": lambda db: db.execute(
        "INSERT INTO configuration_general (configuration_key, value) VALUES ('made_up_key', 0.1), ('other_made_up_key', 3)"
    ),
}


@pytest.fixture
def db():
    connection = new_database()
    create_triggers(connection)
    connection.execute(
        "INSERT INTO floorplan_image (id, width_pixels, height_pixels, image) VALUES (1, 100, 80, x'00'), (2, 90, 80, x'01'), (3, 10, 10, x'02')"
    )
    with act(connection, "house_setup"):
        for statement in HOUSE.split(";"):
            connection.execute(statement)
    yield connection
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == [], "a foreign key references a deleted row"
    connection.close()


def state(db: sqlite3.Connection) -> dict[str, list[str]]:
    """Each row of each table that the history follows, with the exact value and type of each column that it records."""
    return {
        table: sorted(map(repr, db.execute(f"SELECT {', '.join(columns_of(db, table).recorded)} FROM {table}")))
        for table in RECORDED
    }


def test_each_table_is_in_one_of_the_three_lists() -> None:
    with new_database() as db:
        tables = {
            name
            for (name,) in db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        }
    listed = [table for tables_of_list in lists().values() for table in tables_of_list]
    assert len(lists()) == 3
    assert sorted(listed) == sorted(tables)
    # The engine's code has the first two lists too.
    assert (set(lists()["needs an act"]), set(lists()["recorded with an act"])) == (NEEDS_ACT, RECORDED_WITH_ACT)


def test_the_history_holds_no_large_file_and_no_identity_resolving_key(db) -> None:
    for table in RECORDED:
        assert [c[1] for c in db.execute(f"PRAGMA table_info({table})") if c[2] == "BLOB"] == [], table
    assert "identifier_identity_resolving_key" not in RECORDED


# Each reference by which a delete of a recorded row changes a row that the history does not record, with what then happens.
NO_UNDO_GIVES_BACK = {
    "the engine measures, computes or asks it again": {
        "identifier_address_payload.identifier_address_id",
        "identifier_address_question.identifier_address_id",
        "identifier_address_question.device_id",
        "light_wled_saved_state.light_wled_id",
        "accuracy_test_point.calibration_point_id",
        "vacuum_map_read.vacuum_map_id",
        "vacuum_wifi_signal_strength.vacuum_id",
        "calibration_room_offset.room_id",
    },
    "what the AI answered is already in its suggestions": {
        "floorplan_ai_read.floorplan_id",
        "floorplan_ai_read.floorplan_ai_session_id",
    },
    "the score describes the time of the walk": {"accuracy_calibration_score.calibration_walk_id"},
    "the engine never deletes the parent in an act": {
        "vacuum_outing_track_point.vacuum_outing_id",
        "accuracy_calibration_score.vacuum_outing_id",
        "accuracy_calibration_score.outing_type",
        "calibration_room_offset.calibration_room_offset_batch_id",
    },
    "the alarm or the error is over": {"vacuum_tag_alarm.vacuum_id", "vacuum_error_stop.vacuum_id"},
    "the comment of the history names the lost reference": {
        "guest_stay.device_id",
        "vacuum_tag_alarm.room_id",
        "vacuum_error_stop.room_id",
    },
}


def test_each_row_that_no_undo_gives_back_is_known(db) -> None:
    named = lists()
    found = {
        f"{table}.{key[3]}"
        for table in named["never recorded"]
        for key in db.execute(f"PRAGMA foreign_key_list({table})")
        if key[6] != "RESTRICT" and key[2] not in named["never recorded"]
    }
    assert found == set().union(*NO_UNDO_GIVES_BACK.values())


def test_a_change_holds_the_value_before_it_and_after_it(db) -> None:
    with act(db, "scanner_change") as number:
        db.execute("UPDATE house_object SET placed_x_m = 0.123456789012345, name = 'Shelf' WHERE id = 1")
    change = db.execute(
        "SELECT id, table_name, row_key, change_type FROM configuration_change WHERE configuration_act_id = ?",
        (number,),
    ).fetchall()
    assert [tuple(c)[1:] for c in change] == [("house_object", "[1]", "update")]
    values = db.execute(
        "SELECT column_name, before_value, after_value FROM configuration_change_value WHERE configuration_change_id = ? ORDER BY 1",
        (change[0][0],),
    ).fetchall()
    assert values == [("name", None, "Shelf"), ("placed_x_m", 0.1, 0.123456789012345)]


def test_an_update_that_changes_nothing_records_no_change(db) -> None:
    with act(db, "scanner_change") as number:
        db.execute("UPDATE house_object SET placed_x_m = placed_x_m")
    assert db.execute(
        "SELECT count(*) FROM configuration_change WHERE configuration_act_id = ?", (number,)
    ).fetchone() == (0,)


def test_a_row_that_a_foreign_key_deletes_is_in_the_history(db) -> None:
    with act(db, "notification_rule_delete") as number:
        db.execute("DELETE FROM notification_rule")
    deleted = db.execute(
        "SELECT table_name, row_key FROM configuration_change WHERE configuration_act_id = ? AND change_type = 'delete' ORDER BY 1, 2",
        (number,),
    ).fetchall()
    assert deleted == [
        ("notification_rule", "[1]"),
        ("notification_rule_room", "[1,1]"),
        ("notification_rule_room", "[1,2]"),
    ]


def test_a_change_with_no_act_is_refused_and_the_engines_own_write_is_not(db) -> None:
    acts = db.execute("SELECT count(*) FROM configuration_change").fetchone()
    for statement in (
        "INSERT INTO room (name) VALUES ('Hall 2')",
        "UPDATE room SET name = 'x'",
        "DELETE FROM notification_rule",
    ):
        with pytest.raises(sqlite3.IntegrityError, match="a change to the configuration needs an act"):
            db.execute(statement)
    db.execute("INSERT INTO device (device_type) VALUES ('phone')")
    db.execute("INSERT INTO configuration_general (configuration_key, value) VALUES ('made_up_key', 1)")
    assert db.execute("SELECT count(*) FROM configuration_change").fetchone() == acts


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
    newest = db.execute("SELECT max(id) FROM configuration_act").fetchone()[0]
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
        db.execute(
            "INSERT INTO house_object (id, floor_id, placed_x_m, placed_y_m, placed_z_m, form_type, width_m, depth_m) VALUES (2, 1, 1, 1, 0, 'stairs', 1, 3)"
        )
    assert undo(db, acts_of_group(db, first)) == []
    assert state(db) == before


def test_the_undo_of_an_older_act_keeps_what_a_later_act_updated(db) -> None:
    with act(db, "floorplan_move") as moved:
        move_floorplan(db)
    with act(db, "scanner_move"):
        db.execute("UPDATE house_object SET placed_x_m = 7.7")
    assert undo(db, [moved]) == [("house_object", "[1]", "changed_later")]
    assert db.execute(
        "SELECT placed_x_m, (SELECT x_m FROM room_corner WHERE room_id = 1 AND outline_position = 0) FROM house_object"
    ).fetchone() == (7.7, 0.1)


def test_the_undo_creates_no_row_whose_place_another_row_has(db) -> None:
    with act(db, "room_corner_delete") as deleted:
        db.execute("DELETE FROM room_corner WHERE room_id = 1 AND outline_position = 2")
    with act(db, "room_corner_add"):
        db.execute("INSERT INTO room_corner (room_id, outline_position, x_m, y_m) VALUES (1, 2, 9.9, 9.9)")
    assert undo(db, [deleted]) == [("room_corner", "[3]", "place_taken")]


def test_a_new_room_with_a_measured_history_is_retired(db) -> None:
    with act(db, "room_add") as added:
        db.execute("INSERT INTO room (id, floor_id, name) VALUES (3, 1, 'Pantry')")
    db.execute(
        "INSERT INTO positioning_room_span (device_id, room_id, start_ms, end_ms, start_reason) VALUES (1, 3, 5, 6, 'arrival')"
    )
    assert undo(db, [added]) == [("room", "[3]", "retired")]
    assert db.execute("SELECT retired_ms IS NOT NULL FROM room WHERE id = 3").fetchone() == (1,)


def test_a_foreign_key_to_a_row_that_no_undo_creates_follows_its_own_delete_rule(db) -> None:
    # Device 2 is not known, so the engine deletes it by itself and with no act.
    with act(db, "scanner_change"):
        db.execute("UPDATE scanner SET device_id = 2")
        db.execute("INSERT INTO identifier_address_refusal (device_id, address) VALUES (2, '5A:5A:5A:00:00:11')")
    with act(db, "scanner_clear_device") as cleared:
        db.execute("UPDATE scanner SET device_id = NULL")
        db.execute("DELETE FROM identifier_address_refusal")
    db.execute("DELETE FROM device WHERE id = 2")
    assert sorted(undo(db, [cleared])) == [
        ("identifier_address_refusal", '[2,"5A:5A:5A:00:00:11"]', "parent_deleted"),
        ("scanner", "[1]", "parent_deleted"),
    ]
    assert db.execute(
        "SELECT device_id, (SELECT count(*) FROM identifier_address_refusal) FROM scanner"
    ).fetchone() == (None, 0)


def test_an_undo_gives_back_what_a_person_decided_about_an_outing(db) -> None:
    with act(db, "vacuum_add"):
        db.execute("INSERT INTO vacuum (id, list_position, network_address) VALUES (1, 0, 'one.made.up')")
        db.execute("INSERT INTO calibration_sender (id) VALUES (7)")
    # The engine itself writes what the vacuum did, with no act.
    db.execute(
        "INSERT INTO vacuum_outing (id, vacuum_id, outing_type, start_ms, end_ms, end_reason, started_outside, calibration_points_influence)"
        " VALUES (1, 1, 'full', 1, 2, 'docked', 0, 'low')"
    )
    db.execute(
        "INSERT INTO vacuum_standstill (id, vacuum_id, vacuum_outing_id, standstill_type, calibration_point_decision) VALUES (1, 1, 1, 'pause', 'created')"
    )
    db.execute(
        "INSERT INTO calibration_point (id, creation_method, measured_ms, calibration_sender_id, vacuum_outing_id, vacuum_standstill_id) VALUES (50, 'vacuum', 1, 7, 1, 1)"
    )
    state = (
        "SELECT o.calibration_points_influence, o.excluded_by_user, s.calibration_point_decision, (SELECT count(*) FROM calibration_point WHERE id = 50)"
        " FROM vacuum_outing o JOIN vacuum_standstill s ON s.vacuum_outing_id = o.id"
    )
    before = db.execute(state).fetchone()
    with act(db, "vacuum_points_influence_change") as slider:
        db.execute("UPDATE vacuum_outing SET calibration_points_influence = 'high'")
    with act(db, "calibration_point_delete") as point:
        db.execute("DELETE FROM calibration_point WHERE id = 50")
        db.execute("UPDATE vacuum_standstill SET calibration_point_decision = 'deleted_by_user'")
    with act(db, "vacuum_outing_exclude") as outing:
        db.execute("UPDATE vacuum_outing SET excluded_by_user = 1")
        db.execute("UPDATE vacuum_standstill SET calibration_point_decision = NULL")
    assert db.execute(state).fetchone() == ("high", 1, None, 0)
    assert undo(db, [outing]) == []
    assert db.execute(state).fetchone() == ("high", 0, "deleted_by_user", 0)
    assert undo(db, [point, slider]) == []
    assert db.execute(state).fetchone() == before


def test_a_cut_of_an_image_and_its_undo_change_one_row(db) -> None:
    with act(db, "floorplan_measure"):
        db.execute("UPDATE floorplan SET placement_is_provisional = 0")
        db.execute(
            "INSERT INTO floorplan_known_length (floorplan_id, known_length_number, first_point_x_fraction, first_point_y_fraction, second_point_x_fraction,"
            " second_point_y_fraction, length_m) VALUES (1, 1, 0.2, 0.5, 0.7, 0.5, 5)"
        )
    place = (
        "SELECT f.placed_origin_x_m, f.placed_width_m, f.floorplan_image_id, k.first_point_x_fraction, f.shown_left_fraction"
        " FROM floorplan f JOIN floorplan_known_length k ON k.floorplan_id = f.id"
    )
    before = db.execute(place).fetchone()
    with act(db, "floorplan_image_cut") as cut:
        db.execute("UPDATE floorplan SET shown_left_fraction = 0.1, shown_bottom_fraction = 0.8")
    assert db.execute(place).fetchone() == (*before[:4], 0.1)
    changed = db.execute(
        "SELECT table_name, count(*) FROM configuration_change WHERE configuration_act_id = ? GROUP BY table_name",
        (cut,),
    ).fetchall()
    assert changed == [("floorplan", 1)]
    assert undo(db, [cut]) == []
    assert db.execute(place).fetchone() == before


def test_the_undo_of_a_replaced_image_finds_the_old_image(db) -> None:
    with act(db, "floorplan_image_replace") as cut:
        db.execute("UPDATE floorplan SET floorplan_image_id = 2")
    # The retention deletes an image that neither a floorplan nor the history references.
    db.execute(
        "DELETE FROM floorplan_image WHERE id NOT IN (SELECT floorplan_image_id FROM floorplan)"
        " AND id NOT IN (SELECT coalesce(v.before_value, v.after_value) FROM configuration_change_value v WHERE v.column_name = 'floorplan_image_id')"
    )
    assert undo(db, [cut]) == []
    assert db.execute(
        "SELECT i.id, i.width_pixels FROM floorplan f JOIN floorplan_image i ON i.id = f.floorplan_image_id"
    ).fetchone() == (1, 100)
    assert db.execute("SELECT id FROM floorplan_image").fetchall() == [(1,), (2,)]


def test_the_undo_of_the_first_measurement_makes_the_placement_provisional_again(db) -> None:
    with act(db, "floorplan_add"):
        db.execute(
            "INSERT INTO floorplan (id, name, floor_id, placed_origin_x_m, placed_origin_y_m, placed_width_m, placed_depth_m, placed_rotation_degrees, placed_shear_degrees,"
            " floorplan_image_id) VALUES (2, 'Two', 1, 0, 0, 5, 5, 0, 0, 3)"
        )
    before = state(db)
    with act(db, "floorplan_measure") as measured:
        db.execute("UPDATE floorplan SET placement_is_provisional = 0 WHERE id = 2")
        db.execute(
            "INSERT INTO floorplan_known_length (floorplan_id, known_length_number, first_point_x_fraction, first_point_y_fraction, second_point_x_fraction,"
            " second_point_y_fraction, length_m) VALUES (2, 1, 0, 0, 1, 0, 9)"
        )
    assert undo(db, [measured]) == []
    assert state(db) == before


def test_a_fault_undoes_the_whole_act(db) -> None:
    before = state(db), db.execute("SELECT count(*) FROM configuration_act").fetchone()
    with pytest.raises(sqlite3.IntegrityError), act(db, "fault"):
        db.execute("UPDATE room SET name = 'x' WHERE id = 1")
        db.execute("UPDATE room SET floor_id = 99 WHERE id = 1")
    assert (state(db), db.execute("SELECT count(*) FROM configuration_act").fetchone()) == before


def test_the_history_records_each_column_of_each_followed_table(db) -> None:
    triggers = {
        name: sql for name, sql in db.execute("SELECT name, sql FROM sqlite_temp_master WHERE type = 'trigger'")
    }
    for table in RECORDED:
        for event in ("create", "update", "delete"):
            missing = [
                c for c in columns_of(db, table).names if f"SELECT '{c}'," not in triggers[f"config_{table}_{event}"]
            ]
            assert tuple(missing) == LAST_UPDATE, f"{table} {event}"


# -- who and when --------------------------------------------------------------------------------------------------------

WHO_AND_WHEN = "SELECT created_ms, created_by, updated_ms, updated_by FROM "


def test_the_undo_of_a_merge_of_two_devices_separates_them_again(db) -> None:
    db.executescript("""
        INSERT INTO device (id, name, tracking_choice) VALUES (3, 'Keys', 'followed');
        INSERT INTO identifier_address (id, address, device_id, device_proof, device_proven_ms, first_heard_ms, last_heard_ms)
            VALUES (1, '5A:5A:5A:00:00:01', 1, 'first_address', 1, 1, 1), (2, '5A:5A:5A:00:00:02', 3, 'first_address', 1, 1, 1);
        INSERT INTO positioning_room_span (device_id, start_ms, end_ms, room_id, start_reason) VALUES (1, 1, 5, 1, 'arrival'), (3, 3, 9, 2, 'arrival');
        INSERT INTO positioning_device_location (device_id, solved_ms, room_id) VALUES (1, 4, 1), (3, 4, 2);""")
    before, history = state(db), [
        db.execute(f"SELECT * FROM {table}").fetchall()
        for table in ("positioning_room_span", "positioning_device_location")
    ]
    with act(db, "device_merge") as merge:
        db.execute("UPDATE identifier_address SET device_id = 1 WHERE device_id = 3")
        db.execute("UPDATE device SET name = 'Keys', tracking_choice = 'followed' WHERE id = 1")
        db.execute("UPDATE device SET name = NULL, tracking_choice = NULL, merged_into = 1 WHERE id = 3")
    assert state(db) != before
    assert undo(db, [merge]) == []
    assert state(db) == before
    assert [
        db.execute(f"SELECT * FROM {table}").fetchall()
        for table in ("positioning_room_span", "positioning_device_location")
    ] == history


@pytest.mark.parametrize("heard_again", [False, True])
def test_the_undo_of_the_delete_of_a_device_gives_its_advertised_identity_back(db, heard_again) -> None:
    with act(db, "device_add"):
        db.execute(
            "INSERT INTO identifier_advertised_identity (id, identity_type, uuid, major, minor) VALUES (1, 'ibeacon', '00000000-0000-0000-0000-000000000001', 1, 1)"
        )
        db.execute("INSERT INTO device (id, name) VALUES (3, 'Keys')")
        db.execute(
            "INSERT INTO identifier_advertised_identity_device (identifier_advertised_identity_id, device_id) VALUES (1, 3)"
        )
    before = state(db)
    with act(db, "device_delete") as deleted:
        db.execute("DELETE FROM device WHERE id = 3")
    if heard_again:
        # The beacon continues to send, so the identity gets a device that nobody identified. The engine deletes it before the undo.
        with write(db, author=1, now=5):
            db.execute("INSERT INTO device (id) VALUES (4)")
            db.execute(
                "INSERT INTO identifier_advertised_identity_device (identifier_advertised_identity_id, device_id) VALUES (1, 4)"
            )
        with write(db, author=1, now=6):
            db.execute("DELETE FROM device WHERE id = 4 AND id NOT IN (SELECT id FROM device_known)")
    assert undo(db, [deleted]) == []
    assert state(db) == before


@pytest.fixture
def actors(db):
    """Author 2 is the engine, and author 3 is a second person."""
    db.execute(
        "INSERT INTO author (id, author_type, home_assistant_user_id) VALUES (2, 'engine', NULL), (3, 'user', 'other-made-up-user')"
    )
    return db


def test_a_row_says_who_created_it_and_who_updated_it_last(actors) -> None:
    with act(actors, "room_rename", author=3, now=70):
        actors.execute("UPDATE room SET name = 'Cooking' WHERE id = 1")
    assert actors.execute(WHO_AND_WHEN + "room ORDER BY id").fetchall() == [(1, 1, 70, 3), (1, 1, 1, 1)]
    # The engine's own write is not an act, and the row says so too.
    with write(actors, author=2, now=80):
        actors.execute("UPDATE device SET manufacturer = 'Made-up manufacturer' WHERE id = 1")
    assert actors.execute(WHO_AND_WHEN + "device WHERE id = 1").fetchone() == (1, 1, 80, 2)


def test_an_update_by_a_foreign_key_says_who_and_when_too(actors) -> None:
    with act(actors, "device_merge", author=3, now=70):
        actors.execute("UPDATE notification_rule SET device_id = 2")
    assert actors.execute(WHO_AND_WHEN + "notification_rule_room").fetchall() == [(1, 1, 70, 3), (1, 1, 70, 3)]


def test_an_update_with_no_author_is_refused(actors) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="an update needs an author"):
        actors.execute("UPDATE device SET manufacturer = 'Made-up manufacturer' WHERE id = 1")


def test_an_undo_keeps_who_created_the_row_and_is_its_last_update(actors) -> None:
    with act(actors, "room_add", author=3, now=60):
        actors.execute(
            "INSERT INTO room (id, name, created_ms, created_by, updated_ms, updated_by) VALUES (3, 'Pantry', 60, 3, 60, 3)"
        )
    with act(actors, "room_delete", now=70) as deleted:
        actors.execute("DELETE FROM room WHERE id = 3")
    assert undo(actors, [deleted], now=80) == []
    assert actors.execute(WHO_AND_WHEN + "room WHERE id = 3").fetchone() == (60, 3, 80, 1)


def test_the_delete_of_an_old_act_deletes_its_changes_and_keeps_the_later_acts(db) -> None:
    with act(db, "room_rename") as first:
        db.execute("UPDATE room SET name = 'Cooking' WHERE id = 1")
    undo(db, [first])
    db.execute("DELETE FROM configuration_act WHERE id <= ?", (first,))
    assert db.execute(
        "SELECT undoes_act_id, (SELECT count(*) FROM configuration_change), (SELECT count(*) FROM configuration_change_value) FROM configuration_act"
    ).fetchall() == [(None, 1, 1)]
    assert db.execute("SELECT name FROM room WHERE id = 1").fetchone() == ("Kitchen",)
