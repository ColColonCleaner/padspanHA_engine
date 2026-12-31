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
from schema_db import SCHEMA, new_database

T = 1_798_400_000_000               # a time in milliseconds
DIGEST = "0" * 64                   # a sha256
PLAN = ("INSERT INTO floorplan (id, name, floor_id, floorplan_image_id, floorplan_type, placed_origin_x_m, placed_origin_y_m, placed_width_m, placed_depth_m)"
        " VALUES ")
BASE = [
    "INSERT INTO floor (id, name, storey_number, bottom_z_m, top_z_m) VALUES (1, 'Ground', 0, 0, 2.8), (2, 'Upstairs', 1, 2.8, 5.6)",
    "INSERT INTO floorplan_image (id, width_pixels, height_pixels) VALUES (1, 1000, 800), (2, 1000, 800)",
    PLAN + "(1, 'Floorplan', 1, 1, 'scale_drawing', 0, 0, 10, 8), (2, 'Scan', 1, 2, 'scan', 0, 0, 10, 8)",
    "INSERT INTO room (id, floor_id, name) VALUES (1, 1, 'Kitchen'), (2, 1, 'Hall')",
    "INSERT INTO device (id) VALUES (1), (2), (3)",
    "UPDATE device SET guest_tag = 1 WHERE id = 1",
    f"INSERT INTO identifier_address (id, address, first_heard_ms, last_heard_ms) VALUES (1, '5A:5A:5A:00:00:11', {T}, {T}), (2, '5A:5A:5A:00:00:12', {T}, {T})",
    "INSERT INTO receiver (id, feed_source_id) VALUES (1, 'made-up-1'), (2, 'made-up-2')",
    "INSERT INTO furniture_piece (id, placed_floor_id, creation_method, placed_x_m, placed_y_m, placed_z_m) VALUES (1, 1, 'build', 1, 1, 0)",
    "INSERT INTO entity (id, home_assistant_entity_id) VALUES (1, 'media_player.made_up'), (2, 'light.made_up'), (3, 'scene.made_up'), (4, 'lock.made_up'), (5, 'person.made_up')",
    "INSERT INTO person (id, entity_id) VALUES (1, 5)",
    "INSERT INTO building_element (id, floor_id, list_position, name, building_element_type, bottom_z_m, top_z_m) VALUES (1, 1, 0, 'Wall', 'built_wall', NULL, NULL), (2, 1, 1, 'Door', 'door', NULL, 2.1), (3, 1, 2, 'Window', 'window', 0.9, 2.1)",
    "INSERT INTO calibration_point (id, x_m, y_m, measured_ms) VALUES (1, 1, 1, 1)",
    "INSERT INTO robovac (id, list_position, tag_device_id, network_address) VALUES (1, 0, 3, 'one.made.up')",
    "INSERT INTO robovac_map (id, robovac_id, maker_map_id) VALUES (1, 1, '7')",
    "INSERT INTO robovac_segment (id, robovac_map_id, robovac_id, maker_segment_id) VALUES (1, 1, 1, '16')",
    "INSERT INTO robovac_preset (id, robovac_id, name, list_position) VALUES (1, 1, 'Made-up preset', 0)",
    f"INSERT INTO robovac_outing (id, robovac_id, outing_type, start_ms, end_ms, end_reason, started_by) VALUES (1, 1, 'full', {T}, {T + 9}, 'docked', 'padspan')",
    "INSERT INTO robovac_standstill (id, robovac_id, robovac_outing_id, standstill_type) VALUES (1, 1, 1, 'pause')",
    f"INSERT INTO robovac_room_offset_batch (id, newest_standstill_ms, standstill_count, standstills_digest) VALUES (1, {T}, 3, '{DIGEST}')",
    f"INSERT INTO capture_session (id, start_ms, device_selection, engine_version, data_mode, solver_input_version, solver_input) VALUES (1, {T}, 'known', '0', 'live', 1, '{{}}')",
    f"INSERT INTO capture_statement (id, capture_session_id, start_ms, room_id) VALUES (1, 1, {T}, 1)",
    "INSERT INTO capture_device (id, capture_session_id, device_id) VALUES (1, 1, 2)",
    f"INSERT INTO guest_stay (id, device_id, name, start_ms) VALUES (1, 1, 'Made-up guest', {T})",
    "INSERT INTO identifier_ibeacon (id, uuid, major, minor) VALUES (1, '00000000-0000-0000-0000-000000000000', 1, 1), (2, '00000000-0000-0000-0000-000000000000', 1, 2)",
    "INSERT INTO identifier_ibeacon_device (identifier_ibeacon_id, device_id) VALUES (1, 1), (2, 2)",
    "INSERT INTO config_act (id, act_type, author_id, acted_ms) VALUES (1, 'room_rename', 1, 1)",
    "INSERT INTO config_change (id, config_act_id, table_name, row_key, change_type) VALUES (1, 1, 'room', '[1]', 'update')",
    "INSERT INTO floorplan_file (floorplan_id, floorplan_type) VALUES (2, 'scan')",
    "INSERT INTO floorplan_ai_session (id, session_type, start_ms) VALUES (1, 'rooms', 5)",
    "INSERT INTO upgrade_store_file (store_file_name, sha256, result) VALUES ('padspan_ha.made_up', '" + "0" * 64 + "', 'read')",
    f"INSERT INTO accuracy_daily_statistic (day_start_ms, known_place_type, check_count, correct_floor_count, room_check_count, correct_room_count) VALUES ({T}, 'dock', 5, 5, 4, 3)",
    f"INSERT INTO calibration_radio_model (id, radio_model_type, test_outcome, input_digest) VALUES (1, 'lines', 'kept', '{DIGEST}')",
    "UPDATE calibration_radio_model SET floor_test_outcome = 'kept', floor_test_spot_count = 9, floor_test_usual_correct_count = 5, floor_test_learned_correct_count = 5",
    "INSERT INTO subzone (id, floor_id, name) VALUES (1, 1, 'Desk')",
    "INSERT INTO presence_automation (id, trigger_event, entity_action, entity_id, entity_domain, device_id) VALUES (1, 'arrival', 'turn_on', 2, 'light', 2)",
    "INSERT INTO light_room_rule (room_id) VALUES (1)",
    "INSERT INTO light_day_curve (id, name) VALUES (1, 'Made-up curve')",
    "INSERT INTO light_group (id, name, light_day_curve_id) VALUES (1, 'Made-up group', 1)",
    "INSERT INTO light_wled_group (id, name) VALUES (1, 'Made-up group')",
    "INSERT INTO light_wled (id, mac_address, controlled_by) VALUES (1, '5A:5A:5A:00:00:21', 'wled_sync')",
    "INSERT INTO viewer_saved_view (id, name, list_position, projection, camera_target_x_m, camera_target_y_m, camera_target_z_m, camera_rotation_degrees, camera_tilt_degrees, visible_length_m, floor_gap_m,"
    " floor_shift_m) VALUES (1, 'Made-up view', 0, 'perspective', 1, 2, 0, 45, 35, 12, 0, 0)",
    "INSERT INTO viewer_preset (id, name, list_position, theme_on, theme, lights_fitted_to_room, brightness_lines_shown, beacons_shown, marker_codes_hidden,"
    " unchanged_lights_hidden, glow_on, glow_style, glow_reach_fraction, glow_edge_smoothness, glow_faintness_fraction) VALUES (1, 'Made-up preset', 0, 1, 'classic', 0, 0, 1, 0, 0, 1, 'halo', 0.5, -0.2, 0)",
    "INSERT INTO house_scene (id, name, list_position) VALUES (1, 'Made-up scene', 0)",
    "INSERT INTO house_scene_light (house_scene_id, entity_id, turned_on, brightness_fraction, color_mode) VALUES (1, 2, 1, 0.5, 'brightness')",
    "INSERT INTO entity (id, home_assistant_entity_id) VALUES (6, 'fan.made_up')",
    "INSERT INTO house_scene_fan (house_scene_id, entity_id, turned_on, speed_fraction) VALUES (1, 6, 1, 0.5)",
    "INSERT INTO furniture_model_library (id, name) VALUES (1, 'Made-up library')",
    "INSERT INTO furniture_model (id, furniture_model_library_id, library_model_id, name, width_m, depth_m, height_m) VALUES (1, 1, 'sofa', 'Sofa', 2, 1, 1)",
    f"INSERT INTO furniture_model_file (furniture_model_id, file_path, file_type, file_sha256) VALUES (1, 'sofa/sofa.obj', 'form', '{DIGEST}')",
]
CHANGE = "INSERT INTO config_change (config_act_id, table_name, row_key, change_type) VALUES "
VALUE = "INSERT INTO config_change_value VALUES "
SOLVE = "INSERT INTO capture_device_location (capture_device_id, solved_ms"
OUTING = "INSERT INTO robovac_outing (robovac_id, start_ms, end_ms, end_reason, started_by"
STILL = "INSERT INTO robovac_standstill (robovac_id, robovac_outing_id, standstill_type"
LINE_UP = "INSERT INTO robovac_map_placement (robovac_map_id, floor_id, placed_origin_x_m, placed_origin_y_m, placed_origin_z_m, placed_rotation_degrees, lined_up_by, placed_ms"
WIFI = "INSERT INTO robovac_wifi_level (robovac_id, measured_ms, connection_state, robovac_standstill_id, robovac_map_id, map_x_m, map_y_m) VALUES (1, 1, 'connected', "
PLAYER = "INSERT INTO entity_media_player (entity_id"
BUILD = "INSERT INTO relay_build (id, entity_id, name, build_type"
ANSWER = "INSERT INTO accuracy_finding_answer (answered_ms, answer, finding_type"
OFFSET = "INSERT INTO robovac_room_offset (robovac_room_offset_batch_id, room_id, standstill_count, cell_count, clean_count, median_error_m, offset_status"
POINT = "INSERT INTO calibration_point (x_m, y_m, measured_ms, creation_method, "
STAY = "INSERT INTO guest_stay (device_id, name, start_ms, end_ms, end_reason) VALUES "
GUEST_ROOM = "INSERT INTO guest_stay_room (id, guest_stay_id, room_id, start_ms, end_ms, start_reason) VALUES (1, 1, 1, "
RECIPE = "INSERT INTO viewer_recipe (recipe_type, width_m, depth_m, height_m"
RULE = "INSERT INTO presence_automation (device_id, trigger_event, entity_action, entity_id, entity_domain) VALUES "
GROUP = "UPDATE light_group SET "
CURVE = "UPDATE light_day_curve SET "
GROUP_MEMBER = "INSERT INTO light_group_member (light_group_id, entity_id, member_role"
SESSION = "INSERT INTO floorplan_ai_session (session_type, start_ms"
READ = "INSERT INTO floorplan_ai_read (floorplan_ai_session_id, read_number, floorplan_id, start_ms"
PROPOSAL = "INSERT INTO floorplan_ai_suggestion (seen_sha256, floorplan_id, suggestion_number, suggestion_type"
SEEN = f") VALUES ('{DIGEST}', 1, 1, "
QUESTION = "INSERT INTO floorplan_ai_question (floorplan_ai_session_id, question_number, floorplan_id, question_type"
KEY = "INSERT INTO identifier_phone_key (identity_resolving_key, device_id, phone_name, "
MEASURE = ("INSERT INTO floorplan_known_length (floorplan_id, measurement_number, first_point_x_fraction, first_point_y_fraction,"
           " second_point_x_fraction, second_point_y_fraction, distance_m) VALUES ")
REAL = "UPDATE floorplan SET placement_is_provisional = 0 WHERE id = 1"
NAMES = {"author": 255, "floor": 80, "room": 100, "floorplan": 120, "building_element": 200, "device": 48, "receiver": 120, "entity": 120,
         "capture_session": 60, "subzone": 40, "furniture_piece": 60, "guest_stay": 60, "robovac": 40,
         "robovac_segment": 100, "robovac_preset": 40, "light_group": 60, "light_day_curve": 60, "light_wled_group": 60, "viewer_preset": 60, "viewer_saved_view": 60,
         "furniture_model_library": 120, "furniture_model": 200}

# (the rule's or the trigger's name, the statements)
CASES = [
    ("receiver_feed_source_id_limit", "UPDATE receiver SET feed_source_id = '' WHERE id = 1"),
    ("furniture_model_library_model_id_limit", "UPDATE furniture_model SET library_model_id = '' WHERE id = 1"),
    *[(f"{t}_name_limit", f"UPDATE {t} SET name = '{v}' WHERE id = 1") for t, n in NAMES.items() for v in ("", "a" * (n + 1))],
    # The history of the configuration.
    ("author_author_type_words", "INSERT INTO author (author_type) VALUES ('robot')"),
    ("author_home_assistant_user_id_limit", "UPDATE author SET home_assistant_user_id = ''"),
    ("author_name_needs_user", "UPDATE author SET home_assistant_user_id = NULL"),
    ("author_engine_has_no_user", "UPDATE author SET author_type = 'engine'"),
    *[("config_act_act_type_limit", f"UPDATE config_act SET act_type = '{v}'") for v in ("", "a" * 61)],
    ("config_change_table_name_limit", CHANGE + "(1, '', '[1]', 'update')"),
    ("config_change_change_type_words", CHANGE + "(1, 'room', '[1]', 'insert')"),
    ("config_change_value_column_name_limit", VALUE + "(1, '', 1, 2)"),
    *[("config_change_value_states_a_change", VALUE + f"(1, 'name', {v}, {v})") for v in ("NULL", "'Hall'", "0.5")],
    # The house.
    ("room_outline_needs_floor", "UPDATE room SET floor_id = NULL, outline_source = 'drawn' WHERE id = 2"),
    ("room_outline_source_words", "UPDATE room SET outline_source = 'reconcile' WHERE id = 1"),
    ("floor_top_above_bottom", "UPDATE floor SET top_z_m = bottom_z_m WHERE id = 1"),
    ("room_z_needs_floor", "UPDATE room SET floor_id = NULL, top_z_m = 3 WHERE id = 2"),
    ("room_top_above_bottom", "UPDATE room SET bottom_z_m = 0.3, top_z_m = 0.3 WHERE id = 1"),
    ("room_corner_wall_color_form", "INSERT INTO room_corner (room_id, outline_position, x_m, y_m, wall_color) VALUES (1, 0, 0, 0, '#5B6B7A')"),
    ("room_corner_outline_position_limit", "INSERT INTO room_corner (room_id, outline_position, x_m, y_m) VALUES (1, -1, 0, 0)"),
    ("room_color_form", "UPDATE room SET color = 'red' WHERE id = 1"),
    ("floor_home_assistant_floor_id_limit", "UPDATE floor SET home_assistant_floor_id = '' WHERE id = 1"),
    ("room_home_assistant_area_id_limit", "UPDATE room SET home_assistant_area_id = '' WHERE id = 1"),
    ("room_enclosure_type_words", "UPDATE room SET enclosure_type = 'garage' WHERE id = 1"),
    ("room_espresense_room_id_limit", "UPDATE room SET espresense_room_id = '' WHERE id = 1"),
    # The floorplans.
    ("floorplan_placed_width_m_limit", "UPDATE floorplan SET placed_width_m = -1 WHERE id = 1"),
    ("floorplan_placed_depth_m_limit", "UPDATE floorplan SET placed_depth_m = 0 WHERE id = 1"),
    ("floorplan_confirmed_scale_is_measured", "UPDATE floorplan SET placement_is_provisional = 1, scale_confirmed = 1 WHERE id = 1"),
    ("floorplan_floorplan_type_words", "UPDATE floorplan SET floorplan_type = 'mower_map' WHERE id = 1"),
    ("floorplan_image_image_limit", "UPDATE floorplan_image SET image = x'' WHERE id = 1"),
    *[(f"floorplan_image_{side}_pixels_limit", f"UPDATE floorplan_image SET {side}_pixels = 0 WHERE id = 1") for side in ("width", "height")],
    ("floorplan_file_floorplan_type_words", "INSERT INTO floorplan_file (floorplan_id, floorplan_type) VALUES (1, 'scale_drawing')"),
    ("floorplan_known_length_has_two_points", REAL, MEASURE + "(1, 0, 0.5, 0.5, 0.5, 0.5, 1)"),
    ("floorplan_known_length_distance_m_limit", REAL, MEASURE + "(1, 0, 0.5, 0.5, 0.6, 0.5, 0)"),
    ("floorplan_known_length_needs_measured_place", REAL, MEASURE + "(1, 0, 0.5, 0.5, 0.6, 0.5, 1)", "UPDATE floorplan_known_length SET placement_is_provisional = 1"),
    *[("building_element_material_form", f"UPDATE building_element SET material = '{v}' WHERE id = 1") for v in ("", "Metal", "my brick wall", "_x", "a" * 25)],
    ("floorplan_file_room_file_room_name_limit", "INSERT INTO floorplan_file_room (floorplan_id, file_room_number, file_room_name) VALUES (2, 0, '')"),
    ("floorplan_file_room_file_room_number_limit", "INSERT INTO floorplan_file_room (floorplan_id, file_room_number) VALUES (2, 60)"),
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
    ("floorplan_ai_suggestion_wrong_reason_words", PROPOSAL + ", floorplan_ai_session_id, answer, wrong_reason" + SEEN + "'door', 1, 'wrong', 'ugly')"),
    ("floorplan_ai_suggestion_reason_needs_wrong", PROPOSAL + ", floorplan_ai_session_id, answer, wrong_reason" + SEEN + "'door', 1, 'right', 'wrong_place')"),
    ("floorplan_ai_suggestion_reference_fits_type", PROPOSAL + ", floorplan_ai_session_id, stairs_suggestion_id" + SEEN + "'door', 1, 1)"),
    ("floorplan_ai_suggestion_suggestion_type_words", PROPOSAL + ", floorplan_ai_session_id" + SEEN + "'sofa', 1)"),
    ("floorplan_ai_suggestion_answer_words", PROPOSAL + ", floorplan_ai_session_id, answer" + SEEN + "'door', 1, 'maybe')"),
    ("floorplan_ai_suggestion_place_complete", PROPOSAL + ", floorplan_ai_session_id, x_fraction" + SEEN + "'door', 1, 0.5)"),
    ("floorplan_ai_suggestion_without_session_is_wrong", PROPOSAL + "" + SEEN + "'door')"),
    ("floorplan_ai_suggestion_without_session_is_wrong", PROPOSAL + ", answer" + SEEN + "'door', 'right')"),
    ("floorplan_ai_suggestion_reference_fits_type", PROPOSAL + ", floorplan_ai_session_id" + SEEN + "'floor', 1)"),
    *[("floorplan_ai_suggestion_reference_fits_type", PROPOSAL + f", floorplan_ai_session_id, {link}" + SEEN + "'door', 1, 1)") for link in (
        "floor_id", "room_id", "entity_id", "furniture_piece_id")],
    *[("floorplan_ai_suggestion_proposal_fits_type", PROPOSAL + f", floorplan_ai_session_id{column}" + SEEN + f"'{kind}', 1{value})") for kind, column, value in (
        ("known_length", "", ""), ("light", "", ""), ("door", ", length_m", ", 2"), ("window", ", door_type", ", 'hinged'"), ("door", ", printed_room_name", ", 'Hall'"),
        ("door", ", railing_sides", ", 'both'"), ("door", ", light_fixture_type", ", 'pendant'"))],
    ("floorplan_ai_suggestion_placement_suggestion_type_words", "INSERT INTO floorplan_ai_suggestion_placement (floorplan_ai_suggestion_id, suggestion_type, placed_origin_x_m,"
     " placed_origin_y_m, placed_width_m, placed_depth_m, placed_rotation_degrees, placed_shear_degrees) VALUES (1, 'stairs', 0, 0, 1, 1, 0, 0)"),
    *[(f"floorplan_ai_suggestion_stairs_{name}", "INSERT INTO floorplan_ai_suggestion_stairs (floorplan_ai_suggestion_id, suggestion_type, width_m, depth_m, rotation_degrees,"
       f" stairs_shape, direction) VALUES (1, {values})") for name, values in (
        ("suggestion_type_words", "'light', 1, 3, 0, 'straight', 'up'"), ("width_m_limit", "'stairs', 0, 3, 0, 'straight', 'up'"),
        ("direction_words", "'stairs', 1, 3, 0, 'straight', 'left'"))],
    ("floorplan_ai_question_facts_fit_type", QUESTION + ") VALUES (1, 1, 1, 'printed_length')"),
    ("floorplan_ai_question_facts_fit_type", QUESTION + ") VALUES (1, 1, 1, 'same_corners')"),
    ("floorplan_ai_question_facts_fit_type", QUESTION + ", printed_text) VALUES (1, 1, 1, 'printed_length', '3m')"),
    ("floorplan_ai_question_answer_fits_type", QUESTION + ", printed_text, read_length_m, answer) VALUES (1, 1, 1, 'printed_length', '3m', 3, 'corners')"),
    ("floorplan_ai_question_answer_fits_type", QUESTION + ", other_floorplan_id, answer) VALUES (1, 1, 1, 'same_corners', 2, 'right')"),
    ("floorplan_ai_question_typed_length_needs_answer", QUESTION + ", printed_text, read_length_m, answer) VALUES (1, 1, 1, 'printed_length', '3m', 3, 'other_length')"),
    ("floorplan_ai_question_typed_length_needs_answer", QUESTION + ", printed_text, read_length_m, answer, typed_length_m) VALUES (1, 1, 1, 'printed_length', '3m', 3, 'right', 2)"),
    ("floorplan_ai_question_fit_needs_corners", QUESTION + ", other_floorplan_id, corners_did_not_fit) VALUES (1, 1, 1, 'same_corners', 2, 1)"),
    # The scenes and the presets of the flat view.
    *[("house_scene_light_off_has_no_state", f"UPDATE house_scene_light SET {facts}") for facts in ("turned_on = 0", "turned_on = 0, color_mode = NULL")],
    ("house_scene_light_color_complete", "UPDATE house_scene_light SET color_mode = 'hs', hue_degrees = 30"),
    ("house_scene_light_color_complete", "UPDATE house_scene_light SET color_mode = 'rgb', red = 1, green = 1"),
    *[("house_scene_light_color_fits_mode", f"UPDATE house_scene_light SET {facts}") for facts in (
        "color_mode = 'color_temp'", "color_temperature_kelvin = 3000", "color_mode = 'hs'", "color_mode = 'rgbw', red = 1, green = 1, blue = 1",
        "color_mode = 'rgb', red = 1, green = 1, blue = 1, white = 1")],
    ("house_scene_light_entity_domain_words", "UPDATE house_scene_light SET entity_id = 4, entity_domain = 'lock'"),
    ("house_scene_fan_entity_domain_words", "UPDATE house_scene_fan SET entity_id = 4, entity_domain = 'lock'"),
    ("house_scene_fan_off_has_no_state", "UPDATE house_scene_fan SET turned_on = 0"),
    ("viewer_saved_view_projection_words", "UPDATE viewer_saved_view SET projection = 'isometric'"),
    *[(f"viewer_saved_view_{column}_limit", f"UPDATE viewer_saved_view SET {column} = {value}") for column, value in (
        ("camera_target_z_m", 601), ("camera_tilt_degrees", -1), ("camera_tilt_degrees", 91), ("visible_length_m", 0), ("floor_gap_m", -1), ("floor_shift_m", 101))],
    ("viewer_recipe_color_color_position_limit", "INSERT INTO viewer_recipe_color (viewer_recipe_id, color_position, color) VALUES (1, 6, '#5b6b7a')"),
    ("viewer_recipe_color_color_form", "INSERT INTO viewer_recipe_color (viewer_recipe_id, color_position, color) VALUES (1, 0, 'red')"),
    # The building elements.
    ("building_element_door_inverted_needs_entity", "INSERT INTO building_element_door (building_element_id, state_entity_inverted) VALUES (2, 1)"),
    ("building_element_window_inverted_needs_entity", "INSERT INTO building_element_window (building_element_id, lock_id, state_entity_inverted) VALUES (3, 4, 1)"),
    ("building_element_window_has_an_entity", "INSERT INTO building_element_window (building_element_id) VALUES (3)"),
    ("building_element_window_building_element_type_words", "INSERT INTO building_element_window (building_element_id, building_element_type, lock_id) VALUES (2, 'door', 4)"),
    ("building_element_open_edge_building_element_type_words", "INSERT INTO building_element_open_edge (building_element_id, building_element_type, railing_type) VALUES (1, 'built_wall', 'glass')"),
    ("building_element_open_edge_railing_type_words", "INSERT INTO building_element_open_edge (building_element_id, railing_type) VALUES (1, 'wood')"),
    ("building_element_open_edge_is_empty", "UPDATE building_element SET building_element_type = 'open_edge', material = 'brick' WHERE id = 1"),
    ("building_element_open_edge_is_empty", "UPDATE building_element SET building_element_type = 'open_edge', attenuation_db = 3 WHERE id = 1"),
    *[("building_element_attenuation_db_limit", f"UPDATE building_element SET attenuation_db = {v} WHERE id = 1") for v in (-1, 31)],
    ("building_element_creation_method_words", "UPDATE building_element SET creation_method = 'by_hand' WHERE id = 1"),
    *[("building_element_provisional_needs_z", f"UPDATE building_element SET {end}_z_is_provisional = 1 WHERE id = 1") for end in ("bottom", "top")],
    ("building_element_point_opening_has_two_ends", "INSERT INTO building_element_point (building_element_id, building_element_type, line_position, x_m, y_m) VALUES (2, 'door', 2, 0, 0)"),
    ("building_element_point_opening_has_two_ends", "INSERT INTO building_element_point (building_element_id, building_element_type, line_position, x_m, y_m) VALUES (1, 'built_wall', 2, 0, 0)",
     "UPDATE building_element SET building_element_type = 'door', top_z_m = 2.1 WHERE id = 1"),
    ("building_element_door_shown_state_words", "INSERT INTO building_element_door (building_element_id, shown_state) VALUES (2, 'shut')"),
    ("building_element_window_has_bottom", "UPDATE building_element SET bottom_z_m = NULL WHERE id = 3"),
    ("building_element_bottom_needs_wall_or_window", "UPDATE building_element SET bottom_z_m = 0.9 WHERE id = 2"),
    *[("building_element_opening_has_top", f"UPDATE building_element SET top_z_m = NULL WHERE id = {number}") for number in (2, 3)],
    ("building_element_open_edge_has_no_top", "UPDATE building_element SET building_element_type = 'open_edge', top_z_m = 1 WHERE id = 1"),
    ("building_element_top_above_bottom", "UPDATE building_element SET bottom_z_m = 2, top_z_m = 2 WHERE id = 3"),
    *[("building_element_building_element_type_words", f"UPDATE building_element SET building_element_type = '{v}' WHERE id = 1") for v in ("opening", "wall")],
    ("building_element_door_door_type_words", "INSERT INTO building_element_door (building_element_id, door_type) VALUES (2, 'trapdoor')"),
    ("building_element_door_building_element_type_words", "INSERT INTO building_element_door (building_element_id, building_element_type) VALUES (1, 'wall')"),
    # The devices and their identifiers.
    ("device_device_type_form", "UPDATE device SET device_type = 'Phone' WHERE id = 2"),
    *[("device_of_a_person_can_move", f"UPDATE device SET person_id = 1, {mark} = 1 WHERE id = 2") for mark in ("stationary", "guest_tag")],
    ("device_with_a_place_has_no_expected_room", "UPDATE device SET placed_floor_id = 1, placed_x_m = 1, placed_y_m = 1, placed_z_m = 1, expected_room_id = 1 WHERE id = 2"),
    *[("device_place_complete", f"UPDATE device SET {place} WHERE id = 2") for place in ("placed_x_m = 1", "placed_floor_id = 1, placed_x_m = 1, placed_y_m = 1")],
    ("device_provisional_needs_place", "UPDATE device SET placed_z_is_provisional = 1 WHERE id = 2"),
    ("device_followed_is_not_ignored", "UPDATE device SET followed = 1, ignored = 1 WHERE id = 2"),
    ("device_merged_into_another_one", "UPDATE device SET merged_into = 2 WHERE id = 2"),
    *[("device_merged_holds_no_choice", f"UPDATE device SET {fact}, merged_into = 1 WHERE id = 2") for fact in (
        "name = 'Keys'", "followed = 1", "ignored = 1", "stationary = 1", "guest_tag = 1", "switches_room_lights = 0", "alone_in_beacon_report = 1",
        "rssi_at_1m_dbm = -59", "expected_room_id = 1", "person_id = 1", "last_room_cleared_ms = 1", "phone_key_notice_dismissed = 1",
        "placed_floor_id = 1, placed_x_m = 1, placed_y_m = 1, placed_z_m = 1")],
    *[("device_rssi_at_1m_dbm_limit", f"UPDATE device SET rssi_at_1m_dbm = {v} WHERE id = 2") for v in (-101, -19)],
    ("identifier_address_has_a_key", "INSERT INTO identifier_address (first_heard_ms, last_heard_ms) VALUES (1, 1)"),
    ("identifier_address_proof_complete", "UPDATE identifier_address SET device_id = 1, device_proven_ms = 1 WHERE id = 1"),
    ("identifier_address_proof_complete", "UPDATE identifier_address SET device_proven_ms = 1 WHERE id = 1"),
    ("identifier_address_public_proof_has_time", "UPDATE identifier_address SET device_id = 1, device_proof = 'public', device_proven_ms = 1 WHERE id = 1"),
    ("identifier_address_guess_near_owner_is_findmy", "INSERT INTO identifier_address_guess (identifier_address_id, device_id, guess_rule, confirmed_by_person, tag_near_owner) VALUES (1, 1, 'address_rotation', 0, 1)"),
    ("identifier_address_guess_needs_no_proof", "UPDATE identifier_address SET device_id = 1, device_proof = 'person', device_proven_ms = 1 WHERE id = 1",
     "INSERT INTO identifier_address_guess (identifier_address_id, device_id, guess_rule, confirmed_by_person, tag_near_owner) VALUES (1, 2, 'findmy', 0, NULL)"),
    ("identifier_address_payload_uuid_has_no_data", "INSERT INTO identifier_address_payload (identifier_address_id, payload_type, company_number_or_uuid, payload_data) VALUES (1, 'service_uuid', 'feed', x'01')"),
    ("identifier_address_payload_uuid_has_no_data", "INSERT INTO identifier_address_payload (identifier_address_id, payload_type, company_number_or_uuid, payload_data) VALUES (1, 'manufacturer', '76', NULL)"),
    ("identifier_ibeacon_proof_complete", "UPDATE identifier_ibeacon SET shared_since_ms = 1 WHERE id = 1"),
    ("identifier_ibeacon_shared_reason_words", "UPDATE identifier_ibeacon SET shared_since_ms = 1, shared_reason = 'two places' WHERE id = 1"),
    ("identifier_ibeacon_keeps_proof", "UPDATE identifier_ibeacon SET shared_since_ms = 1, shared_reason = 'in_use_at_one_time' WHERE id = 1",
     "UPDATE identifier_ibeacon SET shared_since_ms = NULL, shared_reason = NULL WHERE id = 1"),
    ("identifier_address_advertised_name_limit", f"UPDATE identifier_address SET advertised_name = '{'a' * 249}' WHERE id = 1"),
    ("identifier_ibeacon_device_insert_needs_proof", "INSERT INTO identifier_ibeacon_device (identifier_ibeacon_id, device_id) VALUES (1, 2)"),
    ("identifier_phone_key_creation_method_words", KEY + "creation_method) VALUES ('" + "0" * 32 + "', 1, 'Phone', 'post')"),
    ("identifier_phone_key_tie_needs_device", KEY + "home_assistant_device_tied_ms) VALUES ('" + "0" * 32 + "', 1, 'Phone', 1)"),
    # The receivers, and the places and the levels.
    *[(f"{table}_placed_z_m_limit", f"UPDATE {table} SET placed_z_m = {v}, {others} WHERE id = 1") for table, others in (
        ("receiver", "placed_floor_id = 1, placed_x_m = 1, placed_y_m = 1"), ("device", "placed_floor_id = 1, placed_x_m = 1, placed_y_m = 1"), ("entity", "placed_floor_id = 1, placed_x_m = 1, placed_y_m = 1"),
        ("furniture_piece", "placed_x_m = 1")) for v in (-101, 601)],
    ("calibration_point_z_m_limit", "UPDATE calibration_point SET floor_id = 1, z_m = 601 WHERE id = 1"),
    *[("calibration_point_z_needs_floor", f"UPDATE calibration_point SET {fact} WHERE id = 1") for fact in ("z_m = 1", "floor_id = 1")],
    ("calibration_point_provisional_needs_z", "UPDATE calibration_point SET z_is_provisional = 1 WHERE id = 1"),
    *[("receiver_provisional_needs_place", f"UPDATE receiver SET {mark} = 1 WHERE id = 1") for mark in ("placed_x_y_is_provisional", "placed_z_is_provisional")],
    ("entity_provisional_needs_place", "UPDATE entity SET placed_z_is_provisional = 1 WHERE id = 2"),
    ("subzone_top_above_bottom", "UPDATE subzone SET bottom_z_m = 1.2, top_z_m = 1.1 WHERE id = 1"),
    *[("receiver_rssi_offset_db_limit", f"UPDATE receiver SET rssi_offset_db = {v} WHERE id = 1") for v in (-21, 21)],
    *[("receiver_weakest_accepted_rssi_dbm_limit", f"UPDATE receiver SET weakest_accepted_rssi_dbm = {v} WHERE id = 1") for v in (-111, -29)],
    ("receiver_place_complete", "UPDATE receiver SET placed_x_m = 1 WHERE id = 1"),
    ("receiver_place_complete", "UPDATE receiver SET placed_floor_id = 1, placed_x_m = 1, placed_y_m = 1 WHERE id = 1"),
    ("receiver_disabled_complete", "UPDATE receiver SET disabled_reason = 'lost' WHERE id = 1"),
    ("receiver_disabled_complete", "UPDATE receiver SET disabled_since_ms = 1 WHERE id = 1"),
    ("receiver_enabled_has_no_notice", "UPDATE receiver SET disabled_notice_dismissed = 1 WHERE id = 1"),
    # The entities.
    *[(f"entity_{size}_limit", f"UPDATE entity SET {size} = 0 WHERE id = 2") for size in ("width_m", "depth_m")],
    ("entity_home_assistant_entity_id_form", "INSERT INTO entity (home_assistant_entity_id) VALUES ('light')"),
    ("entity_place_complete", "UPDATE entity SET placed_floor_id = 1, placed_x_m = 1, placed_y_m = 1 WHERE id = 2"),
    ("entity_place_complete", "UPDATE entity SET placed_x_m = 1, placed_y_m = 1 WHERE id = 2"),
    ("entity_place_complete", "UPDATE entity SET placed_floor_id = 1 WHERE id = 2"),
    *[("entity_light_facts_need_light", f"UPDATE entity SET {column} = '{word}' WHERE id = 1") for column, word in (
        ("light_control_type", "wled"), ("light_fixture_type", "pendant"))],
    ("entity_opener_domain", "UPDATE entity SET opens_a_door = 1 WHERE id = 1"),
    ("entity_media_player_entity_domain_words", PLAYER + ", entity_domain, room_chosen) VALUES (2, 'light', 1)"),
    ("entity_media_player_room_complete", PLAYER + ", room_chosen, room_id) VALUES (1, 1, 1)"),
    ("entity_media_player_room_complete", PLAYER + ", room_chosen, list_position) VALUES (1, 1, 0)"),
    ("entity_media_player_room_is_chosen", PLAYER + ", room_id, list_position, volume_limit_fraction) VALUES (1, 1, 0, 0.5)"),
    ("entity_media_player_volume_limit_fraction_limit", PLAYER + ", volume_limit_fraction) VALUES (1, 0.05)"),
    ("entity_media_player_states_something", PLAYER + ") VALUES (1)"),
    ("entity_leak_sensor_needs_binary_sensor", "UPDATE entity SET leak_sensor_listing = 'excluded' WHERE id = 2"),
    ("entity_always_on_power_needs_sensor", "UPDATE entity SET always_on_power = 1 WHERE id = 2"),
    ("entity_vacation_evening_light_domain", "UPDATE entity SET vacation_evening_light = 1 WHERE id = 4"),
    # The lights that PadSpan switches.
    ("light_room_rule_off_delay_s_limit", "UPDATE light_room_rule SET off_delay_s = 29"),
    ("light_room_rule_turns_on_when_words", "UPDATE light_room_rule SET turns_on_when = 'never'"),
    ("light_room_rule_illuminance_complete", "UPDATE light_room_rule SET turns_on_when = 'below_illuminance_limit'"),
    ("light_room_rule_illuminance_complete", "UPDATE light_room_rule SET turns_on_when = 'below_illuminance_limit', light_sensor_id = 2"),
    ("light_room_rule_illuminance_complete", "UPDATE light_room_rule SET light_sensor_id = 2, illuminance_limit_lux = 5"),
    ("light_room_rule_quiet_hours_complete", "UPDATE light_room_rule SET quiet_hours_end_minute_of_day = 5"),
    ("light_room_rule_entity_entity_domain_words", "INSERT INTO light_room_rule_entity (room_id, entity_id, entity_domain) VALUES (1, 4, 'lock')"),
    ("light_group_wall_control_domain_words", GROUP + "wall_control_id = 4, wall_control_domain = 'lock'"),
    ("light_group_wall_control_complete", GROUP + "wall_control_id = 2"),
    ("light_group_wall_control_off_needs_entity", GROUP + "off_action = 'wall_control_off'"),
    ("light_day_curve_brightness_in_order", CURVE + "night_brightness_fraction = 0.5, day_brightness_fraction = 0.4"),
    ("light_day_curve_color_in_order", CURVE + "sunrise_sunset_color_temperature_kelvin = 5000, midday_color_temperature_kelvin = 4000"),
    *[(f"light_group_{column}_limit", GROUP + f"{column} = {value}") for column, value in (
        ("hand_change_ends_after_s", 86401),
        ("night_light_start_minute_of_day", 1440), ("night_light_end_minute_of_day", -1))],
    ("light_group_night_light_complete", GROUP + "night_light_start_minute_of_day = 5"),
    ("light_day_curve_end_sun_event_words", "INSERT INTO light_day_curve_end (light_day_curve_id, sun_event, offset_s) VALUES (1, 'noon', 5)"),
    ("light_day_curve_end_offset_s_limit", "INSERT INTO light_day_curve_end (light_day_curve_id, sun_event, offset_s) VALUES (1, 'sunset', 10801)"),
    *[("light_day_curve_end_fixed_time_stands_alone", f"INSERT INTO light_day_curve_end (light_day_curve_id, sun_event, fixed_minute_of_day, {column}) VALUES (1, 'sunset', 420, 5)") for column in (
        "offset_s", "earliest_minute_of_day", "latest_minute_of_day")],
    ("light_day_curve_end_states_something", "INSERT INTO light_day_curve_end (light_day_curve_id, sun_event) VALUES (1, 'sunset')"),
    ("light_day_curve_end_limits_in_order",
     "INSERT INTO light_day_curve_end (light_day_curve_id, sun_event, earliest_minute_of_day, latest_minute_of_day) VALUES (1, 'sunrise', 500, 400)"),
    ("light_group_member_entity_domain_words", GROUP_MEMBER + ", entity_domain) VALUES (1, 4, 'bulb', 'lock')"),
    ("light_group_member_wall_control_needs_role", GROUP_MEMBER + ", wall_control_id) VALUES (1, 2, 'bulb', 2)"),
    *[(f"light_group_{timer}_{column}_limit", f"INSERT INTO light_group_{timer} (light_group_id, {column}) VALUES (1, {v})") for timer, column, v in (
        ("wake_up", "fade_s", 5401), ("wake_up", "color_temperature_kelvin", 1499), ("wake_up", "light_stays_s", 0), ("wake_up", "brightness_fraction", 0),
        ("bedtime", "fade_s", 7201))],
    *[(f"light_group_{timer}_weekday_weekday_limit", f"INSERT INTO light_group_{timer} (light_group_id) VALUES (1)",
       f"INSERT INTO light_group_{timer}_weekday (light_group_id, weekday, minute_of_day) VALUES (1, 7, 400)") for timer in ("wake_up", "bedtime")],
    ("light_wled_controlled_by_words", "UPDATE light_wled SET controlled_by = 'home_assistant'"),
    ("light_wled_controlled_by_fits_group", "UPDATE light_wled SET controlled_by = NULL"),
    ("light_wled_controlled_by_fits_group", "UPDATE light_wled SET light_wled_group_id = 1"),
    ("light_wled_kept_sync_needs_change", "UPDATE light_wled SET keeps_stored_sync = 1"),
    ("light_wled_leader_needs_group", "UPDATE light_wled SET leads_group = 1"),
    ("light_wled_mac_address_form", "UPDATE light_wled SET mac_address = '5a:5a:5a:00:00:21'"),
    ("light_wled_group_sync_group_limit", "UPDATE light_wled_group SET sync_group = 9"),
    # The entities that a setting references.
    ("entity_house_job_house_job_words", "INSERT INTO entity_house_job (house_job, entity_id, entity_domain) VALUES ('siren', 2, 'light')"),
    *[("entity_house_job_domain_fits_job", f"INSERT INTO entity_house_job (house_job, entity_id, entity_domain) VALUES ('{job}', 2, 'light')") for job in (
        "rain_sensor", "weather", "weather_warning", "spoken_message_voice", "picture_reader", "second_picture_reader")],
    ("entity_media_source_states_something", "INSERT INTO entity_media_source (entity_id, source_name) VALUES (1, 'Radio')"),
    # The calibration.
    ("calibration_point_standstill_needs_outing", POINT + "robovac_standstill_id) VALUES (1, 1, 1, 'robovac', 1)"),
    ("calibration_point_automatic_needs_sender", "INSERT INTO calibration_point (x_m, y_m, measured_ms, creation_method) VALUES (1, 1, 1, 'automatic')"),
    ("calibration_point_outing_needs_robovac", POINT + "robovac_outing_id) VALUES (1, 1, 1, 'spot', 1)"),
    *[(f"calibration_radio_model_{column}_limit", f"UPDATE calibration_radio_model SET {column} = 9") for column in ("test_correct_count", "test_previous_correct_count")],
    ("calibration_accuracy_test_before_walk_complete", "INSERT INTO calibration_accuracy_test (id, tested_ms, before_walk_test_spot_count) VALUES (1, 1, 5)"),
    ("calibration_radio_model_weights_complete", "UPDATE calibration_radio_model SET radio_fit_weight = 0.5"),
    ("calibration_radio_model_floor_test_complete", "UPDATE calibration_radio_model SET floor_test_outcome = NULL"),
    ("calibration_radio_model_better_floor_needs_weights", "UPDATE calibration_radio_model SET floor_test_outcome = 'better'"),
    ("calibration_radio_model_floor_test_learned_correct_count_limit", "UPDATE calibration_radio_model SET floor_test_learned_correct_count = 10"),
    ("calibration_radio_model_input_digest_form", "UPDATE calibration_radio_model SET input_digest = 'x'"),
    ("calibration_accuracy_test_point_test_method_words", "INSERT INTO calibration_accuracy_test (id, tested_ms) VALUES (1, 1)",
     "INSERT INTO calibration_accuracy_test_point (calibration_point_id, test_method) VALUES (1, 'guess')"),
    ("calibration_radio_receiver_line_visit_count_limit", "INSERT INTO calibration_radio_receiver_line (receiver_id, calibration_radio_model_id, rssi_at_1m_dbm, slope_db_per_decade, visit_count, r_squared) VALUES (1, 1, -60, 20, -1, NULL)"),
    # The history and the captures.
    ("history_device_location_place_complete", "INSERT INTO history_device_location (device_id, solved_ms, x_m, y_m) VALUES (1, 1, 5, 5)"),
    ("history_device_location_before_offset_complete", "INSERT INTO history_device_location (device_id, solved_ms, room_id, before_room_offset_x_m) VALUES (1, 1, 1, 5)"),
    ("history_device_location_strongest_receiver_complete", "INSERT INTO history_device_location (device_id, solved_ms, room_id, strongest_receiver_id) VALUES (1, 1, 1, 1)"),
    ("history_device_location_has_an_answer", "INSERT INTO history_device_location (device_id, solved_ms) VALUES (1, 1)"),
    ("history_device_location_solve_method_words", "INSERT INTO history_device_location (device_id, solved_ms, room_id, solve_method) VALUES (1, 1, 1, 'guess')"),
    ("history_room_span_ends_after_its_start", "INSERT INTO history_room_span (device_id, start_ms, end_ms, start_reason) VALUES (1, 9, 8, 'arrival')"),
    ("history_heard_span_ends_after_its_start", "INSERT INTO history_heard_span (identifier_address_id, start_ms, end_ms, strongest_rssi_dbm) VALUES (1, 9, 8, -70)"),
    ("capture_session_end_has_reason", "UPDATE capture_session SET end_ms = start_ms WHERE id = 1"),
    ("capture_session_ends_after_its_start", "UPDATE capture_session SET end_ms = 1, end_reason = 'person' WHERE id = 1"),
    ("capture_session_discarded_device_record_count_limit", "UPDATE capture_session SET discarded_device_record_count = -1 WHERE id = 1"),
    ("capture_device_address_ends_after_its_start", "INSERT INTO capture_device_address (capture_device_id, address_or_espresense_id, start_ms, end_ms) VALUES (1, 'x', 2, 1)"),
    ("capture_device_location_place_complete", SOLVE + ", x_m, y_m) VALUES (1, 1, 1, 1)"),
    ("capture_statement_place_complete", "UPDATE capture_statement SET x_m = 1, y_m = 1 WHERE id = 1"),
    ("capture_statement_provisional_needs_z", "UPDATE capture_statement SET z_is_provisional = 1 WHERE id = 1"),
    ("capture_statement_ends_after_its_start", "UPDATE capture_statement SET end_ms = 1 WHERE id = 1"),
    # The scores, the learning.
    ("accuracy_daily_statistic_counts", "UPDATE accuracy_daily_statistic SET correct_room_count = 5"),
    # The guests and the automations.
    ("guest_stay_end_has_reason", STAY + "(2, 'x', 1, 2, NULL)"),
    ("guest_stay_running_has_device", STAY + "(NULL, 'x', 1, NULL, NULL)"),
    ("guest_stay_ends_after_its_start", STAY + "(2, 'x', 3, 2, 'person')"),
    ("guest_stay_room_ends_after_its_start", GUEST_ROOM + "9, 8, 'arrival')"),
    ("guest_stay_room_start_reason_words", GUEST_ROOM + "8, 9, 'visit')"),
    *[(f"guest_stay_earlier_total_{count}_count_limit", f"INSERT INTO guest_stay_earlier_total (guest_stay_id, first_arrival_ms, last_departure_ms, return_count, departure_count, notification_count) VALUES (1, NULL, NULL, {values})") for count, values in (
        ("return", "-1, 0, 0"), ("departure", "0, -1, 0"), ("notification", "0, 0, -1"))],
    ("guest_stay_earlier_total_room_duration_ms_limit", "INSERT INTO guest_stay_earlier_total (guest_stay_id, first_arrival_ms, last_departure_ms, return_count, departure_count, notification_count) VALUES (1, NULL, NULL, 0, 0, 0)", "INSERT INTO guest_stay_earlier_total_room (guest_stay_id, room_id, duration_ms) VALUES (1, 1, 0)"),
    ("guest_stay_plan_ends_after_its_start", "UPDATE guest_stay SET planned_end_ms = start_ms WHERE id = 1"),
    ("guest_stay_quiet_hours_complete", "UPDATE guest_stay SET quiet_hours_start_minute_of_day = 5"),
    ("presence_automation_scene_turns_on_alone", RULE + "(1, 'arrival', 'turn_off', 3, 'scene')"),
    ("presence_automation_entity_domain_words", RULE + "(1, 'arrival', 'turn_on', 4, 'lock')"),
    ("presence_automation_entity_domain_words", "UPDATE presence_automation SET entity_id = 4, entity_domain = 'lock' WHERE id = 1"),
    ("presence_automation_scene_turns_on_alone", "UPDATE presence_automation SET entity_id = 3, entity_domain = 'scene' WHERE id = 1",
     "UPDATE presence_automation SET entity_action = 'turn_off' WHERE id = 1"),
    ("guest_stay_notification_notification_type_words", GUEST_ROOM + "1, 2, 'arrival')", "INSERT INTO guest_stay_notification (guest_stay_room_id, notification_type) VALUES (1, 'stay_end')"),
    ("entity_keeps_its_domain", "UPDATE entity SET home_assistant_entity_id = 'lock.other' WHERE id = 2"),
    ("entity_keeps_its_domain", "UPDATE entity SET home_assistant_entity_id = 'sensor.made_up' WHERE id = 5"),
    # The ingest rules.
    ("identifier_ingest_rule_matched_value_form", "INSERT INTO identifier_ingest_rule (list_position, matched_property, matched_value, discard_reason) VALUES (0, 'name', 'A ', 'x')"),
    # The upgrade and the relay wizard.
    ("upgrade_note_note_type_form", "INSERT INTO upgrade_note (store_file_name, note_number, record_type, note_type) VALUES ('padspan_ha.made_up', 0, 'room_outline', 'Two rooms.')"),
    ("relay_build_build_type_words", BUILD + ") VALUES (1, 2, 'Gate', 'gate')"),
    ("relay_build_part_part_type_words", BUILD + ") VALUES (1, 2, 'Gate', 'momentary_opener')", "INSERT INTO relay_build_part (relay_build_id, part_type, home_assistant_id) VALUES (1, 'relay', 'a')"),
    # The 3D house and the client.
    ("furniture_piece_stair_goes_to_another_floor", "UPDATE furniture_piece SET stair_to_floor_id = 1 WHERE id = 1"),
    *[(f"viewer_recipe_{size}_limit", RECIPE + f", device_id) VALUES ('x', {', '.join('0' if size == s else '1' for s in ('width_m', 'depth_m', 'height_m'))}, 1)")
      for size in ("width_m", "depth_m", "height_m")],
    *[(f"furniture_model_{size}_limit", f"UPDATE furniture_model SET {size} = 0 WHERE id = 1") for size in ("width_m", "depth_m", "height_m")],
    ("furniture_model_file_file_path_limit", "UPDATE furniture_model_file SET file_path = ''"),
    ("furniture_model_file_file_type_words", "UPDATE furniture_model_file SET file_type = 'licence'"),
    ("furniture_model_file_file_sha256_form", "UPDATE furniture_model_file SET file_sha256 = 'x'"),
    ("viewer_recipe_shared_library_submission_id_limit", RECIPE + ", device_id, shared_library_submission_id) VALUES ('x', 1, 1, 1, 1, '')"),
    ("viewer_recipe_height_or_stairs", "INSERT INTO viewer_recipe (recipe_type, width_m, depth_m, furniture_piece_id) VALUES ('sofa', 1, 1, 1)"),
    ("viewer_recipe_height_or_stairs", "INSERT INTO viewer_recipe (recipe_type, width_m, depth_m, device_id) VALUES ('stairs', 1, 1, 1)"),
    ("viewer_recipe_provisional_needs_height", "INSERT INTO viewer_recipe (recipe_type, width_m, depth_m, furniture_piece_id, height_is_provisional) VALUES ('stairs', 1, 1, 1, 1)"),
    ("viewer_recipe_file_piece_complete", RECIPE + ", furniture_piece_id, file_piece_number) VALUES ('x', 1, 1, 1, 1, 1)"),
    ("viewer_recipe_has_one_owner", RECIPE + ") VALUES ('x', 1, 1, 1)"),
    ("viewer_recipe_has_one_owner", RECIPE + ", device_id, receiver_id) VALUES ('x', 1, 1, 1, 1, 1)"),
    ("viewer_director_subject_references_one_thing", "INSERT INTO viewer_director_subject (list_position, person_id, device_id) VALUES (0, 1, 1)"),
    ("viewer_director_subject_trigger_event_words", "INSERT INTO viewer_director_subject (list_position, person_id, trigger_event) VALUES (0, 1, 'departure')"),
    *[("client_tip_tip_id_form", f"INSERT INTO client_tip (tip_id, dismissed) VALUES ('{v}', 1)") for v in ("", "Guest tags")],
    ("client_tip_states_something", "INSERT INTO client_tip (tip_id) VALUES ('guest_tags')"),
    ("client_tip_shown_complete", "INSERT INTO client_tip (tip_id, first_shown_ms) VALUES ('guest_tags', 5)"),
    ("client_tip_shown_complete", "INSERT INTO client_tip (tip_id, first_shown_ms, last_shown_ms) VALUES ('guest_tags', 5, 4)"),
    *[("setting_setting_key_form", f"INSERT INTO setting (setting_key, value) VALUES ('{key}', 1)") for key in ("", "Quiet", "quiet mode", "1st", "a" * 81)],
    *[("setting_value_is_one_value", f"INSERT INTO setting (setting_key, value) VALUES ('quiet_mode', {value})") for value in ("x'00'", "printf('%1001d', 1)")],
    ("calibration_point_walk_needs_room", "INSERT INTO calibration_point (x_m, y_m, measured_ms, creation_method) VALUES (1, 1, 1, 'room_walk')"),
    # The robovacs.
    ("robovac_enabled_program_has_no_disabled_reason", "UPDATE robovac SET beacon_program_enabled = 1, beacon_program_disabled_reason = 'first_pause' WHERE id = 1"),
    ("robovac_map_backup_complete", "UPDATE robovac_map SET maker_backup_id = 'x' WHERE id = 1"),
    ("robovac_map_placement_lined_up_by_words", LINE_UP + ") VALUES (1, 1, 0, 0, 0, 0, 'guess', 5)"),
    ("robovac_map_placement_fit_complete", LINE_UP + ", fit_fraction) VALUES (1, 1, 0, 0, 0, 0, 'automatic', 5, 0.9)"),
    ("robovac_map_floorplan_has_type", "UPDATE robovac_map SET floorplan_id = 1 WHERE id = 1"),
    ("robovac_map_floorplan_type_words", "UPDATE robovac_map SET floorplan_id = 1, floorplan_type = 'scale_drawing' WHERE id = 1"),
    ("robovac_preset_room_references_one_thing", "INSERT INTO robovac_preset_room (robovac_preset_id, robovac_id, list_position) VALUES (1, 1, 0)"),
    ("robovac_preset_room_references_one_thing", "INSERT INTO robovac_preset_room (robovac_preset_id, robovac_id, list_position, room_id, robovac_segment_id) VALUES (1, 1, 0, 1, 1)"),
    ("robovac_outing_outing_type_words", OUTING + ", outing_type) VALUES (1, 5, 6, 'idle', 'padspan', 'job')"),
    ("robovac_calibration_points_influence_words", "UPDATE robovac SET calibration_points_influence = 'heavy' WHERE id = 1"),
    ("robovac_outing_calibration_points_influence_words", OUTING + ", calibration_points_influence) VALUES (1, 5, 6, 'idle', 'padspan', 'off')"),
    ("robovac_outing_end_has_reason", OUTING + ") VALUES (1, 5, 6, NULL, 'padspan')"),
    ("robovac_outing_ends_after_its_start", OUTING + ") VALUES (1, 5, 4, 'idle', 'padspan')"),
    ("robovac_outing_failure_has_code", OUTING + ") VALUES (1, 5, 6, 'failed', 'padspan')"),
    ("robovac_outing_failure_has_code", OUTING + ", failure_code) VALUES (1, 5, NULL, NULL, 'padspan', 'unreachable')"),
    ("robovac_outing_tag_end_needs_fall", OUTING + ") VALUES (1, 5, 6, 'tag_fell_off', 'padspan')"),
    ("robovac_outing_run_has_targets", OUTING + ", outing_type) VALUES (1, 5, 6, 'finished', 'padspan', 'target')"),
    ("robovac_outing_run_has_targets", OUTING + ", outing_type, target_count, unreached_target_count) VALUES (1, 5, 6, 'docked', 'padspan', 'full', 3, 0)"),
    ("robovac_outing_run_has_targets", OUTING + ", target_count, unreached_target_count) VALUES (1, 5, 6, 'docked', 'padspan', 3, 0)"),
    ("robovac_outing_unreached_target_count_limit", OUTING + ", outing_type, target_count, unreached_target_count) VALUES (1, 5, 6, 'finished', 'padspan', 'target', 3, 4)"),
    ("robovac_outing_pause_needs_running_outing", OUTING + ", pause_ordered_ms) VALUES (1, 5, 6, 'idle', 'padspan', 5)"),
    ("robovac_in_use_can_be_reached", "UPDATE robovac SET network_address = NULL WHERE id = 1"),
    ("robovac_network_address_form", "UPDATE robovac SET network_address = 'user@robovac' WHERE id = 1"),
    ("robovac_entity_domain_words", "UPDATE robovac SET entity_domain = 'light' WHERE id = 1"),
    ("robovac_outing_line_up_check_words", OUTING + ", line_up_check) VALUES (1, 5, 6, 'idle', 'padspan', 'ok')"),
    ("robovac_standstill_place_needs_map", STILL + ", map_x_m, map_y_m) VALUES (1, 1, 'still', 1, 1)"),
    ("robovac_error_stop_outcome_words", "INSERT INTO robovac_error_stop (robovac_id, stopped_ms, outcome) VALUES (1, 5, 'going')"),
    ("robovac_wifi_level_access_point_bssid_form",
     "INSERT INTO robovac_wifi_level (robovac_id, measured_ms, connection_state, robovac_standstill_id, access_point_bssid) VALUES (1, 1, 'connected', 1, '5a:5a:5a:00:00:0f')"),
    ("robovac_wifi_level_has_one_place", WIFI + "NULL, NULL, NULL, NULL)"),
    ("robovac_wifi_level_has_one_place", WIFI + "1, 1, 2, 2)"),
    ("robovac_wifi_level_place_complete", WIFI + "NULL, NULL, 2, 2)"),
    ("accuracy_finding_answer_references_its_receiver", ANSWER + ") VALUES (1, 'ignore', 'receiver_silent')"),
    ("accuracy_finding_answer_references_its_point", ANSWER + ") VALUES (1, 'right', 'point_contradicted')"),
    ("accuracy_finding_answer_references_its_point", ANSWER + ", calibration_point_id) VALUES (1, 'right', 'point_contradicted', 1)"),
    ("accuracy_finding_answer_references_its_door", ANSWER + ") VALUES (1, 'ignore', 'unused_door')"),
    ("accuracy_finding_answer_references_its_rooms", ANSWER + ", room_id) VALUES (1, 'ignore', 'open_edge', 1)"),
    ("accuracy_finding_answer_references_its_rooms", ANSWER + ") VALUES (1, 'ignore', 'points_in_other_room')"),
    ("accuracy_finding_answer_has_its_place", ANSWER + ", x_m, y_m) VALUES (1, 'ignore', 'floor_past_room', 1, 1)"),
    ("accuracy_finding_answer_has_its_place", ANSWER + ", room_id, other_room_id) VALUES (1, 'built_wall', 'doorway', 1, 2)"),
    *[("accuracy_finding_answer_fits_the_question", ANSWER + f", receiver_id) VALUES (1, '{answer}', '{finding}', 1)") for answer, finding in (
        ("built_wall", "receiver_weak"), ("right", "receiver_weak"), ("built_wall", "receiver_misplaced"))],
    ("robovac_standstill_place_complete", STILL + ", robovac_map_id, map_x_m) VALUES (1, 1, 'still', 1, 1)"),
    ("robovac_standstill_times_in_order", STILL + ", start_ms, end_ms) VALUES (1, 1, 'still', 4, 3)"),
    ("robovac_standstill_place_choice_needs_pause", STILL + ", place_choice_reason) VALUES (1, 1, 'still', 'probe')"),
    ("robovac_standstill_check_needs_no_outing", STILL + ", line_up_check) VALUES (1, 1, 'still', 'fits')"),
    ("robovac_standstill_alarm_and_dock", STILL + ", tag_fell_off_alarm) VALUES (1, 1, 'still', 0)"),
    ("robovac_standstill_no_outing_only_at_dock", STILL + ") VALUES (1, NULL, 'still')"),
    ("robovac_room_offset_offset_and_status", OFFSET + ", unlimited_offset_m, cell_disagreement_m) VALUES (1, 1, 1, 1, 1, 0.5, 'ready', 1, 1)"),
    ("robovac_room_offset_unlimited_offset_and_status", OFFSET + ", unlimited_offset_m) VALUES (1, 1, 1, 1, 1, 0.5, 'close', 1)"),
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


def test_a_comment_names_no_value_that_its_column_refuses() -> None:
    text = SCHEMA.read_text(encoding="utf-8")
    values: dict[str, set[str]] = {}
    for column, words in re.findall(r"\b(\w+) IN \(('.*?)\)", text, re.S):
        values.setdefault(column, set()).update(re.findall(r"'([^']+)'", words))
    # A value beside the name of its column, in any comment.
    said = re.findall(r"`(?:\w+\.)?(\w+)`(?: has the word| with the word| is)? '([a-z0-9_]+)'", re.sub(r"\n *-- *", " ", text))
    assert len(said) >= 3
    assert [(column, value) for column, value in said if value not in values.get(column, ())] == []
    # A value in the comment above its column.
    for note, column, rule in re.findall(r"((?:^    --.*\n)+)    (\w+) +TEXT(.*(?:\n {8,}.*)*)", text, re.M):
        if f"{column} IN (" in rule:
            assert set(re.findall(r"(?<!\w)'([a-z0-9_]+)'", note)) <= values[column], column


def test_each_json_text_is_in_the_list_of_the_scripts_head(house) -> None:
    # A new fact gets a column or rows. A JSON text needs a reason, and the head of the script gives it.
    tables = dict(house.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'"))
    found = {(table, column) for table, sql in tables.items() for column in re.findall(r"json_valid\((\w+)\)", sql)}
    assert found == {
        ("config_change", "row_key"), ("floorplan_ai_read", "ai_answer"), ("light_wled", "original_sync_settings"), ("light_wled_state", "saved_state"),
        ("light_wled_state", "led_setup"), ("robovac_map_read", "map_data"), ("capture_session", "solver_input"), ("capture_device", "solver_state"),
        ("capture_input_change", "changed_solver_input"), ("viewer_recipe", "parameters"), ("viewer_recipe", "details")}


def test_an_id_or_a_path_of_another_system_is_never_too_long(house) -> None:
    # A cut id is another id, and nothing proves how long one of them can be.
    house.execute("SAVEPOINT one_case")
    long = "a" * 5000
    for table, column in (("furniture_model_file", "file_path"), ("furniture_model", "library_model_id"), ("receiver", "feed_source_id"), ("robovac_map", "maker_map_id"),
                          ("room", "home_assistant_area_id"), ("robovac_segment", "maker_segment_id")):
        key = "furniture_model_id" if column == "file_path" else "id"
        house.execute(f"UPDATE {table} SET {column} = ? WHERE {key} = 1", (long,))
        assert house.execute(f"SELECT {column} FROM {table} WHERE {key} = 1").fetchone() == (long,)
    house.execute("ROLLBACK TO one_case")
    house.execute("RELEASE one_case")


def test_each_quantity_has_one_unit(house) -> None:
    # An angle is in degrees, a share is a fraction from 0 to 1, a length is in meters, and a time of the day is in minutes.
    other = {"radians", "percent", "percentage", "pct", "cm", "mm", "feet", "inches", "seconds", "minutes", "hours", "hour", "days", "mireds"}
    columns = [(table, column[1]) for (table,) in house.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
               for column in house.execute(f"PRAGMA table_info({table})")]
    assert [(table, column) for table, column in columns if column.rsplit("_", 1)[-1] in other] == []


def test_each_table_rule_and_each_guard_of_the_database_has_a_case(house) -> None:
    rules = set(_guards(house))
    for (sql,) in house.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"):
        # A rule of a whole table stands on a line of its own. A rule of one column stands behind the column.
        rules.update(re.findall(r"^    CONSTRAINT (\w+)", sql, re.M))
    assert len(rules) > 50, "the test found too few rules to prove anything"
    assert sorted(rules - {case[0] for case in CASES}) == []
