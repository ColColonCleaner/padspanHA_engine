# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Each named table rule and each guard trigger of the database schema refuses what it is there to refuse (storage/schema.sql).

A case is a rule's name and its statements. The statements run against one made-up house: each one but the last must pass,
and the last one must fail with that rule's message. The last test holds the list of cases to the rules that the loaded
database has, so a new rule with no case is a fault.
"""
from __future__ import annotations

import re
import sqlite3

import pytest
from schema_db import new_database

T = 1_798_400_000_000               # a time in milliseconds
DIGEST = "0" * 64                   # a sha256
PLAN = ("INSERT INTO floorplan (id, name, floor_id, floorplan_type, placed_origin_x_m, placed_origin_y_m, placed_width_m, placed_height_m,"
        " placed_ms, image_width_pixels, image_height_pixels, image_updated_ms, created_ms, updated_ms) VALUES ")
BASE = [
    "INSERT INTO floor (id, name, storey_number) VALUES (1, 'Ground', 0), (2, 'Upstairs', 1)",
    PLAN + f"(1, 'Floorplan', 1, 'to_scale', 0, 0, 10, 8, {T}, 1000, 800, {T}, {T}, {T}), (2, 'Scan', 1, 'scan', 0, 0, 10, 8, {T}, 1000, 800, {T}, {T}, {T})",
    "INSERT INTO room (id, floor_id, name) VALUES (1, 1, 'Kitchen'), (2, 1, 'Hall')",
    f"INSERT INTO device (id, known, created_ms) VALUES (1, 1, {T}), (2, 1, {T}), (3, 1, {T}), (4, 0, {T})",
    "UPDATE device SET guest_tag = 1 WHERE id = 1",
    f"INSERT INTO identifier_address (id, address, first_heard_ms, last_heard_ms) VALUES (1, '5A:5A:5A:00:00:11', {T}, {T}), (2, '5A:5A:5A:00:00:12', {T}, {T})",
    "INSERT INTO receiver (id, feed_source_id) VALUES (1, 'made-up-1'), (2, 'made-up-2')",
    "INSERT INTO house3d_piece (id, placed_floor_id, creation_method, placed_x_m, placed_y_m) VALUES (1, 1, 'build', 1, 1)",
    "INSERT INTO entity (id, home_assistant_entity_id) VALUES (1, 'media_player.made_up'), (2, 'light.made_up'), (3, 'scene.made_up'), (4, 'lock.made_up'), (5, 'person.made_up')",
    "INSERT INTO person (id, entity_id) VALUES (1, 5)",
    "INSERT INTO floor_barrier (id, floor_id, list_position, name, barrier_type) VALUES (1, 1, 0, 'Wall', 'built_wall'), (2, 1, 1, 'Door', 'door'), (3, 1, 2, 'Window', 'window')",
    "INSERT INTO calibration_point (id, x_m, y_m, collected_ms) VALUES (1, 1, 1, 1)",
    "INSERT INTO robovac (id, list_position, tag_device_id) VALUES (1, 0, 3)",
    f"INSERT INTO robovac_map (id, robovac_id, vendor_map_id, created_ms) VALUES (1, 1, '7', {T})",
    "INSERT INTO robovac_segment (id, robovac_map_id, vendor_segment_id) VALUES (1, 1, '16')",
    "INSERT INTO robovac_preset (id, robovac_id, name, list_position) VALUES (1, 1, 'Made-up preset', 0)",
    f"INSERT INTO robovac_outing (id, robovac_id, outing_type, start_ms, end_ms, end_reason, started_by) VALUES (1, 1, 'full', {T}, {T + 9}, 'docked', 'padspan')",
    f"INSERT INTO robovac_standstill (id, robovac_id, robovac_outing_id, standstill_type, created_ms) VALUES (1, 1, 1, 'pause', {T})",
    "INSERT INTO robovac_repeat_place (id, robovac_map_id) VALUES (1, 1)",
    f"INSERT INTO robovac_room_offset_batch (id, created_ms, newest_standstill_ms, standstill_count, standstills_digest) VALUES (1, {T}, {T}, 3, '{DIGEST}')",
    f"INSERT INTO capture_session (id, start_ms, device_selection, engine_version, data_mode, solver_input_version, solver_input) VALUES (1, {T}, 'all', '0', 'live', 1, '{{}}')",
    f"INSERT INTO capture_truth_span (id, capture_session_id, start_ms, room_id) VALUES (1, 1, {T}, 1)",
    "INSERT INTO capture_device (id, capture_session_id, device_id) VALUES (1, 1, 2)",
    f"INSERT INTO guest_stay (id, device_id, name, start_ms) VALUES (1, 1, 'Made-up guest', {T})",
    "INSERT INTO identifier_ibeacon (id, uuid, major, minor) VALUES (1, '00000000-0000-0000-0000-000000000000', 1, 1), (2, '00000000-0000-0000-0000-000000000000', 1, 2)",
    "INSERT INTO identifier_ibeacon_device (identifier_ibeacon_id, device_id, first_heard_ms, last_heard_ms) VALUES (1, 1, 1, 1), (2, 2, 1, 1)",
    "INSERT INTO undo_act (id, act_type, corrected_floorplan_id, acted_ms) VALUES (1, 'floorplan_correction', 1, 1), (2, 'point_move', NULL, 1)",
    "INSERT INTO floorplan_file (floorplan_id, floorplan_type) VALUES (2, 'scan')",
    "INSERT INTO floorplan_ai_session (id, session_type, start_ms) VALUES (1, 'rooms', 5)",
    "INSERT INTO upgrade_store_file VALUES ('padspan_ha.made_up', '" + "0" * 64 + "', 'whole', 1)",
    f"INSERT INTO accuracy_score_day (day_start_ms, known_place_type, check_count, correct_floor_count, room_check_count, correct_room_count) VALUES ({T}, 'dock', 5, 5, 4, 3)",
    f"INSERT INTO calibration_radio_model (id, radio_model_type, test_outcome, input_digest, created_ms) VALUES (1, 'lines', 'kept', '{DIGEST}', 1)",
    "INSERT INTO calibration_floor_weight (id, test_outcome, test_spot_count, test_usual_correct_count, test_learnt_correct_count) VALUES (1, 'kept', 9, 5, 5)",
    "INSERT INTO subzone (id, floor_id, name) VALUES (1, 1, 'Desk')",
    "INSERT INTO presence_automation (id, trigger_event, entity_action, entity_id, entity_domain, device_id) VALUES (1, 'arrival', 'turn_on', 2, 'light', 2)",
    "INSERT INTO light_room_rule (room_id) VALUES (1)",
    "INSERT INTO light_power_team (id, name) VALUES (1, 'Made-up team')",
    "INSERT INTO light_wled_team (id, name, run_by) VALUES (1, 'Made-up team', 'padspan')",
    "INSERT INTO light_wled (id, mac_address, run_by) VALUES (1, '5A:5A:5A:00:00:21', 'wled_sync')",
    "INSERT INTO flat_view_look (id, name, list_position, look) VALUES (1, 'Made-up look', 0, '{}')",
    "INSERT INTO house3d_model_library (id, name, imported_ms) VALUES (1, 'Made-up library', 1)",
    "INSERT INTO house3d_model (id, house3d_model_library_id, library_model_id, name, width_m, depth_m, height_m) VALUES (1, 1, 'sofa', 'Sofa', 2, 1, 1)",
    f"INSERT INTO house3d_model_file VALUES (1, 'sofa/sofa.obj', 'form', '{DIGEST}')",
]
CHANGE = "INSERT INTO undo_act_change (undo_act_id, change_number"
SOLVE = "INSERT INTO capture_device_location (capture_device_id, solved_ms"
OUTING = "INSERT INTO robovac_outing (robovac_id, start_ms, end_ms, end_reason, started_by"
STILL = "INSERT INTO robovac_standstill (robovac_id, robovac_outing_id, created_ms, standstill_type"
LINE_UP = "INSERT INTO robovac_map_placement (robovac_map_id, floor_id, placed_origin_x_m, placed_origin_y_m, placed_rotation_radians, placed_by, start_ms"
WIFI = "INSERT INTO robovac_wifi_report (robovac_id, measured_ms, connection_state, robovac_standstill_id, robovac_map_id, map_x_m, map_y_m) VALUES (1, 1, 'connected', "
BUILD = "INSERT INTO relay_build (id, entity_id, name, build_type"
ANSWER = "INSERT INTO robovac_finding_answer (answered_ms, answer, finding_type"
OFFSET = "INSERT INTO robovac_room_offset (robovac_room_offset_batch_id, room_id, standstill_count, cell_count, clean_count, median_error_m, offset_status"
POINT = "INSERT INTO calibration_point (x_m, y_m, collected_ms, made_by, "
STAY = "INSERT INTO guest_stay (device_id, name, return_count, departure_count, start_ms, end_ms, end_reason) VALUES "
RECIPE = "INSERT INTO house3d_recipe (recipe_type, width_m, depth_m, height_m"
RULE = "INSERT INTO presence_automation (device_id, trigger_event, entity_action, entity_id, entity_domain) VALUES "
TEAM = "UPDATE light_power_team SET "
TEAM_LIGHT = "INSERT INTO light_power_team_light (light_power_team_id, entity_id, team_role"
SESSION = "INSERT INTO floorplan_ai_session (session_type, start_ms"
READ = "INSERT INTO floorplan_ai_read (floorplan_ai_session_id, read_number, floorplan_id, start_ms"
PROPOSAL = "INSERT INTO floorplan_ai_suggestion (floorplan_id, suggestion_number, proposal, suggestion_type"
KEY = "INSERT INTO identifier_phone_key (identity_resolving_key, device_id, phone_name, "
MEASURE = ("INSERT INTO floorplan_reference_measurement (floorplan_id, measurement_number, first_point_x_fraction, first_point_y_fraction,"
           " second_point_x_fraction, second_point_y_fraction, distance_m) VALUES ")
REAL = "UPDATE floorplan SET placement_is_provisional = 0 WHERE id = 1"
NAMES = {"floor": 80, "room": 100, "floorplan": 120, "floor_barrier": 200, "device": 48, "receiver": 120, "entity": 120,
         "capture_session": 60, "subzone": 40, "house3d_piece": 60, "guest_stay": 60, "robovac": 40,
         "robovac_segment": 100, "robovac_preset": 40, "light_power_team": 60, "light_wled_team": 60, "flat_view_look": 60,
         "house3d_model_library": 120, "house3d_model": 200}

# (the rule's or the trigger's name, the statements)
CASES = [
    *[("receiver_feed_source_id_limit", f"UPDATE receiver SET feed_source_id = '{v}' WHERE id = 1") for v in ("", "a" * 121)],
    *[("house3d_model_library_model_id_limit", f"UPDATE house3d_model SET library_model_id = '{v}' WHERE id = 1") for v in ("", "a" * 201)],
    *[(f"{t}_name_limit", f"UPDATE {t} SET name = '{v}' WHERE id = 1") for t, n in NAMES.items() for v in ("", "a" * (n + 1))],
    # The acts that a person can take back.
    ("undo_act_act_type_words", "INSERT INTO undo_act (act_type, acted_ms) VALUES ('rename', 1)"),
    ("undo_act_correction_names_floorplan", "INSERT INTO undo_act (act_type, acted_ms) VALUES ('floorplan_correction', 1)"),
    ("undo_act_correction_names_floorplan", "INSERT INTO undo_act (act_type, corrected_floorplan_id, acted_ms) VALUES ('point_move', 2, 1)"),
    ("undo_act_move_names_target", "INSERT INTO undo_act (act_type, acted_ms) VALUES ('floorplan_things_move', 1)"),
    ("undo_act_move_names_target", "INSERT INTO undo_act (act_type, target_floorplan_id, acted_ms) VALUES ('point_move', 2, 1)"),
    ("undo_act_ai_session_names_session", "INSERT INTO undo_act (act_type, acted_ms) VALUES ('floorplan_ai_session', 1)"),
    ("undo_act_ai_session_names_session", "INSERT INTO undo_act (act_type, floorplan_ai_session_id, acted_ms) VALUES ('point_move', 1, 1)"),
    ("undo_act_change_names_one_thing", CHANGE + ", before_x_m, before_y_m) VALUES (2, 0, 1, 1)"),
    ("undo_act_change_names_one_thing", CHANGE + ", device_id, receiver_id, before_x_m, before_y_m) VALUES (2, 0, 1, 1, 1, 1)"),
    ("undo_act_change_point_has_position", CHANGE + ", room_id, before_x_m, before_y_m) VALUES (2, 0, 1, 1, 1)"),
    ("undo_act_change_point_has_position", CHANGE + ", receiver_id, line_position, before_x_m, before_y_m) VALUES (2, 0, 1, 0, 1, 1)"),
    ("undo_act_change_places_complete", CHANGE + ", receiver_id, before_x_m) VALUES (2, 0, 1, 1)"),
    ("undo_act_change_places_complete", CHANGE + ", receiver_id, after_floor_id) VALUES (2, 0, 1, 1)"),
    ("undo_act_change_point_has_position", CHANGE + ", room_id, line_position, before_drawn_on_floorplan_id) VALUES (2, 0, 1, 0, 1)"),
    ("undo_act_change_outline_maker_needs_first_corner",
     CHANGE + ", room_id, line_position, before_x_m, before_y_m, before_outline_made_by) VALUES (2, 0, 1, 1, 1, 1, 'starter_house')"),
    ("undo_act_change_outline_maker_needs_first_corner", CHANGE + ", receiver_id, before_x_m, before_y_m, before_outline_made_by) VALUES (2, 0, 1, 1, 1, 'person')"),
    ("undo_act_change_states_a_change", CHANGE + ", device_id) VALUES (2, 0, 1)"),
    ("undo_act_change_states_a_change", CHANGE + ", device_id, before_drawn_on_floorplan_id) VALUES (2, 0, 1, 1)"),
    ("room_outline_needs_floor", "UPDATE room SET floor_id = NULL, outline_made_by = 'person' WHERE id = 2"),
    ("undo_act_change_weight_needs_point", CHANGE + ", receiver_id, before_weight) VALUES (2, 0, 1, 1)"),
    ("undo_act_change_calibration_start_needs_receiver", CHANGE + ", calibration_point_id, before_weight, before_calibration_start_ms) VALUES (2, 0, 1, 1, 1)"),
    ("undo_act_floorplan_placement_before_width_m_limit", "INSERT INTO undo_act_floorplan_placement VALUES (1, 1, 1, 0, 0, 0, 8, 0, 0, 0)"),
    # The house.
    ("room_floorplan_needs_outline", "UPDATE room SET drawn_on_floorplan_id = 1 WHERE id = 1"),
    ("room_outline_made_by_words", "UPDATE room SET outline_made_by = 'reconcile' WHERE id = 1"),
    ("room_wall_house3d_colour_form", "INSERT INTO room_wall (room_id, outline_position, corner_x_m, corner_y_m, house3d_colour) VALUES (1, 0, 0, 0, '#5B6B7A')"),
    ("room_wall_outline_position_limit", "INSERT INTO room_wall (room_id, outline_position, corner_x_m, corner_y_m) VALUES (1, -1, 0, 0)"),
    ("room_flat_view_colour_form", "UPDATE room SET flat_view_colour = 'red' WHERE id = 1"),
    ("floor_home_assistant_floor_id_limit", "UPDATE floor SET home_assistant_floor_id = '' WHERE id = 1"),
    ("room_home_assistant_area_id_limit", "UPDATE room SET home_assistant_area_id = '' WHERE id = 1"),
    ("room_enclosure_type_words", "UPDATE room SET enclosure_type = 'garage' WHERE id = 1"),
    ("room_espresense_room_id_limit", "UPDATE room SET espresense_room_id = '' WHERE id = 1"),
    ("house_change_act_word_limit", "INSERT INTO house_change (changed_ms, act_word, changed_things) VALUES (1, '', '{}')"),
    ("learning_room_neighbour_names_another_room", "INSERT INTO learning_room_neighbour (room_id, neighbour_room_id) VALUES (1, 1)"),
    # The floorplans.
    ("floorplan_placed_width_m_limit", "UPDATE floorplan SET placed_width_m = -1 WHERE id = 1"),
    ("floorplan_placed_height_m_limit", "UPDATE floorplan SET placed_height_m = 0 WHERE id = 1"),
    ("floorplan_floorplan_type_words", "UPDATE floorplan SET floorplan_type = 'mower_map' WHERE id = 1"),
    ("floorplan_starter_house_makes_blank", "UPDATE floorplan SET made_by = 'starter_house' WHERE id = 1"),
    ("floorplan_image_image_limit", "INSERT INTO floorplan_image VALUES (1, x'')"),
    ("floorplan_extension_adds_a_margin", "INSERT INTO floorplan_extension VALUES (1, 0, 0, 0, 0)"),
    ("floorplan_file_floorplan_type_words", "INSERT INTO floorplan_file (floorplan_id, floorplan_type) VALUES (1, 'to_scale')"),
    ("floorplan_helper_progress_step_limit", "INSERT INTO floorplan_helper_progress VALUES (1, 1, '')"),
    ("floorplan_reference_measurement_has_two_points", REAL, MEASURE + "(1, 0, 0.5, 0.5, 0.5, 0.5, 1)"),
    ("floorplan_reference_measurement_distance_m_limit", REAL, MEASURE + "(1, 0, 0.5, 0.5, 0.6, 0.5, 0)"),
    ("floorplan_reference_measurement_needs_measured_place", REAL, MEASURE + "(1, 0, 0.5, 0.5, 0.6, 0.5, 1)", "UPDATE floorplan_reference_measurement SET placement_is_provisional = 1"),
    *[("floor_barrier_material_form", f"UPDATE floor_barrier SET material = '{v}' WHERE id = 1") for v in ("", "Metal", "my brick wall", "_x", "a" * 25)],
    ("floorplan_file_room_file_room_name_limit", "INSERT INTO floorplan_file_room VALUES (2, 0, '', NULL, NULL)"),
    ("floorplan_file_room_file_room_number_limit", "INSERT INTO floorplan_file_room VALUES (2, 60, NULL, NULL, NULL)"),
    ("floorplan_file_room_room_decided_by_words", "INSERT INTO floorplan_file_room VALUES (2, 0, NULL, 1, 'guess')"),
    ("floorplan_file_room_decision_complete", "INSERT INTO floorplan_file_room VALUES (2, 0, NULL, 1, NULL)"),
    ("floorplan_file_room_decision_complete", "INSERT INTO floorplan_file_room VALUES (2, 0, NULL, NULL, 'fit')"),
    ("floorplan_tie_in_names_two_floorplans", "INSERT INTO floorplan_tie_in VALUES (1, 1, 0, 0, 10, 8, 0, 0, 1)"),
    ("floorplan_tie_in_placed_width_m_limit", "INSERT INTO floorplan_tie_in VALUES (1, 2, 0, 0, 0, 8, 0, 0, 1)"),
    # The sessions of the AI.
    ("floorplan_ai_session_session_type_words", SESSION + ") VALUES ('furniture', 5)"),
    ("floorplan_ai_session_end_has_reason", SESSION + ", end_ms) VALUES ('scale', 5, 6)"),
    ("floorplan_ai_session_end_has_reason", SESSION + ", end_reason) VALUES ('scale', 5, 'closed')"),
    ("floorplan_ai_session_ends_after_its_start", SESSION + ", end_ms, end_reason) VALUES ('scale', 5, 4, 'closed')"),
    ("floorplan_ai_session_wait_needs_open_session", SESSION + ", end_ms, end_reason, waits_for_new_scale) VALUES ('rooms', 5, 6, 'closed', 1)"),
    ("floorplan_ai_read_end_ms_limit", "INSERT INTO floorplan_ai_read (floorplan_ai_session_id, read_number, floorplan_id, start_ms, end_ms) VALUES (1, 0, 1, 5, 4)"),
    ("floorplan_ai_read_ends_with_answer_or_failure", READ + ", end_ms) VALUES (1, 0, 1, 5, 6)"),
    ("floorplan_ai_read_ends_with_answer_or_failure", READ + ", ai_answer) VALUES (1, 0, 1, 5, '{}')"),
    ("floorplan_ai_read_ends_with_answer_or_failure", READ + ", end_ms, ai_answer, failure_code) VALUES (1, 0, 1, 5, 6, '{}', 'timeout')"),
    ("floorplan_ai_suggestion_wrong_reason_words", PROPOSAL + ", floorplan_ai_session_id, answer, wrong_reason) VALUES (1, 1, '{}', 'stairs', 1, 'wrong', 'ugly')"),
    ("floorplan_ai_suggestion_reason_needs_wrong", PROPOSAL + ", floorplan_ai_session_id, answer, wrong_reason) VALUES (1, 1, '{}', 'stairs', 1, 'right', 'wrong_place')"),
    ("floorplan_ai_suggestion_link_fits_type", PROPOSAL + ", floorplan_ai_session_id, stairs_suggestion_id) VALUES (1, 1, '{}', 'stairs', 1, 1)"),
    ("floorplan_ai_suggestion_suggestion_type_words", PROPOSAL + ", floorplan_ai_session_id) VALUES (1, 1, '{}', 'sofa', 1)"),
    ("floorplan_ai_suggestion_answer_words", PROPOSAL + ", floorplan_ai_session_id, answer) VALUES (1, 1, '{}', 'stairs', 1, 'maybe')"),
    ("floorplan_ai_suggestion_place_complete", PROPOSAL + ", floorplan_ai_session_id, x_fraction) VALUES (1, 1, '{}', 'stairs', 1, 0.5)"),
    ("floorplan_ai_suggestion_without_session_is_wrong", PROPOSAL + ") VALUES (1, 1, '{}', 'stairs')"),
    ("floorplan_ai_suggestion_without_session_is_wrong", PROPOSAL + ", answer) VALUES (1, 1, '{}', 'stairs', 'right')"),
    ("floorplan_ai_suggestion_link_fits_type", PROPOSAL + ", floorplan_ai_session_id) VALUES (1, 1, '{}', 'floor', 1)"),
    *[("floorplan_ai_suggestion_link_fits_type", PROPOSAL + f", floorplan_ai_session_id, {link}) VALUES (1, 1, '{{}}', 'door', 1, 1)") for link in (
        "floor_id", "room_id", "entity_id", "house3d_piece_id")],
    ("floorplan_ai_suggestion_before_facts_need_change", PROPOSAL + ", floorplan_ai_session_id, answer, before_facts) VALUES (1, 1, '{}', 'stairs', 1, 'new', '{}')"),
    ("floorplan_ai_suggestion_before_facts_need_change", PROPOSAL + ", floorplan_ai_session_id, before_facts) VALUES (1, 1, '{}', 'stairs', 1, '{}')"),
    # The barriers.
    ("floor_barrier_inverted_needs_entity", "UPDATE floor_barrier SET state_entity_inverted = 1 WHERE id = 2"),
    ("floor_barrier_open_edge_is_empty", "UPDATE floor_barrier SET barrier_type = 'open_edge', material = 'brick' WHERE id = 1"),
    ("floor_barrier_open_edge_is_empty", "UPDATE floor_barrier SET barrier_type = 'open_edge', attenuation_db = 3 WHERE id = 1"),
    *[("floor_barrier_entities_need_door_or_window", f"UPDATE floor_barrier SET {column} = 4 WHERE id = 1") for column in (
        "state_entity_id", "opener_entity_id", "lock_entity_id")],
    ("floor_barrier_entities_need_door_or_window", "UPDATE floor_barrier SET lock_entity_id = 4 WHERE id = 2", "UPDATE floor_barrier SET barrier_type = 'built_wall' WHERE id = 2"),
    *[("floor_barrier_attenuation_db_limit", f"UPDATE floor_barrier SET attenuation_db = {v} WHERE id = 1") for v in (-1, 31)],
    ("floor_barrier_made_by_words", "UPDATE floor_barrier SET made_by = 'import' WHERE id = 1"),
    ("floor_barrier_point_opening_has_two_ends", "INSERT INTO floor_barrier_point VALUES (2, 'door', 2, 0, 0)"),
    ("floor_barrier_point_opening_has_two_ends", "INSERT INTO floor_barrier_point VALUES (1, 'built_wall', 2, 0, 0)", "UPDATE floor_barrier SET barrier_type = 'door' WHERE id = 1"),
    ("floor_barrier_door_shown_state_words", "INSERT INTO floor_barrier_door (floor_barrier_id, shown_state) VALUES (2, 'closed')"),
    ("floor_barrier_railing_needs_open_edge", "UPDATE floor_barrier SET house3d_railing_type = 'glass' WHERE id = 1"),
    ("floor_barrier_sill_needs_window", "UPDATE floor_barrier SET sill_height_m = 0.9 WHERE id = 2"),
    ("floor_barrier_head_needs_opening", "UPDATE floor_barrier SET head_height_m = 2 WHERE id = 1"),
    ("floor_barrier_head_above_sill", "UPDATE floor_barrier SET sill_height_m = 2, head_height_m = 2 WHERE id = 3"),
    *[("floor_barrier_barrier_type_words", f"UPDATE floor_barrier SET barrier_type = '{v}' WHERE id = 1") for v in ("opening", "wall")],
    ("floor_barrier_door_door_type_words", "INSERT INTO floor_barrier_door (floor_barrier_id, door_type) VALUES (2, 'trapdoor')"),
    ("floor_barrier_door_barrier_type_words", "INSERT INTO floor_barrier_door (floor_barrier_id, barrier_type) VALUES (1, 'wall')"),
    # The devices and their identifiers.
    ("device_device_type_form", "UPDATE device SET device_type = 'Phone' WHERE id = 2"),
    *[("device_with_facts_of_a_person_is_known", f"UPDATE device SET {column} = {value} WHERE id = 4") for column, value in (
        ("name", "'Keys'"), ("stationary_reference", 1), ("locate_screen_viewer", 1), ("guest_tag", 1), ("switches_room_lights", 0), ("alone_in_beacon_report", 1),
        ("rssi_at_1m_dbm", -59), ("height_above_floor_m", 1), ("assigned_room_id", 1))],
    ("device_followed_is_not_ignored", "UPDATE device SET followed = 1, ignored = 1 WHERE id = 2"),
    *[("device_no_solve_no_place", f"UPDATE device SET {column} = 1 WHERE id = 2") for column in (
        "solved_floor_id", "solved_room_id", "solved_z_m", "solved_room_confidence_percent", "solved_certainty_radius_m")],
    *[("device_rssi_at_1m_dbm_limit", f"UPDATE device SET rssi_at_1m_dbm = {v} WHERE id = 2") for v in (-101, -19)],
    ("device_solved_place_complete", "UPDATE device SET solved_ms = 1, solved_x_m = 1 WHERE id = 2"),
    ("identifier_address_has_a_key", "INSERT INTO identifier_address (first_heard_ms, last_heard_ms) VALUES (1, 1)"),
    ("identifier_address_proof_complete", "UPDATE identifier_address SET device_id = 1, device_proven_ms = 1 WHERE id = 1"),
    ("identifier_address_proof_complete", "UPDATE identifier_address SET device_proven_ms = 1 WHERE id = 1"),
    ("identifier_address_public_proof_has_time", "UPDATE identifier_address SET device_id = 1, device_proof = 'public', device_proven_ms = 1 WHERE id = 1"),
    ("identifier_address_guess_near_owner_is_findmy", "INSERT INTO identifier_address_guess VALUES (1, 1, 'address_rotation', 0, 1, 1)"),
    ("identifier_address_guess_needs_no_proof", "UPDATE identifier_address SET device_id = 1, device_proof = 'person', device_proven_ms = 1 WHERE id = 1",
     "INSERT INTO identifier_address_guess VALUES (1, 2, 'findmy', 0, NULL, 1)"),
    ("identifier_address_payload_uuid_has_no_data", "INSERT INTO identifier_address_payload VALUES (1, 'service_uuid', 'feed', x'01')"),
    ("identifier_address_payload_uuid_has_no_data", "INSERT INTO identifier_address_payload VALUES (1, 'manufacturer', '76', NULL)"),
    ("identifier_ibeacon_proof_complete", "UPDATE identifier_ibeacon SET shared_since_ms = 1 WHERE id = 1"),
    ("identifier_ibeacon_shared_reason_words", "UPDATE identifier_ibeacon SET shared_since_ms = 1, shared_reason = 'two places' WHERE id = 1"),
    ("identifier_ibeacon_proof_stays", "UPDATE identifier_ibeacon SET shared_since_ms = 1, shared_reason = 'in_use_at_one_time' WHERE id = 1",
     "UPDATE identifier_ibeacon SET shared_since_ms = NULL, shared_reason = NULL WHERE id = 1"),
    ("identifier_address_advertised_name_limit", f"UPDATE identifier_address SET advertised_name = '{'a' * 249}' WHERE id = 1"),
    ("identifier_ibeacon_device_insert_needs_proof", "INSERT INTO identifier_ibeacon_device (identifier_ibeacon_id, device_id, first_heard_ms, last_heard_ms) VALUES (1, 2, 1, 1)"),
    ("identifier_phone_key_obtained_by_words", KEY + "obtained_by) VALUES ('" + "0" * 32 + "', 1, 'Phone', 'post')"),
    ("identifier_phone_key_tie_needs_device", KEY + "home_assistant_device_tied_ms) VALUES ('" + "0" * 32 + "', 1, 'Phone', 1)"),
    # The receivers, and the heights and the levels.
    *[(f"{table}_height_above_floor_m_limit", f"UPDATE {table} SET height_above_floor_m = {v} WHERE id = 1") for table in (
        "receiver", "device", "entity", "house3d_piece") for v in (-51, 240)],
    ("calibration_point_sender_height_above_floor_m_limit", "UPDATE calibration_point SET sender_height_above_floor_m = 240 WHERE id = 1"),
    *[("receiver_rssi_offset_db_limit", f"UPDATE receiver SET rssi_offset_db = {v} WHERE id = 1") for v in (-51, 51)],
    *[("receiver_weakest_accepted_rssi_dbm_limit", f"UPDATE receiver SET weakest_accepted_rssi_dbm = {v} WHERE id = 1") for v in (-111, -29)],
    ("receiver_place_complete", "UPDATE receiver SET placed_x_m = 1 WHERE id = 1"),
    ("receiver_floorplan_needs_place", "UPDATE receiver SET drawn_on_floorplan_id = 1 WHERE id = 1"),
    ("receiver_out_of_use_complete", "UPDATE receiver SET out_of_use_reason = 'lost' WHERE id = 1"),
    ("receiver_out_of_use_complete", "UPDATE receiver SET out_of_use_since_ms = 1 WHERE id = 1"),
    ("receiver_in_use_has_no_notice", "UPDATE receiver SET out_of_use_notice_dismissed = 1 WHERE id = 1"),
    ("person_figure_complete", "UPDATE person SET house3d_figure_creation_method = 'build' WHERE id = 1"),
    # The entities.
    ("entity_flat_view_marker_width_m_limit", "UPDATE entity SET flat_view_marker_width_m = 0 WHERE id = 2"),
    ("entity_home_assistant_entity_id_form", "INSERT INTO entity (home_assistant_entity_id) VALUES ('light')"),
    ("entity_place_complete", "UPDATE entity SET placed_floor_id = 1, placed_x_m = 1 WHERE id = 2"),
    ("entity_place_complete", "UPDATE entity SET placed_x_m = 1, placed_y_m = 1 WHERE id = 2"),
    ("entity_place_complete", "UPDATE entity SET placed_floor_id = 1 WHERE id = 2"),
    ("entity_floorplan_needs_place", "UPDATE entity SET drawn_on_floorplan_id = 1 WHERE id = 2"),
    ("entity_light_type_needs_light", "UPDATE entity SET light_type = 'wled' WHERE id = 1"),
    ("entity_opener_domain", "UPDATE entity SET opens_a_door = 1 WHERE id = 1"),
    *[("entity_media_player_facts_need_media_player", f"UPDATE entity SET {facts} WHERE id = 2") for facts in (
        "media_player_volume_limit = 0.5", "media_player_room_id = 1, media_player_list_position = 0", "media_player_in_no_room = 1")],
    ("entity_media_player_room_complete", "UPDATE entity SET media_player_room_id = 1 WHERE id = 1"),
    ("entity_media_player_room_complete", "UPDATE entity SET media_player_list_position = 0 WHERE id = 1"),
    ("entity_media_player_in_no_room_names_none", "UPDATE entity SET media_player_in_no_room = 1, media_player_room_id = 1, media_player_list_position = 0 WHERE id = 1"),
    ("entity_media_player_volume_limit_limit", "UPDATE entity SET media_player_volume_limit = 0.05 WHERE id = 1"),
    ("entity_leak_sensor_needs_binary_sensor", "UPDATE entity SET leak_sensor_listing = 'excluded' WHERE id = 2"),
    ("entity_always_on_power_needs_sensor", "UPDATE entity SET always_on_power = 1 WHERE id = 2"),
    ("entity_vacation_evening_light_domain", "UPDATE entity SET vacation_evening_light = 1 WHERE id = 4"),
    # The lights that PadSpan switches.
    ("light_room_rule_off_delay_s_limit", "UPDATE light_room_rule SET off_delay_s = 29"),
    ("light_room_rule_turns_on_when_words", "UPDATE light_room_rule SET turns_on_when = 'never'"),
    ("light_room_rule_light_level_complete", "UPDATE light_room_rule SET turns_on_when = 'below_light_level'"),
    ("light_room_rule_light_level_complete", "UPDATE light_room_rule SET turns_on_when = 'below_light_level', light_sensor_entity_id = 2"),
    ("light_room_rule_light_level_complete", "UPDATE light_room_rule SET light_sensor_entity_id = 2, light_level_limit_lux = 5"),
    ("light_room_rule_quiet_hours_complete", "UPDATE light_room_rule SET quiet_hours_end_minute_of_day = 5"),
    ("light_room_rule_entity_entity_domain_words", "INSERT INTO light_room_rule_entity VALUES (1, 4, 'lock')"),
    ("light_power_team_power_entity_domain_words", TEAM + "power_entity_id = 4, power_entity_domain = 'lock'"),
    ("light_power_team_power_entity_complete", TEAM + "power_entity_id = 2"),
    ("light_power_team_power_cut_needs_power_entity", TEAM + "off_action = 'power_cut'"),
    ("light_power_team_brightness_in_order", TEAM + "dimmest_percent = 50, brightest_percent = 40"),
    ("light_power_team_colour_in_order", TEAM + "warmest_kelvin = 5000, coolest_kelvin = 4000"),
    *[(f"light_power_team_{column}_limit", TEAM + f"{column} = {value}") for column, value in (
        ("hand_change_ends_after_minutes", 1441), ("wake_fade_minutes", 91), ("wake_kelvin", 1499), ("wake_light_stays_minutes", 0), ("bedtime_fade_minutes", 121),
        ("night_light_start_minute_of_day", 1440), ("night_light_end_minute_of_day", -1))],
    ("light_power_team_night_light_complete", TEAM + "night_light_start_minute_of_day = 5"),
    ("light_power_team_day_end_sun_event_words", "INSERT INTO light_power_team_day_end (light_power_team_id, sun_event, offset_minutes) VALUES (1, 'noon', 5)"),
    ("light_power_team_day_end_offset_minutes_limit", "INSERT INTO light_power_team_day_end (light_power_team_id, sun_event, offset_minutes) VALUES (1, 'sunset', 181)"),
    *[("light_power_team_day_end_fixed_time_stands_alone", f"INSERT INTO light_power_team_day_end (light_power_team_id, sun_event, fixed_minute_of_day, {column}) VALUES (1, 'sunset', 420, 5)") for column in (
        "offset_minutes", "earliest_minute_of_day", "latest_minute_of_day")],
    ("light_power_team_day_end_states_something", "INSERT INTO light_power_team_day_end (light_power_team_id, sun_event) VALUES (1, 'sunset')"),
    ("light_power_team_day_end_limits_in_order",
     "INSERT INTO light_power_team_day_end (light_power_team_id, sun_event, earliest_minute_of_day, latest_minute_of_day) VALUES (1, 'sunrise', 500, 400)"),
    ("light_power_team_light_entity_domain_words", TEAM_LIGHT + ", entity_domain) VALUES (1, 4, 'bulb', 'lock')"),
    ("light_power_team_light_power_needs_role", TEAM_LIGHT + ", power_entity_id) VALUES (1, 2, 'bulb', 2)"),
    ("light_power_team_weekday_time_weekday_limit", "INSERT INTO light_power_team_weekday_time VALUES (1, 'wake', 7, 400)"),
    ("light_power_team_weekday_time_time_type_words", "INSERT INTO light_power_team_weekday_time VALUES (1, 'nap', 1, 400)"),
    ("light_wled_run_by_words", "UPDATE light_wled SET run_by = 'home_assistant'"),
    ("light_wled_run_by_fits_team", "UPDATE light_wled SET run_by = NULL"),
    ("light_wled_run_by_fits_team", "UPDATE light_wled SET light_wled_team_id = 1"),
    ("light_wled_kept_sync_needs_change", "UPDATE light_wled SET keeps_stored_sync = 1"),
    ("light_wled_leader_needs_team", "UPDATE light_wled SET leads_team = 1"),
    ("light_wled_mac_address_form", "UPDATE light_wled SET mac_address = '5a:5a:5a:00:00:21'"),
    ("light_wled_team_sync_group_fits_run_by", "UPDATE light_wled_team SET sync_group = 1"),
    ("light_wled_team_sync_group_fits_run_by", "UPDATE light_wled_team SET run_by = 'wled_sync'"),
    ("light_wled_team_sync_group_limit", "UPDATE light_wled_team SET run_by = 'wled_sync', sync_group = 9"),
    # The entities that a setting names.
    ("setting_entity_entity_job_words", "INSERT INTO setting_entity VALUES ('siren', 2, 'light')"),
    *[("setting_entity_domain_fits_job", f"INSERT INTO setting_entity VALUES ('{job}', 2, 'light')") for job in (
        "rain_sensor", "weather", "weather_warning", "spoken_message_voice", "picture_reader", "second_picture_reader")],
    ("entity_media_source_states_something", "INSERT INTO entity_media_source (entity_id, source_name) VALUES (1, 'Radio')"),
    # The calibration.
    ("calibration_point_standstill_needs_outing", POINT + "robovac_standstill_id) VALUES (1, 1, 1, 'robovac', 1)"),
    ("calibration_point_automatic_needs_sender", "INSERT INTO calibration_point (x_m, y_m, collected_ms, made_by) VALUES (1, 1, 1, 'automatic')"),
    ("calibration_point_robovac_facts_need_robovac", POINT + "robovac_repeat_place_id) VALUES (1, 1, 1, 'person', 1)"),
    ("calibration_point_robovac_facts_need_robovac", POINT + "robovac_outing_id) VALUES (1, 1, 1, 'person', 1)"),
    ("calibration_point_floorplan_needs_floor", POINT + "drawn_on_floorplan_id) VALUES (1, 1, 1, 'person', 1)"),
    ("calibration_radio_model_test_counts", "UPDATE calibration_radio_model SET test_room_spot_count = 9"),
    ("calibration_radio_model_test_counts", "UPDATE calibration_radio_model SET test_previous_correct_room_count = 9"),
    ("calibration_floor_weight_complete", "UPDATE calibration_floor_weight SET radio_fit_weight = 0.5"),
    ("calibration_floor_weight_better_needs_weights", "UPDATE calibration_floor_weight SET test_outcome = 'better'"),
    ("calibration_floor_weight_test_learnt_correct_count_limit", "UPDATE calibration_floor_weight SET test_learnt_correct_count = 10"),
    ("calibration_radio_model_input_digest_form", "UPDATE calibration_radio_model SET input_digest = 'x'"),
    ("calibration_accuracy_test_point_test_method_words", "INSERT INTO calibration_accuracy_test (id, tested_ms) VALUES (1, 1)",
     "INSERT INTO calibration_accuracy_test_point (calibration_point_id, test_method) VALUES (1, 'guess')"),
    ("calibration_radio_receiver_line_visit_count_limit", "INSERT INTO calibration_radio_receiver_line VALUES (1, 1, -60, 20, -1, NULL)"),
    # The history and the captures.
    ("history_device_location_place_complete", "INSERT INTO history_device_location (device_id, solved_ms, x_m) VALUES (1, 1, 5)"),
    ("history_device_location_before_offset_complete", "INSERT INTO history_device_location (device_id, solved_ms, room_id, before_room_offset_x_m) VALUES (1, 1, 1, 5)"),
    ("history_device_location_strongest_receiver_complete", "INSERT INTO history_device_location (device_id, solved_ms, room_id, strongest_receiver_id) VALUES (1, 1, 1, 1)"),
    ("history_device_location_has_an_answer", "INSERT INTO history_device_location (device_id, solved_ms) VALUES (1, 1)"),
    ("history_device_location_solve_method_words", "INSERT INTO history_device_location (device_id, solved_ms, room_id, solve_method) VALUES (1, 1, 1, 'guess')"),
    ("history_room_span_ends_after_its_start", "INSERT INTO history_room_span (device_id, start_ms, end_ms, start_reason) VALUES (1, 9, 8, 'arrival')"),
    ("history_heard_span_ends_after_its_start", "INSERT INTO history_heard_span VALUES (1, 9, 8, -70)"),
    ("capture_session_end_has_reason", "UPDATE capture_session SET end_ms = start_ms WHERE id = 1"),
    ("capture_session_ends_after_its_start", "UPDATE capture_session SET end_ms = 1, end_reason = 'person' WHERE id = 1"),
    ("capture_session_dropped_device_record_count_limit", "UPDATE capture_session SET dropped_device_record_count = -1 WHERE id = 1"),
    ("capture_device_address_ends_after_its_start", "INSERT INTO capture_device_address (capture_device_id, address_or_espresense_id, start_ms, end_ms) VALUES (1, 'x', 2, 1)"),
    ("capture_device_location_place_complete", SOLVE + ", x_m) VALUES (1, 1, 1)"),
    ("capture_truth_span_place_complete", "UPDATE capture_truth_span SET x_m = 1 WHERE id = 1"),
    ("capture_truth_span_ends_after_its_start", "UPDATE capture_truth_span SET end_ms = 1 WHERE id = 1"),
    # The scores, the learning.
    ("accuracy_score_day_counts", "UPDATE accuracy_score_day SET correct_room_count = 5"),
    ("accuracy_score_day_room_counts", f"INSERT INTO accuracy_score_day_room VALUES ({T}, 'dock', 1, 3, 2, 3)"),
    ("learning_room_transition_names_two_rooms", "INSERT INTO learning_room_transition (from_room_id, to_room_id) VALUES (1, 1)"),
    ("learning_floor_attenuation_names_two_floors", "INSERT INTO learning_floor_attenuation VALUES (1, 1, 5, 1, 1)"),
    # The guests and the automations.
    ("guest_stay_end_has_reason", STAY + "(2, 'x', 0, 0, 1, 2, NULL)"),
    ("guest_stay_running_has_device", STAY + "(NULL, 'x', NULL, NULL, 1, NULL, NULL)"),
    *[("guest_stay_end_has_report", STAY + f"(2, 'x', {counts}, 1, 2, 'person')") for counts in ("NULL, 0", "0, NULL")],
    *[("guest_stay_end_has_report", f"UPDATE guest_stay SET {column} = 5 WHERE id = 1") for column in (
        "return_count", "departure_count", "first_arrival_ms", "last_departure_ms")],
    ("guest_stay_room_time_duration_ms_limit", "INSERT INTO guest_stay_room_time VALUES (1, 1, 0)"),
    ("guest_stay_ends_after_its_start", STAY + "(2, 'x', 0, 0, 3, 2, 'person')"),
    ("guest_stay_plan_ends_after_its_start", "UPDATE guest_stay SET planned_end_ms = start_ms WHERE id = 1"),
    ("guest_stay_quiet_hours_complete", "UPDATE guest_stay SET quiet_hours_start_minute_of_day = 5"),
    ("presence_automation_scene_turns_on_alone", RULE + "(1, 'arrival', 'turn_off', 3, 'scene')"),
    ("presence_automation_entity_domain_words", RULE + "(1, 'arrival', 'turn_on', 4, 'lock')"),
    ("presence_automation_entity_domain_words", "UPDATE presence_automation SET entity_id = 4, entity_domain = 'lock' WHERE id = 1"),
    ("presence_automation_scene_turns_on_alone", "UPDATE presence_automation SET entity_id = 3, entity_domain = 'scene' WHERE id = 1",
     "UPDATE presence_automation SET entity_action = 'turn_off' WHERE id = 1"),
    ("guest_stay_off_limits_room_end_ms_limit", "INSERT INTO guest_stay_off_limits_room VALUES (1, 1, 5, 4)"),
    ("guest_stay_alert_alert_type_words", "INSERT INTO guest_stay_alert VALUES (1, 0, 5, 'lost', NULL)"),
    ("guest_stay_alert_room_fits_type", "INSERT INTO guest_stay_alert VALUES (1, 0, 5, 'arrival', 1)"),
    ("guest_stay_alert_room_fits_type", "INSERT INTO guest_stay_alert VALUES (1, 0, 5, 'off_limits_room', NULL)"),
    ("entity_keeps_its_domain", "UPDATE entity SET home_assistant_entity_id = 'lock.other' WHERE id = 2"),
    ("entity_keeps_its_domain", "UPDATE entity SET home_assistant_entity_id = 'sensor.made_up' WHERE id = 5"),
    # The ingest rules.
    ("ingest_rule_mask_has_reason", "INSERT INTO ingest_rule (list_position, matched_property, matched_value) VALUES (0, 'name', 'A')"),
    ("ingest_rule_matched_value_form", "INSERT INTO ingest_rule (list_position, matched_property, matched_value, drop_reason) VALUES (0, 'name', 'A ', 'x')"),
    # The upgrade and the relay wizard.
    ("upgrade_omission_reason_limit", "INSERT INTO upgrade_omission VALUES ('padspan_ha.made_up', 0, 'room_outline', NULL, '')"),
    ("relay_build_build_type_words", BUILD + ") VALUES (1, 2, 'Gate', 'gate')"),
    ("relay_build_pulse_s_limit", BUILD + ", pulse_s) VALUES (1, 2, 'Gate', 'momentary_opener', 0)"),
    ("relay_build_travel_s_limit", BUILD + ", cover_class, travel_s) VALUES (1, 2, 'Gate', 'two_direction_opener', 'gate', 0)"),
    ("relay_build_cover_class_words", BUILD + ", travel_s, cover_class) VALUES (1, 2, 'Gate', 'two_direction_opener', 20, 'ramp')"),
    ("relay_build_cover_class_fits_type", BUILD + ", travel_s) VALUES (1, 2, 'Gate', 'two_direction_opener', 20)"),
    ("relay_build_cover_class_fits_type", BUILD + ", cover_class) VALUES (1, 2, 'Gate', 'relay_light', 'gate')"),
    ("relay_build_relock_s_limit", BUILD + ", pulse_s, relock_s) VALUES (1, 2, 'Gate', 'momentary_lock', 1, 0)"),
    ("relay_build_times_fit_type", BUILD + ") VALUES (1, 2, 'Gate', 'momentary_opener')"),
    ("relay_build_times_fit_type", BUILD + ", cover_class, pulse_s, travel_s) VALUES (1, 2, 'Gate', 'two_direction_opener', 'gate', 1, 20)"),
    ("relay_build_times_fit_type", BUILD + ", pulse_s) VALUES (1, 2, 'Lamp', 'relay_light', 1)"),
    ("relay_build_times_fit_type", BUILD + ", pulse_s) VALUES (1, 2, 'Gate', 'momentary_lock', 1)"),
    ("relay_build_position_sensor_needs_two_relays", BUILD + ", pulse_s, position_sensor_entity_id) VALUES (1, 2, 'Gate', 'momentary_opener', 1, 1)"),
    ("relay_build_inverted_needs_sensor", BUILD + ", travel_s, cover_class, position_sensor_inverted) VALUES (1, 2, 'Gate', 'two_direction_opener', 20, 'gate', 1)"),
    ("relay_build_part_part_type_words", BUILD + ", pulse_s) VALUES (1, 2, 'Gate', 'momentary_opener', 1)", "INSERT INTO relay_build_part VALUES (1, 'relay', 'a')"),
    ("relay_build_relay_relay_role_words", BUILD + ", pulse_s) VALUES (1, 2, 'Gate', 'momentary_opener', 1)", "INSERT INTO relay_build_relay VALUES (1, 'momentary_opener', 1, 'stop')"),
    ("relay_build_relay_role_fits_type", BUILD + ", pulse_s) VALUES (1, 2, 'Gate', 'momentary_opener', 1)", "INSERT INTO relay_build_relay VALUES (1, 'momentary_opener', 1, 'open')"),
    ("relay_build_relay_role_fits_type", BUILD + ", travel_s, cover_class) VALUES (1, 2, 'Gate', 'two_direction_opener', 20, 'gate')",
     "INSERT INTO relay_build_relay VALUES (1, 'two_direction_opener', 1, 'pulse')"),
    ("relay_build_relay_role_fits_type", BUILD + ") VALUES (1, 2, 'Lamp', 'relay_light')", "INSERT INTO relay_build_relay VALUES (1, 'relay_light', 1, 'close')"),
    # The 3D house and the client.
    ("house3d_piece_stair_goes_to_another_floor", "UPDATE house3d_piece SET stair_to_floor_id = 1 WHERE id = 1"),
    *[(f"house3d_recipe_{size}_limit", RECIPE + f", device_id) VALUES ('x', {', '.join('0' if size == s else '1' for s in ('width_m', 'depth_m', 'height_m'))}, 1)")
      for size in ("width_m", "depth_m", "height_m")],
    *[(f"house3d_model_{size}_limit", f"UPDATE house3d_model SET {size} = 0 WHERE id = 1") for size in ("width_m", "depth_m", "height_m")],
    ("house3d_model_file_file_path_limit", "UPDATE house3d_model_file SET file_path = ''"),
    ("house3d_model_file_file_type_words", "UPDATE house3d_model_file SET file_type = 'licence'"),
    ("house3d_model_file_file_sha256_form", "UPDATE house3d_model_file SET file_sha256 = 'x'"),
    ("house3d_recipe_library_submission_id_limit", RECIPE + ", device_id, library_submission_id) VALUES ('x', 1, 1, 1, 1, '')"),
    ("house3d_recipe_file_piece_complete", RECIPE + ", house3d_piece_id, file_piece_number) VALUES ('x', 1, 1, 1, 1, 1)"),
    ("house3d_recipe_has_one_owner", RECIPE + ") VALUES ('x', 1, 1, 1)"),
    ("house3d_recipe_has_one_owner", RECIPE + ", device_id, receiver_id) VALUES ('x', 1, 1, 1, 1, 1)"),
    ("house3d_director_subject_names_one_thing", "INSERT INTO house3d_director_subject (list_position, person_id, device_id) VALUES (0, 1, 1)"),
    ("house3d_director_subject_trigger_event_words", "INSERT INTO house3d_director_subject (list_position, person_id, trigger_event) VALUES (0, 1, 'departure')"),
    ("client_tip_states_something", "INSERT INTO client_tip (tip_word) VALUES ('guest_tags')"),
    ("client_tip_shown_complete", "INSERT INTO client_tip (tip_word, first_shown_ms) VALUES ('guest_tags', 5)"),
    ("client_tip_shown_complete", "INSERT INTO client_tip (tip_word, first_shown_ms, last_shown_ms) VALUES ('guest_tags', 5, 4)"),
    *[("setting_setting_key_form", f"INSERT INTO setting VALUES ('{key}', 1)") for key in ("", "Quiet", "quiet mode", "1st", "a" * 81)],
    *[("setting_value_is_one_value", f"INSERT INTO setting VALUES ('quiet_mode', {value})") for value in ("x'00'", "printf('%1001d', 1)")],
    ("calibration_point_walk_needs_room", "INSERT INTO calibration_point (x_m, y_m, collected_ms, made_by) VALUES (1, 1, 1, 'room_walk')"),
    # The robovacs.
    ("robovac_segment_room_decided_by_words", "UPDATE robovac_segment SET room_id = 1, room_decided_by = 'guess' WHERE id = 1"),
    ("robovac_segment_room_decision_complete", "UPDATE robovac_segment SET room_id = 1 WHERE id = 1"),
    ("robovac_segment_room_decision_complete", "UPDATE robovac_segment SET room_decided_by = 'person' WHERE id = 1"),
    ("robovac_program_on_has_no_off_reason", "UPDATE robovac SET beacon_program_on = 1, beacon_program_off_reason = 'first_pause' WHERE id = 1"),
    ("robovac_map_backup_complete", "UPDATE robovac_map SET vendor_backup_id = 'x' WHERE id = 1"),
    ("robovac_map_placement_placed_by_words", LINE_UP + ") VALUES (1, 1, 0, 0, 0, 'guess', 5)"),
    ("robovac_map_placement_fit_complete", LINE_UP + ", fit_score) VALUES (1, 1, 0, 0, 0, 'automatic', 5, 0.9)"),
    ("robovac_map_placement_ends_after_its_start", LINE_UP + ", end_ms) VALUES (1, 1, 0, 0, 0, 'person', 5, 4)"),
    ("robovac_map_floorplan_has_type", "UPDATE robovac_map SET floorplan_id = 1 WHERE id = 1"),
    ("robovac_map_floorplan_type_words", "UPDATE robovac_map SET floorplan_id = 1, floorplan_type = 'to_scale' WHERE id = 1"),
    ("robovac_preset_room_names_one_thing", "INSERT INTO robovac_preset_room (robovac_preset_id, room_number) VALUES (1, 0)"),
    ("robovac_preset_room_names_one_thing", "INSERT INTO robovac_preset_room VALUES (1, 0, 1, 1)"),
    ("robovac_outing_room_names_one_thing", "INSERT INTO robovac_outing_room (robovac_outing_id, room_number) VALUES (1, 0)"),
    ("robovac_outing_outing_type_words", OUTING + ", outing_type) VALUES (1, 5, 6, 'idle', 'padspan', 'job')"),
    ("robovac_outing_end_has_reason", OUTING + ") VALUES (1, 5, 6, NULL, 'padspan')"),
    ("robovac_outing_ends_after_its_start", OUTING + ") VALUES (1, 5, 4, 'idle', 'padspan')"),
    ("robovac_outing_failure_has_code", OUTING + ") VALUES (1, 5, 6, 'failed', 'padspan')"),
    ("robovac_outing_failure_has_code", OUTING + ", failure_code) VALUES (1, 5, NULL, NULL, 'padspan', 'unreachable')"),
    ("robovac_outing_run_has_targets", OUTING + ", outing_type) VALUES (1, 5, 6, 'finished', 'padspan', 'target')"),
    ("robovac_outing_run_has_targets", OUTING + ", outing_type, target_count, unreached_target_count) VALUES (1, 5, 6, 'docked', 'padspan', 'full', 3, 0)"),
    ("robovac_outing_run_has_targets", OUTING + ", target_count, unreached_target_count) VALUES (1, 5, 6, 'docked', 'padspan', 3, 0)"),
    ("robovac_outing_unreached_target_count_limit", OUTING + ", outing_type, target_count, unreached_target_count) VALUES (1, 5, 6, 'finished', 'padspan', 'target', 3, 4)"),
    ("robovac_outing_pause_needs_running_outing", OUTING + ", pause_ordered_ms) VALUES (1, 5, 6, 'idle', 'padspan', 5)"),
    ("robovac_outing_points_removal_complete", OUTING + ", calibration_points_removed_ms) VALUES (1, 5, 6, 'idle', 'padspan', 1)"),
    ("robovac_outing_line_up_check_words", OUTING + ", line_up_check) VALUES (1, 5, 6, 'idle', 'padspan', 'ok')"),
    ("robovac_standstill_place_needs_map", STILL + ", map_x_m, map_y_m) VALUES (1, 1, 5, 'still', 1, 1)"),
    ("robovac_outing_error_stop_outcome_words", "INSERT INTO robovac_outing_error_stop (robovac_outing_id, stopped_ms, outcome) VALUES (1, 5, 'going')"),
    ("robovac_wifi_report_access_point_bssid_form",
     "INSERT INTO robovac_wifi_report (robovac_id, measured_ms, connection_state, robovac_standstill_id, access_point_bssid) VALUES (1, 1, 'connected', 1, '5A:5A:5A:00:00:0F')"),
    ("robovac_wifi_report_has_one_place", WIFI + "NULL, NULL, NULL, NULL)"),
    ("robovac_wifi_report_has_one_place", WIFI + "1, 1, 2, 2)"),
    ("robovac_wifi_report_place_complete", WIFI + "NULL, NULL, 2, 2)"),
    ("robovac_finding_answer_names_its_receiver", ANSWER + ") VALUES (1, 'ignore', 'receiver_silent')"),
    ("robovac_finding_answer_names_its_door", ANSWER + ") VALUES (1, 'ignore', 'unused_door')"),
    ("robovac_finding_answer_names_its_rooms", ANSWER + ", room_id) VALUES (1, 'ignore', 'open_space', 1)"),
    ("robovac_finding_answer_names_its_rooms", ANSWER + ") VALUES (1, 'ignore', 'points_in_other_room')"),
    ("robovac_finding_answer_names_its_place", ANSWER + ", x_m, y_m) VALUES (1, 'ignore', 'floor_past_room', 1, 1)"),
    ("robovac_finding_answer_names_its_place", ANSWER + ", room_id, other_room_id) VALUES (1, 'wall', 'doorway', 1, 2)"),
    ("robovac_finding_answer_fits_the_question", ANSWER + ", receiver_id) VALUES (1, 'wall', 'receiver_weak', 1)"),
    ("robovac_standstill_place_complete", STILL + ", robovac_map_id, map_x_m) VALUES (1, 1, 5, 'still', 1, 1)"),
    ("robovac_standstill_times_in_order", STILL + ", start_ms) VALUES (1, 1, 5, 'still', 6)"),
    ("robovac_standstill_times_in_order", STILL + ", start_ms, end_ms) VALUES (1, 1, 5, 'still', 4, 3)"),
    ("robovac_standstill_place_choice_needs_pause", STILL + ", place_choice_reason) VALUES (1, 1, 5, 'still', 'probe')"),
    ("robovac_standstill_alarm_and_dock", STILL + ", tag_fell_off_alarm) VALUES (1, 1, 5, 'still', 0)"),
    ("robovac_standstill_no_outing_only_at_dock", STILL + ") VALUES (1, NULL, 5, 'still')"),
    ("robovac_room_offset_offset_and_status", OFFSET + ", unlimited_offset_m, cell_disagreement_m) VALUES (1, 1, 1, 1, 1, 0.5, 'applied', 1, 1)"),
    ("robovac_room_offset_unlimited_offset_and_status", OFFSET + ", unlimited_offset_m) VALUES (1, 1, 1, 1, 1, 0.5, 'close', 1)"),
    ("robovac_room_offset_limit_needs_offset", OFFSET + ", unlimited_offset_m, cell_disagreement_m, offset_limited) VALUES (1, 1, 1, 1, 1, 0.5, 'close', 1, 1, 1)"),
    ("robovac_room_offset_batch_standstills_digest_form", "UPDATE robovac_room_offset_batch SET standstills_digest = 'x' WHERE id = 1"),
]


def _guards(db: sqlite3.Connection) -> dict[str, str]:
    """The message of each trigger that refuses a statement, by the trigger's name."""
    found = {name: re.findall(r"RAISE\(ABORT, '([^']*)'\)", sql) for name, sql in db.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger'")}
    return {name: message for name, messages in found.items() for message in messages}


@pytest.fixture(scope="module")
def house():
    db = new_database()
    for statement in BASE:
        db.execute(statement)
    yield db
    db.close()


@pytest.mark.parametrize(("rule", "statements"), [(name, statements) for name, *statements in CASES], ids=[case[0] for case in CASES])
def test_a_statement_that_breaks_a_rule_is_refused_with_the_rules_name(house, rule, statements) -> None:
    message = _guards(house).get(rule, f"CHECK constraint failed: {rule}")
    house.execute("SAVEPOINT one_case")
    try:
        for setup in statements[:-1]:
            house.execute(setup)
        with pytest.raises(sqlite3.IntegrityError) as refused:
            house.execute(statements[-1])
        assert str(refused.value) == message
    finally:
        house.execute("ROLLBACK TO one_case")
        house.execute("RELEASE one_case")


def test_each_table_rule_and_each_guard_of_the_database_has_a_case(house) -> None:
    rules = set(_guards(house))
    for (sql,) in house.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"):
        # A rule of a whole table stands on a line of its own. A rule of one column stands behind the column.
        rules.update(re.findall(r"^    CONSTRAINT (\w+)", sql, re.M))
    assert len(rules) > 50, "the test found too few rules to prove anything"
    assert sorted(rules - {case[0] for case in CASES}) == []
