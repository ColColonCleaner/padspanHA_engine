# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""What the database schema does by itself at a delete, a move and an undo, and what it refuses (storage/schema.sql).

Each test makes a new database with one made-up house, does one act, and looks at what stays.
"""
from __future__ import annotations

import sqlite3

import pytest
from schema_db import new_database

# On floorplan 1 there is one of each thing. The house holds one more of each kind that is on no floorplan.
HOUSE = """
    INSERT INTO floor (id, name, storey_number) VALUES (1, 'Ground', 0), (2, 'Upstairs', 1);
    INSERT INTO floorplan (id, name, floor_id, floorplan_type, placement_is_provisional, placed_origin_x_m, placed_origin_y_m, placed_width_m,
            placed_height_m, placed_ms, image_width_pixels, image_height_pixels, image_updated_ms, created_ms, updated_ms)
        VALUES (1, 'One', 1, 'to_scale', 1, 0, 0, 10, 8, 1, 100, 80, 1, 1, 1), (2, 'Two', 1, 'scan', 1, 0, 0, 10, 8, 1, 100, 80, 1, 1, 1);
    INSERT INTO room (id, floor_id, name, outline_made_by, drawn_on_floorplan_id) VALUES (1, 1, 'Kitchen', 'person', 1), (2, 1, 'Hall', 'person', NULL);
    INSERT INTO room_wall (room_id, outline_position, corner_x_m, corner_y_m) VALUES (1, 0, 0, 0), (1, 1, 1, 0), (1, 2, 1, 1), (2, 0, 5, 5), (2, 1, 6, 5), (2, 2, 6, 6);
    INSERT INTO entity (id, home_assistant_entity_id, placed_floor_id, placed_x_m, placed_y_m, height_above_floor_m, drawn_on_floorplan_id)
        VALUES (1, 'light.strip', 1, 1, 1, 2.0, 1), (2, 'light.desk', 1, 2, 2, NULL, NULL), (3, 'binary_sensor.door', NULL, NULL, NULL, NULL, NULL);
    INSERT INTO house3d_piece (id, placed_floor_id, creation_method, placed_x_m, placed_y_m, drawn_on_floorplan_id) VALUES (1, 1, 'build', 1, 1, 1), (2, 1, 'build', 5, 5, NULL);
    INSERT INTO entity_light_run (entity_id, facing_direction) VALUES (1, 'down');
    INSERT INTO entity_light_run (entity_id, facing_direction, house3d_piece_id) VALUES (2, 'down', 1);
    INSERT INTO entity_light_run_point (entity_id, line_position, x_m, y_m, height_m) VALUES (1, 0, 0, 0, 1), (1, 1, 1, 0, 1), (2, 0, 0, 0, 1), (2, 1, 1, 0, 1);
    INSERT INTO floor_barrier (id, floor_id, drawn_on_floorplan_id, list_position, barrier_type, state_entity_id) VALUES (1, 1, 1, 0, 'door', 3), (2, 1, NULL, 1, 'built_wall', NULL);
    INSERT INTO floor_barrier_point VALUES (1, 'door', 0, 0, 0), (1, 'door', 1, 1, 0), (2, 'built_wall', 0, 0, 0), (2, 'built_wall', 1, 1, 0);
    INSERT INTO floor_barrier_door (floor_barrier_id, door_type) VALUES (1, 'sliding');
    INSERT INTO subzone (id, floor_id, drawn_on_floorplan_id, room_id, name) VALUES (1, 1, 1, 1, 'Desk'), (2, 1, NULL, 2, 'Sofa');
    INSERT INTO subzone_corner VALUES (1, 0, 0, 0), (1, 1, 1, 0), (1, 2, 1, 1);
    INSERT INTO receiver (id, feed_source_id, placed_floor_id, placed_x_m, placed_y_m, height_above_floor_m, drawn_on_floorplan_id)
        VALUES (1, 'r1', 1, 1, 1, 2.4, 1), (2, 'r2', 1, 5, 5, 2.4, NULL);
    INSERT INTO device (id, known, created_ms) VALUES (1, 1, 1), (2, 1, 1);
    INSERT INTO device_place (device_id, floor_id, drawn_on_floorplan_id, x_m, y_m) VALUES (1, 1, 1, 1, 1), (2, 1, NULL, 5, 5);
    INSERT INTO calibration_sender (id, device_id) VALUES (1, 1);
"""
# Each table whose rows a person draws on a floorplan, with the column of the floor.
THINGS = {"room": "floor_id", "floor_barrier": "floor_id", "subzone": "floor_id", "device_place": "floor_id", "receiver": "placed_floor_id",
          "entity": "placed_floor_id", "house3d_piece": "placed_floor_id"}
POINT_ON_FLOORPLAN = "INSERT INTO calibration_point (id, floor_id, x_m, y_m, collected_ms, drawn_on_floorplan_id) VALUES (1, 1, 1, 1, 1, 1)"
DELETE_FLOORPLAN = "DELETE FROM floorplan WHERE id = 1"


@pytest.fixture
def db():
    """The house, with a provisional place for each floorplan: nobody measured one."""
    connection = new_database()
    connection.executescript(HOUSE)
    yield connection
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == [], "a link names a row that is gone"
    connection.close()


@pytest.fixture
def measured(db):
    """The house after a person measured floorplan 1."""
    db.execute("UPDATE floorplan SET placement_is_provisional = 0 WHERE id = 1")
    return db


def delete_floorplan(db: sqlite3.Connection) -> None:
    """Delete floorplan 1 as the engine does it where a person measured the floorplan: each thing on it stays."""
    for table in [*THINGS, "calibration_point"]:
        db.execute(f"UPDATE {table} SET drawn_on_floorplan_id = NULL WHERE drawn_on_floorplan_id = 1")
    db.execute(DELETE_FLOORPLAN)


def row(db: sqlite3.Connection, sql: str) -> tuple:
    return tuple(db.execute(sql).fetchone())


def refused(db: sqlite3.Connection, sql: str) -> str:
    with pytest.raises(sqlite3.IntegrityError) as error:
        db.execute(sql)
    return str(error.value)


# -- a floorplan -----------------------------------------------------------------------------------------------------

def test_each_thing_on_a_floorplan_goes_with_it_to_another_floor(measured) -> None:
    measured.execute(POINT_ON_FLOORPLAN)
    measured.execute("UPDATE floorplan SET floor_id = 2 WHERE id = 1")
    for table, column in {**THINGS, "calibration_point": "floor_id"}.items():
        assert row(measured, f"SELECT count(*) FROM {table} WHERE {column} = 2") == (1,), table
    assert row(measured, "SELECT count(*) FROM subzone s JOIN room r ON r.id = s.room_id AND r.floor_id = s.floor_id") == (2,)


def test_a_subzone_in_a_room_that_stays_behind_keeps_its_floorplan_on_the_floor(measured) -> None:
    measured.execute("UPDATE subzone SET drawn_on_floorplan_id = 1 WHERE id = 2")
    assert refused(measured, "UPDATE floorplan SET floor_id = 2 WHERE id = 1") == "FOREIGN KEY constraint failed"
    measured.execute("UPDATE subzone SET room_id = NULL WHERE id = 2")
    measured.execute("UPDATE floorplan SET floor_id = 2 WHERE id = 1")
    assert row(measured, "SELECT floor_id FROM subzone WHERE id = 2") == (2,)


def test_each_thing_on_a_floorplan_refuses_its_delete_until_the_engine_took_it_off(measured) -> None:
    measured.execute(POINT_ON_FLOORPLAN)
    measured.execute("INSERT INTO floorplan_image VALUES (1, x'00')")
    before = {table: row(measured, f"SELECT count(*) FROM {table}") for table in [*THINGS, "calibration_point", "room_wall", "entity_light_run_point"]}
    # The subzone goes first, because it stands in a room of the same floor.
    for table in [*THINGS, "calibration_point"]:
        assert refused(measured, DELETE_FLOORPLAN) == "FOREIGN KEY constraint failed", table
        measured.execute(f"UPDATE {table} SET drawn_on_floorplan_id = NULL WHERE drawn_on_floorplan_id = 1")
    measured.execute(DELETE_FLOORPLAN)
    assert {table: row(measured, f"SELECT count(*) FROM {table}") for table in before} == before
    assert row(measured, "SELECT placed_x_m, height_above_floor_m FROM receiver WHERE id = 1") == (1.0, 2.4)
    assert row(measured, "SELECT count(*) FROM floorplan_image") == (0,)


def test_a_floorplan_with_a_provisional_place_refuses_its_delete_too(db) -> None:
    assert refused(db, DELETE_FLOORPLAN) == "FOREIGN KEY constraint failed"


def test_a_floorplan_with_a_provisional_place_takes_no_measured_fact(db) -> None:
    measurement = ("INSERT INTO floorplan_reference_measurement (floorplan_id, measurement_number, first_point_x_fraction, first_point_y_fraction, second_point_x_fraction,"
                   " second_point_y_fraction, distance_m) VALUES (1, 0, 0, 0, 1, 0, 9)")
    for statement in (measurement, POINT_ON_FLOORPLAN):
        assert refused(db, statement) == "FOREIGN KEY constraint failed", statement
    db.execute("UPDATE floorplan SET placement_is_provisional = 0 WHERE id = 1")
    db.execute(measurement)
    db.execute(POINT_ON_FLOORPLAN)
    delete_floorplan(db)
    assert row(db, "SELECT (SELECT count(*) FROM floorplan_reference_measurement), (SELECT count(*) FROM calibration_point)") == (0, 1)


# -- an act that a person can take back --------------------------------------------------------------------------------

@pytest.fixture
def corrected(measured):
    """Floorplan 1 has a correction from the room scan of floorplan 2, and three more acts stand in the list."""
    measured.executescript("""
        INSERT INTO floorplan_file (floorplan_id, floorplan_type) VALUES (2, 'scan');
        INSERT INTO floorplan_file_room (floorplan_id, file_room_number, room_id, room_decided_by) VALUES (2, 0, 1, 'person');
        INSERT INTO floorplan_ai_session (id, session_type, start_ms) VALUES (1, 'stairs_and_lights', 1);
        INSERT INTO undo_act (id, act_type, corrected_floorplan_id, floorplan_ai_session_id, acted_ms)
            VALUES (1, 'floorplan_correction', 1, NULL, 5), (2, 'point_removal', NULL, NULL, 6), (3, 'receiver_levels_set_aside', NULL, NULL, 7),
                   (4, 'floorplan_ai_session', NULL, 1, 8);
        INSERT INTO undo_act_floorplan_placement VALUES (1, 1, 1, 0, 0, 9, 8, 0, 0, 0);
        INSERT INTO undo_act_change (undo_act_id, change_number, room_id, line_position, before_floor_id, before_x_m, before_y_m, after_floor_id, after_x_m, after_y_m)
            VALUES (1, 0, 1, 0, 1, 0, 0, 1, 1, 1);
        INSERT INTO undo_act_change (undo_act_id, change_number, receiver_id, before_calibration_start_ms) VALUES (3, 0, 1, NULL);
        INSERT INTO floorplan_reference_measurement (floorplan_id, measurement_number, first_point_x_fraction, first_point_y_fraction, second_point_x_fraction,
            second_point_y_fraction, distance_m) VALUES (1, 0, 0, 0, 1, 0, 9);
        INSERT INTO calibration_point (id, x_m, y_m, collected_ms, set_aside_undo_act_id) VALUES (1, 1, 1, 1, 2), (2, 1, 1, 1, NULL);
        INSERT INTO calibration_receiver_level (calibration_point_id, receiver_id, median_rssi_dbm, mean_rssi_dbm, rssi_standard_deviation_db, sample_count, set_aside_undo_act_id)
            VALUES (1, 1, -60, -60, 1, 9, NULL), (2, 1, -60, -60, 1, 9, 3), (2, 2, -60, -60, 1, 9, NULL);""")
    return measured


def test_a_floorplan_has_one_correction_to_take_back(corrected) -> None:
    second = "INSERT INTO undo_act (act_type, corrected_floorplan_id, acted_ms) VALUES ('floorplan_correction', 1, 9)"
    assert refused(corrected, second) == "UNIQUE constraint failed: undo_act.corrected_floorplan_id"


def test_the_undo_of_a_correction_outlives_the_scan_that_it_came_from(corrected) -> None:
    corrected.execute("INSERT INTO floorplan_image VALUES (2, x'00')")
    corrected.execute("DELETE FROM floorplan WHERE id = 2")
    assert row(corrected, "SELECT (SELECT count(*) FROM floorplan_file_room), (SELECT count(*) FROM floorplan_image)") == (0, 0)
    assert row(corrected, "SELECT corrected_floorplan_id, (SELECT count(*) FROM undo_act_floorplan_placement) FROM undo_act WHERE id = 1") == (1, 1)


def test_an_act_leaves_the_list_after_what_it_set_aside(corrected) -> None:
    # What the act set aside refuses the delete of the act, so an undo that forgets a row loses nothing.
    for act in (2, 3):
        assert refused(corrected, f"DELETE FROM undo_act WHERE id = {act}") == "FOREIGN KEY constraint failed"
    corrected.execute("DELETE FROM calibration_point WHERE set_aside_undo_act_id = 2")
    corrected.execute("DELETE FROM undo_act WHERE id = 2")
    assert corrected.execute("SELECT id FROM calibration_point").fetchall() == [(2,)]
    corrected.execute("DELETE FROM calibration_receiver_level WHERE set_aside_undo_act_id = 3")
    corrected.execute("DELETE FROM undo_act WHERE id = 3")
    assert corrected.execute("SELECT calibration_point_id, receiver_id FROM calibration_receiver_level").fetchall() == [(2, 2)]


def test_the_undo_of_a_correction_waits_for_each_measured_fact_on_the_floorplan(corrected) -> None:
    corrected.execute("INSERT INTO calibration_point (id, floor_id, x_m, y_m, collected_ms, drawn_on_floorplan_id) VALUES (3, 1, 1, 1, 9, 1)")
    provisional = "UPDATE floorplan SET placement_is_provisional = 1 WHERE id = 1"
    for fact in ("floorplan_reference_measurement", "calibration_point WHERE id = 3"):
        assert refused(corrected, provisional) == "FOREIGN KEY constraint failed", fact
        corrected.execute(f"DELETE FROM {fact}")
    corrected.execute(provisional)


def test_a_change_outlives_the_floorplan_that_its_thing_was_on(corrected) -> None:
    corrected.execute("UPDATE undo_act_change SET before_drawn_on_floorplan_id = 2, before_outline_made_by = 'starter_house' WHERE room_id = 1")
    corrected.execute("DELETE FROM floorplan WHERE id = 2")
    assert row(corrected, "SELECT before_drawn_on_floorplan_id, before_outline_made_by, before_x_m FROM undo_act_change WHERE room_id = 1") == (None, "starter_house", 0.0)


def test_a_move_of_the_things_can_go_back_after_the_delete_of_the_first_floorplan(corrected) -> None:
    corrected.executescript("""
        UPDATE undo_act SET corrected_floorplan_id = NULL, act_type = 'point_move' WHERE id = 1;
        INSERT INTO undo_act (id, act_type, target_floorplan_id, acted_ms) VALUES (5, 'floorplan_things_move', 1, 9);
        INSERT INTO undo_act_change (undo_act_id, change_number, receiver_id, before_floor_id, before_x_m, before_y_m, before_drawn_on_floorplan_id, after_floor_id, after_x_m, after_y_m)
            VALUES (5, 0, 1, 1, 1, 1, 2, 1, 1, 1);
        DELETE FROM floorplan WHERE id = 2;""")
    # The act says which floorplan took the things. The undo takes them off that one, and they keep their place.
    changed = ("SELECT c.receiver_id, c.before_x_m, c.before_drawn_on_floorplan_id FROM undo_act a JOIN undo_act_change c ON c.undo_act_id = a.id"
               " JOIN receiver r ON r.id = c.receiver_id AND r.drawn_on_floorplan_id = a.target_floorplan_id WHERE a.id = 5")
    assert row(corrected, changed) == (1, 1.0, None)
    delete_floorplan(corrected)
    assert row(corrected, "SELECT count(*) FROM undo_act WHERE id = 5") == (0,)


def test_the_act_of_a_correction_goes_with_the_floorplan(corrected) -> None:
    delete_floorplan(corrected)
    assert row(corrected, "SELECT count(*), min(id) FROM undo_act") == (3, 2)
    assert row(corrected, "SELECT (SELECT count(*) FROM undo_act_change WHERE undo_act_id = 1), (SELECT count(*) FROM undo_act_floorplan_placement)") == (0, 0)


# -- a session of the AI ---------------------------------------------------------------------------------------------

@pytest.fixture
def proposed(corrected):
    """The session has a read of each of the two floorplans, and a suggestion with each of two answers."""
    corrected.executescript("""
        INSERT INTO floorplan_ai_read (floorplan_ai_session_id, read_number, floorplan_id, start_ms) VALUES (1, 0, 1, 1), (1, 1, 2, 1);
        INSERT INTO floorplan_ai_suggestion (id, floorplan_ai_session_id, floorplan_id, suggestion_number, suggestion_type, x_fraction, y_fraction, proposal, house3d_piece_id, answer)
            VALUES (1, 1, 1, 1, 'stairs', 0.5, 0.5, '{}', 1, 'new'), (2, 1, 2, 2, 'light', 0.2, 0.2, '{}', NULL, 'wrong');
        DELETE FROM entity_light_run WHERE house3d_piece_id = 1;""")
    return corrected


def test_a_session_that_goes_leaves_what_a_person_called_wrong(proposed) -> None:
    # The delete is refused while a suggestion with another answer names the session.
    assert refused(proposed, "DELETE FROM floorplan_ai_session") == "CHECK constraint failed: floorplan_ai_suggestion_without_session_is_wrong"
    proposed.execute("DELETE FROM floorplan_ai_suggestion WHERE answer IS NOT 'wrong'")
    proposed.execute("DELETE FROM floorplan_ai_session")
    assert proposed.execute("SELECT id, floorplan_ai_session_id FROM floorplan_ai_suggestion").fetchall() == [(2, None)]
    assert row(proposed, "SELECT (SELECT count(*) FROM floorplan_ai_read), (SELECT count(*) FROM undo_act WHERE id = 4)") == (0, 0)


def test_a_floorplan_that_goes_takes_what_the_ai_read_and_proposed_on_it(proposed) -> None:
    delete_floorplan(proposed)
    assert proposed.execute("SELECT read_number FROM floorplan_ai_read").fetchall() == [(1,)]
    assert proposed.execute("SELECT id FROM floorplan_ai_suggestion").fetchall() == [(2,)]


def test_a_wrong_railing_outlives_the_suggested_stairs_that_it_stands_beside(proposed) -> None:
    proposed.executescript("""
        INSERT INTO floorplan_ai_suggestion (id, floorplan_ai_session_id, floorplan_id, suggestion_number, suggestion_type, x_fraction, y_fraction, proposal,
                stairs_suggestion_id, answer, wrong_reason)
            VALUES (3, 1, 1, 3, 'railing', 0.5, 0.5, '{}', 1, 'wrong', 'nothing_there');
        DELETE FROM floorplan_ai_suggestion WHERE answer IS NOT 'wrong';
        DELETE FROM floorplan_ai_session;""")
    assert row(proposed, "SELECT floorplan_ai_session_id, stairs_suggestion_id, wrong_reason FROM floorplan_ai_suggestion WHERE id = 3") == (None, None, "nothing_there")


def test_a_suggestion_outlives_the_stairs_that_it_became(proposed) -> None:
    proposed.execute("DELETE FROM house3d_piece WHERE id = 1")
    assert row(proposed, "SELECT house3d_piece_id, answer FROM floorplan_ai_suggestion WHERE id = 1") == (None, "new")


# -- a device ----------------------------------------------------------------------------------------------------------

@pytest.fixture
def identified(db):
    """Device 1 has each kind of identifier, and rows of other parts name it."""
    db.executescript("""
        INSERT INTO identifier_address (id, address, device_id, device_proof, device_proven_ms, first_heard_ms, last_heard_ms) VALUES (1, '5A:5A:5A:00:00:01', 1, 'first', 1, 1, 1);
        INSERT INTO identifier_address (id, address, first_heard_ms, last_heard_ms) VALUES (2, '5A:5A:5A:00:00:02', 1, 1), (3, '5A:5A:5A:00:00:03', 1, 1);
        INSERT INTO identifier_address_guess VALUES (2, 1, 'findmy', 0, 1, 1), (3, 2, 'address_rotation', 1, NULL, 1);
        INSERT INTO identifier_ibeacon (id, uuid, major, minor) VALUES (1, '00000000-0000-0000-0000-000000000000', 1, 1);
        INSERT INTO identifier_ibeacon_device VALUES (1, 1, 0, 1, 1);
        INSERT INTO identifier_entity VALUES (3, 1);
        INSERT INTO device_alert (device_id, on_arrival) VALUES (1, 1);
        INSERT INTO device_alert_room VALUES (1, 1);
        INSERT INTO calibration_point (id, x_m, y_m, collected_ms, made_by, calibration_sender_id) VALUES (1, 1, 1, 1, 'automatic', 1), (2, 1, 1, 1, 'person', 1);
        INSERT INTO presence_automation (id, trigger_event, device_id, entity_action, entity_id, entity_domain) VALUES (1, 'arrival', 1, 'turn_on', 2, 'light'), (2, 'arrival', 2, 'turn_on', 2, 'light');
        INSERT INTO capture_session (id, start_ms, device_selection, engine_version, data_mode, solver_input_version, solver_input) VALUES (1, 1, 'named', '0', 'live', 1, '{}');
        INSERT INTO capture_device (id, capture_session_id, device_id, device_name) VALUES (1, 1, 1, 'Keys');
        INSERT INTO history_room_span (device_id, start_ms, end_ms, room_id, start_reason) VALUES (1, 1, 2, 1, 'arrival');""")
    return db


# Each kind of row that the engine deletes or clears by its name before it deletes device 1.
STEPS_OF_A_DEVICE = [
    "UPDATE identifier_address SET device_id = NULL, device_proof = NULL, device_proven_ms = NULL WHERE device_id = 1",
    "DELETE FROM device_place WHERE device_id = 1",
    "DELETE FROM device_alert WHERE device_id = 1",
    "DELETE FROM identifier_phone_key WHERE device_id = 1",
    "DELETE FROM person_device WHERE device_id = 1",
    "DELETE FROM presence_automation WHERE device_id = 1",
    "DELETE FROM house3d_recipe WHERE device_id = 1",
    "DELETE FROM house3d_director_subject WHERE device_id = 1",
    "DELETE FROM history_room_span WHERE device_id = 1",
    "DELETE FROM history_device_location WHERE device_id = 1",
]


def test_a_persons_work_and_the_history_refuse_the_delete_of_a_device(identified) -> None:
    db = identified
    db.executescript("""
        INSERT INTO identifier_phone_key (device_id, identity_resolving_key, phone_name) VALUES (1, '00000000000000000000000000000001', 'Made-up phone');
        INSERT INTO person (id, entity_id) VALUES (1, 2);
        INSERT INTO person_device VALUES (1, 1, 0);
        INSERT INTO house3d_recipe (recipe_type, width_m, depth_m, height_m, device_id) VALUES ('tag', 1, 1, 1, 1);
        INSERT INTO house3d_director_subject (list_position, device_id) VALUES (0, 1);
        INSERT INTO history_device_location (device_id, solved_ms, room_id) VALUES (1, 1, 1);""")
    assert refused(db, "DELETE FROM person") == "FOREIGN KEY constraint failed"
    for step in STEPS_OF_A_DEVICE:
        assert refused(db, "DELETE FROM device WHERE id = 1") == "FOREIGN KEY constraint failed", step
        assert db.execute(step).rowcount == 1, step
    db.execute("DELETE FROM device WHERE id = 1")


def test_a_device_that_goes_takes_its_parts_and_leaves_the_rest(identified) -> None:
    db = identified
    for step in STEPS_OF_A_DEVICE:
        db.execute(step)
    db.execute("DELETE FROM calibration_point WHERE made_by = 'automatic' AND calibration_sender_id = (SELECT id FROM calibration_sender WHERE device_id = 1)")
    db.execute("DELETE FROM device WHERE id = 1")
    # Its address stays with no proof. The guess for the device goes, and the guess for the other one stays.
    assert row(db, "SELECT device_id, device_proof, device_proven_ms FROM identifier_address WHERE id = 1") == (None, None, None)
    assert db.execute("SELECT device_id FROM identifier_address_guess").fetchall() == [(2,)]
    assert row(db, "SELECT count(*) FROM identifier_ibeacon") == (0,)
    assert row(db, "SELECT (SELECT count(*) FROM device_place), (SELECT count(*) FROM device_alert_room), (SELECT count(*) FROM identifier_entity)") == (1, 0, 0)
    # An automatic point is the device's own. A point that a person made keeps its sender, which has no device now.
    assert db.execute("SELECT id, calibration_sender_id FROM calibration_point").fetchall() == [(2, 1)]
    assert db.execute("SELECT id, device_id FROM calibration_sender").fetchall() == [(1, None)]
    assert db.execute("SELECT id, device_id FROM presence_automation").fetchall() == [(2, 2)]
    assert row(db, "SELECT device_id, device_name FROM capture_device") == (None, "Keys")
    assert row(db, "SELECT count(*) FROM history_room_span") == (0,)


def test_a_proof_ends_a_guess(identified) -> None:
    identified.execute("UPDATE identifier_address SET device_id = 2, device_proof = 'ibeacon', device_proven_ms = 5 WHERE id = 3")
    assert identified.execute("SELECT identifier_address_id FROM identifier_address_guess").fetchall() == [(2,)]


# -- the links between the parts -----------------------------------------------------------------------------------------

def test_a_row_that_switches_an_entity_cannot_name_another_domain_than_the_entity_has(db) -> None:
    # Entity 3 is a binary sensor, and each row says that it is a light. So no such row can hide a lock behind another word.
    db.executescript("INSERT INTO light_room_rule (room_id) VALUES (1); INSERT INTO light_power_team (id, name) VALUES (1, 'Team');")
    for statement in ("INSERT INTO presence_automation (device_id, trigger_event, entity_action, entity_id, entity_domain) VALUES (1, 'arrival', 'turn_on', 3, 'light')",
                      "INSERT INTO light_room_rule_entity VALUES (1, 3, 'light')",
                      "UPDATE light_power_team SET power_entity_id = 3, power_entity_domain = 'switch'",
                      "INSERT INTO light_power_team_light (light_power_team_id, entity_id, team_role) VALUES (1, 3, 'bulb')",
                      "INSERT INTO setting_entity VALUES ('weather', 3, 'weather')"):
        assert refused(db, statement) == "FOREIGN KEY constraint failed", statement


def test_a_stay_that_runs_has_a_guest_tag_alone(db) -> None:
    db.execute("UPDATE device SET guest_tag = 1 WHERE id = 1")
    stay = "INSERT INTO guest_stay (id, device_id, name, start_ms) VALUES (1, {}, 'Made-up guest', 1)"
    assert refused(db, stay.format(2)) == "FOREIGN KEY constraint failed"
    db.execute(stay.format(1))
    assert refused(db, "UPDATE guest_stay SET device_id = 2") == "FOREIGN KEY constraint failed"
    assert refused(db, "UPDATE device SET guest_tag = 0 WHERE id = 1") == "FOREIGN KEY constraint failed"
    # After the stay, the device can lose the mark, and the stay cannot run again without it.
    db.execute("DELETE FROM device_place")
    assert refused(db, "DELETE FROM device WHERE id = 1") in ("FOREIGN KEY constraint failed", "CHECK constraint failed: guest_stay_running_has_device")
    db.execute("UPDATE guest_stay SET end_ms = 9, end_reason = 'person', return_count = 0, departure_count = 0")
    db.execute("UPDATE device SET guest_tag = 0 WHERE id = 1")
    again = "UPDATE guest_stay SET end_ms = NULL, end_reason = NULL, return_count = NULL, departure_count = NULL"
    assert refused(db, again) == "FOREIGN KEY constraint failed"


def test_the_report_of_an_ended_stay_outlives_its_tag_and_the_history(db) -> None:
    db.executescript("""
        UPDATE device SET guest_tag = 1 WHERE id = 1;
        INSERT INTO room (id, name, retired_ms) VALUES (3, 'Made-up old room', 1);
        INSERT INTO guest_stay (id, device_id, name, start_ms, end_ms, end_reason, first_arrival_ms, last_departure_ms, return_count, departure_count)
            VALUES (1, 1, 'Made-up guest', 1, 9, 'person', 2, 8, 1, 2);
        INSERT INTO guest_stay_room_time VALUES (1, 1, 5), (1, 3, 2);
        INSERT INTO guest_stay_alert VALUES (1, 0, 4, 'off_limits_room', 2);
        DELETE FROM device_place;
        DELETE FROM device WHERE id = 1;""")
    assert row(db, "SELECT device_id, first_arrival_ms, last_departure_ms, return_count, departure_count FROM guest_stay") == (None, 2, 8, 1, 2)
    times = "SELECT r.name, t.duration_ms FROM guest_stay_room_time t JOIN room r ON r.id = t.room_id ORDER BY t.duration_ms DESC"
    assert db.execute(times).fetchall() == [("Kitchen", 5), ("Made-up old room", 2)]
    # A person makes PadSpan forget the stay.
    db.execute("DELETE FROM guest_stay")
    assert row(db, "SELECT (SELECT count(*) FROM guest_stay_room_time), (SELECT count(*) FROM guest_stay_alert)") == (0, 0)


def test_two_robovacs_in_use_have_two_tags(db) -> None:
    db.execute("INSERT INTO robovac (id, list_position, tag_device_id) VALUES (1, 0, 2)")
    second = "INSERT INTO robovac (id, list_position, tag_device_id) VALUES (2, 1, 2)"
    assert refused(db, second) == "UNIQUE constraint failed: robovac.tag_device_id"
    db.execute("UPDATE robovac SET retired_ms = 9 WHERE id = 1")
    db.execute(second)


def test_a_room_can_have_no_floor_until_a_person_draws_it(db) -> None:
    db.execute("INSERT INTO room (id, name, home_assistant_area_id) VALUES (3, 'Garage', 'garage')")
    db.execute("UPDATE receiver SET room_id = 3 WHERE id = 2")
    assert refused(db, "INSERT INTO subzone (floor_id, room_id, name) VALUES (1, 3, 'Bench')") == "FOREIGN KEY constraint failed"
    db.execute("UPDATE room SET floor_id = 1, outline_made_by = 'person' WHERE id = 3")
    db.execute("INSERT INTO subzone (floor_id, room_id, name) VALUES (1, 3, 'Bench')")


def test_the_house_shows_one_floor_alone_at_most(db) -> None:
    db.execute("UPDATE floor SET shown_alone = 1 WHERE id = 2")
    assert refused(db, "UPDATE floor SET shown_alone = 1 WHERE id = 1") == "UNIQUE constraint failed: floor.shown_alone"


def test_a_retired_floor_or_room_frees_the_ids_that_other_systems_gave_it(db) -> None:
    db.executescript("UPDATE floor SET home_assistant_floor_id = 'upstairs' WHERE id = 2;"
                     "UPDATE room SET home_assistant_area_id = 'hall', espresense_room_id = 'hall' WHERE id = 2;")
    espresense = "UPDATE room SET espresense_room_id = 'hall' WHERE id = 1"
    assert refused(db, espresense) == "UNIQUE constraint failed: room.espresense_room_id"
    floor = "INSERT INTO floor (name, storey_number, home_assistant_floor_id) VALUES ('New', 2, 'upstairs')"
    room = "INSERT INTO room (floor_id, name, home_assistant_area_id) VALUES (1, 'New', 'hall')"
    assert refused(db, floor) == "UNIQUE constraint failed: floor.home_assistant_floor_id"
    assert refused(db, room) == "UNIQUE constraint failed: room.home_assistant_area_id"
    db.executescript("UPDATE floor SET retired_ms = 9 WHERE id = 2; UPDATE room SET retired_ms = 9 WHERE id = 2;")
    db.execute(floor)
    db.execute(room)
    db.execute(espresense)


def test_a_relay_build_has_one_relay_for_each_role_and_no_relay_two_times(db) -> None:
    db.execute("INSERT INTO relay_build (id, entity_id, name, build_type, travel_s, cover_class) VALUES (1, 3, 'Blind', 'two_direction_opener', 20, 'blind')")
    db.execute("INSERT INTO relay_build_relay VALUES (1, 'two_direction_opener', 1, 'open')")
    assert refused(db, "INSERT INTO relay_build_relay VALUES (1, 'two_direction_opener', 2, 'open')") == "UNIQUE constraint failed: relay_build_relay.relay_build_id, relay_build_relay.relay_role"
    assert refused(db, "INSERT INTO relay_build_relay VALUES (1, 'two_direction_opener', 1, 'close')") == "UNIQUE constraint failed: relay_build_relay.relay_build_id, relay_build_relay.entity_id"
    db.execute("INSERT INTO relay_build_relay VALUES (1, 'two_direction_opener', 2, 'close')")
    # A light behind a relay has no time at all.
    db.execute("INSERT INTO relay_build (id, entity_id, name, build_type) VALUES (2, 2, 'Lamp', 'relay_light')")
    assert refused(db, "INSERT INTO relay_build_relay VALUES (2, 'momentary_opener', 1, 'pulse')") == "FOREIGN KEY constraint failed"
    db.execute("INSERT INTO relay_build_relay VALUES (2, 'relay_light', 1, 'light')")
    db.execute("DELETE FROM relay_build")
    assert row(db, "SELECT count(*) FROM relay_build_relay") == (0,)


def test_the_type_of_a_barrier_goes_to_its_points(db) -> None:
    db.execute("UPDATE floor_barrier SET barrier_type = 'window' WHERE id = 2")
    assert db.execute("SELECT DISTINCT barrier_type FROM floor_barrier_point WHERE floor_barrier_id = 2").fetchall() == [("window",)]


def test_a_new_corner_moves_the_later_walls_in_two_statements(db) -> None:
    one = "UPDATE room_wall SET outline_position = outline_position + 1 WHERE room_id = 2 AND outline_position >= 1"
    assert refused(db, one) == "UNIQUE constraint failed: room_wall.room_id, room_wall.outline_position"
    db.execute("UPDATE room_wall SET outline_position = outline_position + 1000000 WHERE room_id = 2 AND outline_position >= 1")
    db.execute("UPDATE room_wall SET outline_position = outline_position - 999999 WHERE room_id = 2 AND outline_position >= 1000000")
    db.execute("INSERT INTO room_wall (room_id, outline_position, corner_x_m, corner_y_m) VALUES (2, 1, 5.5, 5)")
    assert [x for (x,) in db.execute("SELECT corner_x_m FROM room_wall WHERE room_id = 2 ORDER BY outline_position")] == [5.0, 5.5, 6.0, 6.0]


def test_a_team_that_goes_takes_its_own_rows_and_waits_for_its_wled_lights(db) -> None:
    db.executescript("""
        INSERT INTO light_power_team (id, name) VALUES (1, 'Team');
        INSERT INTO light_power_team_light (light_power_team_id, entity_id, team_role) VALUES (1, 1, 'bulb');
        INSERT INTO light_power_team_weekday_time VALUES (1, 'wake', 0, 400), (1, 'bedtime', 0, 1320);
        INSERT INTO light_power_team_day_end (light_power_team_id, sun_event, fixed_minute_of_day) VALUES (1, 'sunset', 1200);
        INSERT INTO light_wled_team (id, name, run_by) VALUES (1, 'Strips', 'padspan');
        INSERT INTO light_wled (id, mac_address, light_wled_team_id, leads_team) VALUES (1, '5A:5A:5A:00:00:21', 1, 1), (2, '5A:5A:5A:00:00:22', 1, 0);
        INSERT INTO light_wled_look VALUES (2, 1, '{}', '{}');
        DELETE FROM light_power_team;""")
    assert row(db, "SELECT (SELECT count(*) FROM light_power_team_light), (SELECT count(*) FROM light_power_team_weekday_time), (SELECT count(*) FROM light_power_team_day_end)") == (0, 0, 0)
    assert refused(db, "UPDATE light_wled SET leads_team = 1 WHERE id = 2") == "UNIQUE constraint failed: light_wled.light_wled_team_id"
    # The engine takes each light out of the team first, and writes what runs it from then on.
    assert refused(db, "DELETE FROM light_wled_team") == "FOREIGN KEY constraint failed"
    db.execute("UPDATE light_wled SET light_wled_team_id = NULL, leads_team = 0, run_by = 'padspan'")
    db.execute("DELETE FROM light_wled_team")
    assert row(db, "SELECT count(*) FROM light_wled_look") == (1,)
    db.execute("DELETE FROM light_wled")
    assert row(db, "SELECT count(*) FROM light_wled_look") == (0,)


def test_a_room_can_be_off_limits_two_times_in_a_stay_and_once_at_a_time(db) -> None:
    db.executescript("""
        UPDATE device SET guest_tag = 1 WHERE id = 1;
        INSERT INTO guest_stay (id, device_id, name, start_ms) VALUES (1, 1, 'Made-up guest', 1);
        INSERT INTO guest_stay_off_limits_room VALUES (1, 1, 1, 5);
        INSERT INTO guest_stay_off_limits_room VALUES (1, 1, 9, NULL);""")
    twice = "INSERT INTO guest_stay_off_limits_room VALUES (1, 1, 10, NULL)"
    assert refused(db, twice) == "UNIQUE constraint failed: guest_stay_off_limits_room.guest_stay_id, guest_stay_off_limits_room.room_id"


def test_the_two_ways_of_the_accuracy_test_stand_side_by_side_and_go_with_it(identified) -> None:
    identified.executescript("""
        INSERT INTO calibration_accuracy_test (id, tested_ms) VALUES (1, 1);
        INSERT INTO calibration_accuracy_test_point (calibration_point_id, test_method, answered_room_id, error_m)
            VALUES (1, 'nearest_points', 1, 0.5), (1, 'trained_model', 2, 2.5);""")
    assert row(identified, "SELECT count(*) FROM calibration_accuracy_test_point WHERE calibration_point_id = 1") == (2,)
    identified.execute("DELETE FROM calibration_accuracy_test")
    assert row(identified, "SELECT count(*) FROM calibration_accuracy_test_point") == (0,)


def test_a_new_id_of_an_entity_is_one_row_and_each_link_stays(db) -> None:
    db.execute("UPDATE entity SET home_assistant_entity_id = 'binary_sensor.front_door' WHERE id = 3")
    assert row(db, "SELECT e.home_assistant_entity_id FROM floor_barrier b JOIN entity e ON e.id = b.state_entity_id") == ("binary_sensor.front_door",)


@pytest.mark.parametrize("statement", [
    pytest.param("DELETE FROM entity WHERE id = 3", id="an entity that a door names"),
    pytest.param("DELETE FROM house3d_piece WHERE id = 1", id="a piece that a light run follows"),
    pytest.param("UPDATE floor_barrier SET barrier_type = 'built_wall', state_entity_id = NULL WHERE id = 1", id="the type of a barrier with a door's facts"),
    pytest.param("INSERT INTO floorplan_file (floorplan_id, floorplan_type) VALUES (1, 'scan')", id="what a file gave on a floorplan from no file"),
])
def test_a_row_that_another_row_needs_stays_as_it_is(db, statement) -> None:
    assert refused(db, statement) == "FOREIGN KEY constraint failed"


def test_a_tag_of_a_robovac_goes_after_the_engine_took_it_off(db) -> None:
    db.execute("INSERT INTO robovac (id, list_position, tag_device_id) VALUES (1, 0, 2)")
    db.execute("DELETE FROM device_place WHERE device_id = 2")
    assert refused(db, "DELETE FROM device WHERE id = 2") == "FOREIGN KEY constraint failed"
    db.execute("UPDATE robovac SET retired_ms = 9, tag_device_id = NULL WHERE id = 1")
    db.execute("DELETE FROM device WHERE id = 2")


def test_a_model_that_a_piece_shows_stays_and_its_files_go_with_it(db) -> None:
    db.executescript("INSERT INTO house3d_model_library (id, name, imported_ms) VALUES (1, 'Made-up library', 1);"
                     "INSERT INTO house3d_model (id, house3d_model_library_id, library_model_id, name, width_m, depth_m, height_m) VALUES (1, 1, 'sofa', 'Sofa', 2, 1, 1);"
                     "INSERT INTO house3d_recipe (house3d_piece_id, recipe_type, width_m, depth_m, height_m, house3d_model_id) VALUES (1, 'model', 2, 1, 1, 1);")
    file = "INSERT INTO house3d_model_file VALUES (1, '{}', '{}', '" + "0" * 64 + "')"
    for path, file_type in (("sofa.obj", "form"), ("sofa.mtl", "materials"), ("fabric.png", "material_picture"), ("wood.png", "material_picture"), ("wood.png", "list_picture")):
        db.execute(file.format(path, file_type))
    assert refused(db, file.format("other.obj", "form")) == "UNIQUE constraint failed: house3d_model_file.house3d_model_id, house3d_model_file.file_type"
    assert refused(db, "DELETE FROM house3d_model") == "FOREIGN KEY constraint failed"
    db.execute("DELETE FROM house3d_recipe")
    db.execute("DELETE FROM house3d_model")
    assert row(db, "SELECT count(*) FROM house3d_model_file") == (0,)


# -- a robovac -----------------------------------------------------------------------------------------------------------

@pytest.fixture
def mapped(measured):
    """A robovac whose map is the image of floorplan 1, with an earlier line-up, a line-up in use, a preset and an outing."""
    measured.executescript("""
        UPDATE floorplan SET floorplan_type = 'robovac_map' WHERE id = 1;
        INSERT INTO robovac (id, list_position, entity_id) VALUES (1, 0, 3);
        INSERT INTO robovac_map (id, robovac_id, vendor_map_id, floorplan_id, floorplan_type, created_ms) VALUES (1, 1, '7', 1, 'robovac_map', 1);
        INSERT INTO robovac_map_placement (id, robovac_map_id, floor_id, placed_origin_x_m, placed_origin_y_m, placed_rotation_radians, placed_by, start_ms, end_ms)
            VALUES (1, 1, 1, 0, 0, 0, 'person', 1, 5), (2, 1, 1, 1, 1, 0, 'automatic', 5, NULL);
        INSERT INTO robovac_map_read (robovac_map_id, read_ms, map_data) VALUES (1, 1, '{}');
        INSERT INTO robovac_segment (id, robovac_map_id, vendor_segment_id, room_id, room_decided_by) VALUES (1, 1, '16', 1, 'person');
        INSERT INTO robovac_preset (id, robovac_id, name, list_position) VALUES (1, 1, 'Made-up preset', 0);
        INSERT INTO robovac_preset_room VALUES (1, 0, NULL, 1), (1, 1, 2, NULL);
        INSERT INTO robovac_outing (id, robovac_id, robovac_map_id, robovac_preset_id, outing_type, start_ms, started_by) VALUES (1, 1, 1, 1, 'segment', 6, 'padspan');
        INSERT INTO robovac_outing_room VALUES (1, 0, NULL, 1), (1, 1, 2, NULL);
        INSERT INTO robovac_standstill (id, robovac_id, robovac_outing_id, standstill_type, created_ms, robovac_map_id, map_x_m, map_y_m) VALUES (1, 1, 1, 'pause', 8, 1, 1.2, -0.3);
        INSERT INTO robovac_reached_cell VALUES (1, 0, 0, 1), (1, 0, 1, NULL);
        INSERT INTO robovac (id, list_position) VALUES (2, 1);
        INSERT INTO robovac_map (id, robovac_id, vendor_map_id, created_ms) VALUES (2, 2, '1', 1), (3, 1, '8', 1);""")
    return measured


def test_a_robovacs_map_keeps_its_line_up_without_its_floorplan(mapped) -> None:
    delete_floorplan(mapped)
    assert row(mapped, "SELECT floorplan_id, floorplan_type, retired_ms FROM robovac_map WHERE id = 1") == (None, None, None)
    assert row(mapped, "SELECT id, placed_origin_x_m FROM robovac_map_placement WHERE end_ms IS NULL") == (2, 1.0)


def test_a_map_has_one_line_up_at_a_time_and_the_undo_opens_the_one_before(mapped) -> None:
    reopen = "UPDATE robovac_map_placement SET end_ms = NULL WHERE id = 1"
    assert refused(mapped, reopen) == "UNIQUE constraint failed: robovac_map_placement.robovac_map_id"
    mapped.execute("DELETE FROM robovac_map_placement WHERE id = 2")
    mapped.execute(reopen)
    # What the robovac recorded is on its map, so it stays as it is.
    place = "SELECT p.id, s.map_x_m + p.placed_origin_x_m FROM robovac_standstill s JOIN robovac_map_placement p USING (robovac_map_id) WHERE p.end_ms IS NULL"
    assert row(mapped, place) == (1, 1.2)


def test_an_outing_and_a_standstill_are_on_a_map_of_their_own_robovac(mapped) -> None:
    # Map 2 is of robovac 2. Map 3 is of the same robovac, and the outing drove on map 1.
    assert refused(mapped, "UPDATE robovac_outing SET robovac_map_id = 2") == "FOREIGN KEY constraint failed"
    for other in (2, 3):
        assert refused(mapped, f"UPDATE robovac_standstill SET robovac_map_id = {other}") == "FOREIGN KEY constraint failed"
    mapped.execute("UPDATE robovac_outing SET robovac_map_id = 3")
    assert row(mapped, "SELECT robovac_map_id FROM robovac_standstill") == (3,)


def test_a_wifi_report_names_a_standstill_of_its_own_robovac(mapped) -> None:
    report = "INSERT INTO robovac_wifi_report (robovac_id, measured_ms, connection_state, robovac_standstill_id) VALUES ({}, 8, 'connected', 1)"
    assert refused(mapped, report.format(2)) == "FOREIGN KEY constraint failed"
    mapped.execute(report.format(1))


def test_a_robovacs_map_takes_no_floorplan_of_another_type(mapped) -> None:
    assert refused(mapped, "UPDATE robovac_map SET floorplan_id = 2 WHERE id = 1") == "FOREIGN KEY constraint failed"


def test_a_segment_that_changed_leaves_its_preset_out_of_date(mapped) -> None:
    new = "INSERT INTO robovac_segment (robovac_map_id, vendor_segment_id) VALUES (1, '16')"
    assert refused(mapped, new) == "UNIQUE constraint failed: robovac_segment.robovac_map_id, robovac_segment.vendor_segment_id"
    mapped.execute("UPDATE robovac_segment SET retired_ms = 9 WHERE id = 1")
    mapped.execute(new)
    assert row(mapped, "SELECT count(*) FROM robovac_preset_room p JOIN robovac_segment s ON s.id = p.robovac_segment_id WHERE s.retired_ms IS NOT NULL") == (1,)


def test_a_preset_that_goes_leaves_the_rooms_of_its_outings(mapped) -> None:
    mapped.execute("DELETE FROM robovac_preset")
    assert row(mapped, "SELECT count(*) FROM robovac_preset_room") == (0,)
    assert row(mapped, "SELECT robovac_preset_id, (SELECT count(*) FROM robovac_outing_room) FROM robovac_outing") == (None, 2)


def test_a_robovac_has_one_running_outing(mapped) -> None:
    start = "INSERT INTO robovac_outing (robovac_id, outing_type, start_ms, started_by) VALUES (1, 'full', 9, 'outside')"
    assert refused(mapped, start) == "UNIQUE constraint failed: robovac_outing.robovac_id"
    mapped.execute("UPDATE robovac_outing SET end_ms = 9, end_reason = 'docked' WHERE id = 1")
    mapped.execute(start)


def test_the_cell_of_a_standstill_is_the_square_that_holds_its_place(mapped) -> None:
    assert row(mapped, "SELECT half_metre_cell_x_index, half_metre_cell_y_index FROM robovac_standstill") == (2, -1)


def test_an_answer_about_a_door_outlives_its_act_and_the_old_barrier_does_not(mapped) -> None:
    mapped.executescript("""
        INSERT INTO undo_act (id, act_type, acted_ms) VALUES (1, 'robovac_finding_answer', 9);
        UPDATE floor_barrier SET set_aside_undo_act_id = 1 WHERE id = 2;
        INSERT INTO robovac_finding_answer (finding_type, room_id, other_room_id, floor_id, x_m, y_m, answer, answered_ms, undo_act_id)
            VALUES ('doorway', 1, 2, 1, 1, 1, 'door_open', 9, 1);""")
    assert refused(mapped, "DELETE FROM undo_act WHERE id = 1") == "FOREIGN KEY constraint failed"
    mapped.execute("DELETE FROM floor_barrier WHERE set_aside_undo_act_id = 1")
    mapped.execute("DELETE FROM undo_act WHERE id = 1")
    assert row(mapped, "SELECT answer, undo_act_id FROM robovac_finding_answer") == ("door_open", None)


# -- the calibration -----------------------------------------------------------------------------------------------------

def test_a_new_radio_model_leaves_no_result_of_the_old_one(identified) -> None:
    model = "INSERT INTO calibration_radio_model (id, radio_model_type, test_outcome, input_digest, created_ms) VALUES (1, '{}', 'better', '" + "0" * 64 + "', 1)"
    identified.execute(model.format("lines"))
    identified.execute("INSERT INTO calibration_radio_sender_level (calibration_sender_id, rssi_at_1m_dbm) VALUES (1, -59)")
    identified.execute("INSERT INTO calibration_radio_receiver_line (receiver_id, rssi_at_1m_dbm, slope_db_per_decade, visit_count) VALUES (1, -60, 20, 9)")
    identified.execute("DELETE FROM calibration_radio_model")
    identified.execute(model.format("scale"))
    results = "SELECT (SELECT count(*) FROM calibration_radio_sender_level), (SELECT count(*) FROM calibration_radio_receiver_line), (SELECT count(*) FROM calibration_sender)"
    assert row(identified, results) == (0, 0, 1)


# -- the other rules -----------------------------------------------------------------------------------------------------

def test_a_capture_that_goes_takes_each_of_its_rows(identified) -> None:
    identified.executescript("""
        INSERT INTO capture_device_address (id, capture_device_id, address_or_espresense_id, start_ms) VALUES (1, 1, '5A:5A:5A:00:00:01', 1);
        INSERT INTO capture_rssi_report (capture_device_address_id, reported_ms, receiver_id, rssi_dbm) VALUES (1, 1, 1, -60);
        INSERT INTO capture_device_location (capture_device_id, solved_ms) VALUES (1, 1);
        INSERT INTO capture_input_change VALUES (1, 1, '{}');
        INSERT INTO capture_truth_span (capture_session_id, capture_device_id, start_ms, room_id) VALUES (1, 1, 1, 1);""")
    tables = [name for (name,) in identified.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'capture@_%' ESCAPE '@'")]
    assert all(row(identified, f"SELECT count(*) FROM {table}") == (1,) for table in tables)
    identified.execute("DELETE FROM capture_session")
    assert {table: row(identified, f"SELECT count(*) FROM {table}") for table in tables} == {table: (0,) for table in tables}


def test_two_texts_that_differ_by_the_letter_case_alone_are_one_ingest_rule(db) -> None:
    insert = "INSERT INTO ingest_rule (list_position, matched_property, matched_value, drop_reason) VALUES "
    db.execute(insert + "(0, 'name', 'Keys', 'x')")
    assert refused(db, insert + "(1, 'name', 'KEYS', 'x')") == "UNIQUE constraint failed: ingest_rule.matched_property, ingest_rule.matched_value"
