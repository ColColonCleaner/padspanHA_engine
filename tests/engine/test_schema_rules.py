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

T = 1_798_400_000_000  # a time in milliseconds
DIGEST = "0" * 64  # a sha256
PLAN = (
    "INSERT INTO floorplan (id, name, floor_id, floorplan_image_id, floorplan_type, placed_origin_x_m, placed_origin_y_m, placed_width_m, placed_depth_m,"
    " placed_rotation_degrees, placed_shear_degrees) VALUES "
)
BASE = [
    "INSERT INTO floor (id, name, level, placed_z_m, height_m) VALUES (1, 'Ground', 0, 0, 2.8), (2, 'Upstairs', 1, 2.8, 2.8)",
    "INSERT INTO floorplan_image (id, width_pixels, height_pixels) VALUES (1, 1000, 800), (2, 1000, 800)",
    PLAN + "(1, 'Floorplan', 1, 1, 'scale_drawing', 0, 0, 10, 8, 0, 0), (2, 'Scan', 1, 2, 'scan', 0, 0, 10, 8, 0, 0)",
    "INSERT INTO room (id, floor_id, name) VALUES (1, 1, 'Kitchen'), (2, 1, 'Hall')",
    "INSERT INTO device (id) VALUES (1), (2), (3)",
    "UPDATE device SET guest_tag = 1 WHERE id = 1",
    f"INSERT INTO identifier_address (id, address, first_heard_ms, last_heard_ms) VALUES (1, '5A:5A:5A:00:00:11', {T}, {T}), (2, '5A:5A:5A:00:00:12', {T}, {T})",
    "INSERT INTO scanner (id, feed_type, feed_source_id) VALUES (1, 'espresense', 'made-up-1'), (2, 'espresense', 'made-up-2')",
    "INSERT INTO house_object (id, floor_id, placed_x_m, placed_y_m, placed_z_m, form_type, width_m, depth_m) VALUES (1, 1, 1, 1, 0, 'sofa', 2, 1)",
    "INSERT INTO entity (id, home_assistant_entity_id) VALUES (1, 'media_player.made_up'), (2, 'light.made_up'), (3, 'scene.made_up'), (4, 'lock.made_up'), (5, 'person.made_up')",
    "INSERT INTO person (id, entity_id) VALUES (1, 5)",
    "INSERT INTO floor_component (id, floor_id, name, floor_component_type, attenuation_db, bottom_z_m, top_z_m) VALUES (1, 1, 'Wall', 'built_wall', 4, NULL, NULL), (2, 1, 'Door', 'door', NULL, NULL, 2.1), (3, 1, 'Window', 'window', NULL, 0.9, 2.1)",
    "INSERT INTO calibration_sender (id) VALUES (1)",
    "INSERT INTO calibration_point (id, x_m, y_m, measured_ms, calibration_sender_id) VALUES (1, 1, 1, 1, 1)",
    "INSERT INTO vacuum (id, list_position, network_address) VALUES (1, 0, 'one.made.up')",
    "UPDATE device SET vacuum_id = 1 WHERE id = 3",
    "INSERT INTO vacuum_map (id, vacuum_id, manufacturer_map_id) VALUES (1, 1, '7')",
    "INSERT INTO vacuum_segment (id, vacuum_map_id, vacuum_id, manufacturer_segment_id) VALUES (1, 1, 1, '16')",
    "INSERT INTO vacuum_preset (id, vacuum_id, name, list_position) VALUES (1, 1, 'Made-up preset', 0)",
    f"INSERT INTO vacuum_outing (id, vacuum_id, outing_type, start_ms, end_ms, end_reason, started_outside) VALUES (1, 1, 'full', {T}, {T + 9}, 'docked', 0)",
    "INSERT INTO vacuum_standstill (id, vacuum_id, vacuum_outing_id, standstill_type) VALUES (1, 1, 1, 'pause')",
    f"INSERT INTO calibration_room_offset_batch (id, newest_standstill_ms, standstills_sha256) VALUES (1, {T}, '{DIGEST}')",
    "INSERT INTO notification_rule (device_id, notifies_on_arrival) VALUES (2, 1)",
    f"INSERT INTO guest_stay (id, device_id, name, start_ms) VALUES (1, 1, 'Made-up guest', {T})",
    "INSERT INTO identifier_advertised_identity (id, identity_type, uuid, major, minor) VALUES (1, 'ibeacon', '00000000-0000-0000-0000-000000000000', 1, 1), (2, 'ibeacon', '00000000-0000-0000-0000-000000000000', 1, 2)",
    "INSERT INTO identifier_advertised_identity_device (identifier_advertised_identity_id, device_id) VALUES (1, 1), (2, 2)",
    "INSERT INTO configuration_act (id, act_type, acted_by, acted_ms) VALUES (1, 'room_rename', 1, 1)",
    "INSERT INTO configuration_change (id, configuration_act_id, table_name, row_key, change_type) VALUES (1, 1, 'room', '[1]', 'update')",
    "INSERT INTO floorplan_file (floorplan_id, floorplan_type) VALUES (2, 'scan')",
    "INSERT INTO floorplan_ai_session (id, session_type, start_ms) VALUES (1, 'rooms', 5)",
    "INSERT INTO upgrade_store_file (store_file_name, file_sha256, outcome) VALUES ('padspan_ha.made_up', '"
    + "0" * 64
    + "', 'read')",
    f"INSERT INTO accuracy_daily_statistic (day_start_ms, known_place_type, check_count, correct_floor_count, room_check_count, correct_room_count) VALUES ({T}, 'dock', 5, 5, 4, 3)",
    f"INSERT INTO calibration_radio_model (id, radio_model_type, test_outcome, input_sha256) VALUES (1, 'lines', 'kept', '{DIGEST}')",
    "UPDATE calibration_radio_model SET floor_test_outcome = 'kept', floor_test_spot_count = 9, floor_test_usual_correct_count = 5, floor_test_learned_correct_count = 5",
    "INSERT INTO subzone (id, floor_id, name) VALUES (1, 1, 'Desk')",
    "INSERT INTO presence_automation (id, trigger_event, entity_action, entity_id, entity_domain, device_id) VALUES (1, 'arrival', 'turn_on', 2, 'light', 2)",
    "INSERT INTO light_room_rule (room_id) VALUES (1)",
    "INSERT INTO light_day_curve (id, name) VALUES (1, 'Made-up curve')",
    "INSERT INTO light_group (id, name, light_day_curve_id) VALUES (1, 'Made-up group', 1)",
    "INSERT INTO light_wled (id, mac_address, wled_sync_controls) VALUES (1, '5A:5A:5A:00:00:21', 1)",
    "INSERT INTO viewer_view (id, name, list_position, projection, camera_target_x_m, camera_target_y_m, camera_target_z_m, camera_rotation_degrees, camera_tilt_degrees, visible_length_m, floor_gap_m,"
    " floor_shift_m) VALUES (1, 'Made-up view', 0, 'perspective', 1, 2, 0, 45, 35, 12, 0, 0)",
    "INSERT INTO viewer_style (id, name, list_position, theme, strong_contrast, weather_density, light_colors_enabled, lights_fitted_to_room, glow_shape, glow_reach_fraction, glow_edge_smoothness, glow_faintness_fraction)"
    " VALUES (1, 'Made-up appearance', 0, 'studio', 0, 1, 1, 0, 'halo', 0.5, -0.2, 0)",
    "INSERT INTO scene (id, name, list_position) VALUES (1, 'Made-up scene', 0)",
    "INSERT INTO scene_light (scene_id, entity_id, is_on, brightness_fraction, color_mode) VALUES (1, 2, 1, 0.5, 'brightness')",
    "INSERT INTO entity (id, home_assistant_entity_id) VALUES (6, 'fan.made_up')",
    "INSERT INTO scene_fan (scene_id, entity_id, is_on, speed_fraction) VALUES (1, 6, 1, 0.5)",
    "INSERT INTO furniture_model_library (id, library_name) VALUES (1, 'Made-up library')",
    "INSERT INTO furniture_model (id, furniture_model_library_id, library_model_id, name, width_m, depth_m, height_m) VALUES (1, 1, 'sofa', 'Sofa', 2, 1, 1)",
]
CHANGE = "INSERT INTO configuration_change (configuration_act_id, table_name, row_key, change_type) VALUES "
VALUE = "INSERT INTO configuration_change_value VALUES "
OUTING = "INSERT INTO vacuum_outing (vacuum_id, start_ms, end_ms, end_reason, started_outside"
STILL = "INSERT INTO vacuum_standstill (vacuum_id, vacuum_outing_id, standstill_type"
LINE_UP = "INSERT INTO vacuum_map_placement (vacuum_map_id, floor_id, placed_origin_x_m, placed_origin_y_m, placed_origin_z_m, placed_rotation_degrees, line_up_method, placed_ms"
WIFI = "INSERT INTO vacuum_wifi_signal_strength (vacuum_id, measured_ms, connection_state, vacuum_standstill_id, vacuum_map_id, map_x_m, map_y_m) VALUES (1, 1, 'connected', "
PLAYER = "INSERT INTO entity_media_player (entity_id"
RELAY = "INSERT INTO relay (id, entity_id, relay_type"
ANSWER = "INSERT INTO accuracy_finding_answer (answer, finding_type"
OFFSET = "INSERT INTO calibration_room_offset (calibration_room_offset_batch_id, room_id, standstill_count, cell_count, clean_count, median_error_m, offset_state"
WALK = "INSERT INTO calibration_walk (id, walk_type) VALUES (1, 'camera')"
POINT = "INSERT INTO calibration_point (calibration_sender_id, x_m, y_m, measured_ms, creation_method, "
STAIRS = "INSERT INTO house_object_stairs (house_object_id, stairs_shape"
MAP_IMAGE = "INSERT INTO floorplan_vacuum_map (floorplan_id, vacuum_map_id, map_origin_x_m, map_origin_y_m, map_width_m, map_depth_m"
STAY = "INSERT INTO guest_stay (device_id, name, start_ms, end_ms, end_reason) VALUES "
GUEST_ROOM = (
    "INSERT INTO guest_stay_room_span (id, guest_stay_id, room_id, start_ms, end_ms, start_reason) VALUES (1, 1, 1, "
)
OBJECT = "INSERT INTO house_object (form_type, width_m, depth_m, height_m"
RULE = "INSERT INTO presence_automation (device_id, trigger_event, entity_action, entity_id, entity_domain) VALUES "
GROUP = "UPDATE light_group SET "
CURVE = "UPDATE light_day_curve SET "
GROUP_MEMBER = "INSERT INTO light_group_member (light_group_id, entity_id, member_role"
SESSION = "INSERT INTO floorplan_ai_session (session_type, start_ms"
READ = "INSERT INTO floorplan_ai_read (floorplan_ai_session_id, read_number, floorplan_id, start_ms"
PROPOSAL = "INSERT INTO floorplan_suggestion (source_type, basis_sha256, floorplan_id, suggestion_number, found_in_read_count, x_fraction, y_fraction, suggestion_type"
SEEN = f") VALUES ('ai', '{DIGEST}', 1, 1, 1, 0.5, 0.5, "
WHOLE = PROPOSAL.replace(", x_fraction, y_fraction", "")  # a suggestion with no marker
QUESTION = "INSERT INTO floorplan_ai_question (floorplan_ai_session_id, question_number, floorplan_id, question_type"
KEY = "INSERT INTO identifier_identity_resolving_key (identity_resolving_key, device_id, phone_name, "
MEASURE = (
    "INSERT INTO floorplan_known_length (floorplan_id, known_length_number, first_point_x_fraction, first_point_y_fraction,"
    " second_point_x_fraction, second_point_y_fraction, length_m) VALUES "
)
REAL = "UPDATE floorplan SET placement_is_provisional = 0 WHERE id = 1"
NAMES = (
    "author",
    "floorplan",
    "floor_component",
    "device",
    "subzone",
    "house_object",
    "guest_stay",
    "vacuum",
    "vacuum_preset",
    "light_group",
    "light_day_curve",
    "viewer_style",
    "viewer_view",
    "furniture_model",
)

# (the rule's or the trigger's name, the statements)
CASES = [
    ("scanner_feed_type_words", "UPDATE scanner SET feed_type = 'zigbee' WHERE id = 1"),
    (
        "scanner_room_needs_no_device",
        "UPDATE scanner SET room_id = 1, home_assistant_device_id = 'made-up' WHERE id = 1",
    ),
    ("person_entity_domain_words", "UPDATE person SET entity_id = 2, entity_domain = 'light'"),
    (
        "notification_recipient_notify_entity_domain_words",
        "INSERT INTO notification_recipient (notify_entity_id, notify_entity_domain) VALUES (1, 'light')",
    ),
    (
        "notification_recipient_notify_entity_complete",
        "INSERT INTO notification_recipient (notify_entity_id) VALUES (1)",
    ),
    ("notification_recipient_has_one_way", "INSERT INTO notification_recipient (receives_alarms) VALUES (1)"),
    (
        "notification_recipient_has_one_way",
        "INSERT INTO notification_recipient (home_assistant_notify_action, email_address) VALUES ('notify.x', 'made-up address')",
    ),
    (
        "identifier_advertised_identity_parts_fit_type",
        "UPDATE identifier_advertised_identity SET identity_type = 'eddystone' WHERE id = 1",
    ),
    (
        "identifier_advertised_identity_parts_fit_type",
        "UPDATE identifier_advertised_identity SET minor = NULL WHERE id = 1",
    ),
    *[
        (
            "identifier_filter_rule_value_fits_property",
            f"INSERT INTO identifier_filter_rule (list_position, matched_property, matched_value, rule_action) VALUES (0, '{name}', '{value}', 'discard')",
        )
        for name, value in (
            ("name", "A "),
            ("oui", "hello"),
            ("oui", "5a:5a:5a"),
            ("address", "5A:5A:5A"),
            ("uuid", "0000"),
            ("advertised_identity", "5A:5A:5A:00:00:01"),
        )
    ],
    (
        "identifier_filter_rule_rule_action_words",
        "INSERT INTO identifier_filter_rule (list_position, matched_property, matched_value, rule_action) VALUES (0, 'name', 'A', 'hide')",
    ),
    (
        "accuracy_calibration_score_references_one_thing",
        "INSERT INTO accuracy_calibration_score (test_moment, test_method, test_spot_count, correct_room_count) VALUES ('before', 'nearest_points', 5, 5)",
    ),
    ("scanner_feed_source_id_limit", "UPDATE scanner SET feed_source_id = '' WHERE id = 1"),
    ("furniture_model_library_model_id_limit", "UPDATE furniture_model SET library_model_id = '' WHERE id = 1"),
    *[(f"{t}_name_limit", f"UPDATE {t} SET name = '' WHERE id = 1") for t in NAMES],
    # The configuration changes.
    ("author_author_type_words", "INSERT INTO author (author_type) VALUES ('robot')"),
    ("author_home_assistant_user_id_limit", "UPDATE author SET home_assistant_user_id = ''"),
    ("author_name_needs_user", "UPDATE author SET home_assistant_user_id = NULL"),
    ("author_engine_has_no_user", "UPDATE author SET author_type = 'engine'"),
    *[
        ("configuration_act_act_type_form", f"UPDATE configuration_act SET act_type = '{v}'")
        for v in ("", "Room", "a room", "_x")
    ],
    ("configuration_change_table_name_form", CHANGE + "(1, '', '[1]', 'update')"),
    ("configuration_change_change_type_words", CHANGE + "(1, 'room', '[1]', 'insert')"),
    ("configuration_change_value_column_name_form", VALUE + "(1, '', 1, 2)"),
    *[
        ("configuration_change_value_states_a_change", VALUE + f"(1, 'name', {v}, {v})")
        for v in ("NULL", "'Hall'", "0.5")
    ],
    # The house.
    (
        "room_outline_needs_floor",
        "UPDATE room SET floor_id = NULL, outline_creation_method = 'drawn', outline_shape = 'polygon' WHERE id = 2",
    ),
    (
        "room_outline_creation_method_words",
        "UPDATE room SET outline_creation_method = 'reconcile', outline_shape = 'polygon' WHERE id = 1",
    ),
    ("floor_height_m_limit", "UPDATE floor SET height_m = 0 WHERE id = 1"),
    ("floor_placed_z_m_limit", "UPDATE floor SET placed_z_m = 501 WHERE id = 1"),
    ("room_z_needs_floor", "UPDATE room SET floor_id = NULL, top_z_m = 3 WHERE id = 2"),
    ("room_top_above_bottom", "UPDATE room SET bottom_z_m = 0.3, top_z_m = 0.3 WHERE id = 1"),
    ("room_outline_complete", "UPDATE room SET outline_shape = 'circle' WHERE id = 1"),
    (
        "room_outline_shape_words",
        "UPDATE room SET outline_creation_method = 'drawn', outline_shape = 'square' WHERE id = 1",
    ),
    ("subzone_outline_shape_words", "UPDATE subzone SET outline_shape = 'square' WHERE id = 1"),
    (
        "room_corner_circle_has_two",
        "INSERT INTO room_corner (room_id, outline_shape, outline_position, x_m, y_m) VALUES (1, 'circle', 2, 0, 0)",
    ),
    (
        "subzone_corner_circle_has_two",
        "INSERT INTO subzone_corner (subzone_id, outline_shape, outline_position, x_m, y_m) VALUES (1, 'circle', 2, 0, 0)",
    ),
    (
        "room_corner_wall_color_form",
        "INSERT INTO room_corner (room_id, outline_position, x_m, y_m, wall_color) VALUES (1, 0, 0, 0, '#5B6B7A')",
    ),
    (
        "room_corner_outline_position_limit",
        "INSERT INTO room_corner (room_id, outline_position, x_m, y_m) VALUES (1, -1, 0, 0)",
    ),
    *[
        (f"{table}_wall_material_form", f"{change} SET wall_material = 'Brick'")
        for table, change in (("room", "UPDATE room"),)
    ],
    (
        "room_corner_wall_material_form",
        "INSERT INTO room_corner (room_id, outline_position, x_m, y_m, wall_material) VALUES (1, 0, 0, 0, 'old brick')",
    ),
    ("room_color_form", "UPDATE room SET color = 'red' WHERE id = 1"),
    ("floor_home_assistant_floor_id_limit", "UPDATE floor SET home_assistant_floor_id = '' WHERE id = 1"),
    ("room_home_assistant_area_id_limit", "UPDATE room SET home_assistant_area_id = '' WHERE id = 1"),
    ("room_enclosure_type_words", "UPDATE room SET enclosure_type = 'garage' WHERE id = 1"),
    ("room_espresense_room_id_limit", "UPDATE room SET espresense_room_id = '' WHERE id = 1"),
    # The floorplans.
    ("floorplan_placed_width_m_limit", "UPDATE floorplan SET placed_width_m = -1 WHERE id = 1"),
    ("floorplan_placed_depth_m_limit", "UPDATE floorplan SET placed_depth_m = 0 WHERE id = 1"),
    (
        "floorplan_confirmed_scale_is_measured",
        "UPDATE floorplan SET placement_is_provisional = 1, scale_confirmed = 1 WHERE id = 1",
    ),
    ("floorplan_floorplan_type_words", "UPDATE floorplan SET floorplan_type = 'mower_map' WHERE id = 1"),
    ("floorplan_image_image_limit", "UPDATE floorplan_image SET image = x'' WHERE id = 1"),
    *[
        (f"floorplan_image_{side}_pixels_limit", f"UPDATE floorplan_image SET {side}_pixels = 0 WHERE id = 1")
        for side in ("width", "height")
    ],
    (
        "floorplan_file_floorplan_type_words",
        "INSERT INTO floorplan_file (floorplan_id, floorplan_type) VALUES (1, 'scale_drawing')",
    ),
    (
        "floorplan_file_quarter_turn_needs_scan",
        "UPDATE floorplan_file SET floorplan_type = 'drawing_file', quarter_turn_uncertain = 1",
    ),
    (
        "floorplan_suggestion_point_suggestion_type_words",
        "INSERT INTO floorplan_suggestion_point (floorplan_suggestion_id, suggestion_type, line_position, x_fraction, y_fraction) VALUES (1, 'light', 0, 0, 0)",
    ),
    ("floorplan_known_length_has_two_points", REAL, MEASURE + "(1, 1, 0.5, 0.5, 0.5, 0.5, 1)"),
    ("floorplan_known_length_length_m_limit", REAL, MEASURE + "(1, 1, 0.5, 0.5, 0.6, 0.5, 0)"),
    (
        "floorplan_known_length_needs_measured_place",
        REAL,
        MEASURE + "(1, 1, 0.5, 0.5, 0.6, 0.5, 1)",
        "UPDATE floorplan_known_length SET placement_is_provisional = 1",
    ),
    *[
        ("floor_component_material_form", f"UPDATE floor_component SET material = '{v}' WHERE id = 1")
        for v in ("", "Metal", "my brick wall", "_x")
    ],
    (
        "upgrade_automation_key_key_type_words",
        "INSERT INTO upgrade_automation_key (key_type, pre_engine_key, device_id) VALUES ('unique_id', 'x', 1)",
    ),
    (
        "upgrade_automation_key_pre_engine_key_limit",
        "INSERT INTO upgrade_automation_key (key_type, pre_engine_key, device_id) VALUES ('event', '', 1)",
    ),
    (
        "upgrade_bridge_key_pre_engine_key_limit",
        "INSERT INTO upgrade_bridge_key (thing_type, pre_engine_key, device_id) VALUES ('device', '', 1)",
    ),
    (
        "upgrade_bridge_key_thing_type_words",
        "INSERT INTO upgrade_bridge_key (thing_type, pre_engine_key) VALUES ('room', 'x')",
    ),
    (
        "upgrade_bridge_key_references_its_type",
        "INSERT INTO upgrade_bridge_key (thing_type, pre_engine_key, scanner_id) VALUES ('device', 'x', 1)",
    ),
    (
        "upgrade_bridge_key_references_its_type",
        "INSERT INTO upgrade_bridge_key (thing_type, pre_engine_key) VALUES ('subzone', 'x')",
    ),
    (
        "upgrade_bridge_key_references_its_type",
        "INSERT INTO upgrade_bridge_key (thing_type, pre_engine_key, device_id, scanner_id) VALUES ('device', 'x', 1, 1)",
    ),
    # The sessions of the AI.
    ("floorplan_ai_session_session_type_words", SESSION + ") VALUES ('furniture', 5)"),
    ("floorplan_ai_session_end_has_reason", SESSION + ", end_ms) VALUES ('scale', 5, 6)"),
    ("floorplan_ai_session_end_has_reason", SESSION + ", end_reason) VALUES ('scale', 5, 'user')"),
    ("floorplan_ai_session_ends_after_its_start", SESSION + ", end_ms, end_reason) VALUES ('scale', 5, 4, 'user')"),
    (
        "floorplan_ai_session_wait_needs_open_session",
        SESSION + ", end_ms, end_reason, waits_for_new_scale) VALUES ('rooms', 5, 6, 'user', 1)",
    ),
    ("floorplan_ai_read_seen_sha256_form", READ + ", seen_sha256) VALUES (1, 1, 1, 5, 'x')"),
    (
        "floorplan_ai_read_ends_after_its_start",
        "INSERT INTO floorplan_ai_read (floorplan_ai_session_id, read_number, floorplan_id, start_ms, end_ms) VALUES (1, 1, 1, 5, 4)",
    ),
    ("floorplan_ai_read_end_has_answer_or_failure", READ + ", end_ms) VALUES (1, 1, 1, 5, 6)"),
    ("floorplan_ai_read_estimated_cost_usd_limit", READ + ", estimated_cost_usd) VALUES (1, 1, 1, 5, -1)"),
    ("floorplan_ai_read_end_has_answer_or_failure", READ + ", ai_answer) VALUES (1, 1, 1, 5, '{}')"),
    ("floorplan_ai_read_end_has_answer_or_failure", READ + ", failure_code) VALUES (1, 1, 1, 5, 'timeout')"),
    (
        "floorplan_suggestion_marker_fits_type",
        WHOLE + f", floorplan_ai_session_id) VALUES ('ai', '{DIGEST}', 1, 1, 1, 'door', 1)",
    ),
    (
        "floorplan_suggestion_facts_fit_source",
        "INSERT INTO floorplan_suggestion (source_type, floorplan_id, suggestion_number, x_fraction, y_fraction, suggestion_type,"
        " source_reason) VALUES ('file', 2, 1, 0.5, 0.5, 'room', 'Made-up reason')",
    ),
    ("floorplan_suggestion_marker_fits_type", PROPOSAL + ", floorplan_ai_session_id" + SEEN + "'placement', 1)"),
    (
        "floorplan_suggestion_found_in_read_count_limit",
        WHOLE + f", floorplan_ai_session_id) VALUES ('ai', '{DIGEST}', 1, 1, 0, 'placement', 1)",
    ),
    (
        "floorplan_suggestion_no_room_needs_room",
        PROPOSAL + ", floorplan_ai_session_id, answer" + SEEN + "'door', 1, 'no_room')",
    ),
    (
        "floorplan_suggestion_reference_fits_type",
        PROPOSAL + ", floorplan_ai_session_id, floor_component_id" + SEEN + "'room', 1, 1)",
    ),
    (
        "floorplan_suggestion_wrong_reason_words",
        PROPOSAL + ", floorplan_ai_session_id, answer, wrong_reason" + SEEN + "'door', 1, 'wrong', 'ugly')",
    ),
    (
        "floorplan_suggestion_reason_needs_wrong",
        PROPOSAL + ", floorplan_ai_session_id, answer, wrong_reason" + SEEN + "'door', 1, 'right', 'wrong_place')",
    ),
    (
        "floorplan_suggestion_reference_fits_type",
        PROPOSAL + ", floorplan_ai_session_id, stairs_suggestion_id" + SEEN + "'door', 1, 1)",
    ),
    ("floorplan_suggestion_suggestion_type_words", PROPOSAL + ", floorplan_ai_session_id" + SEEN + "'sofa', 1)"),
    (
        "floorplan_suggestion_answer_words",
        PROPOSAL + ", floorplan_ai_session_id, answer" + SEEN + "'door', 1, 'maybe')",
    ),
    (
        "floorplan_suggestion_place_complete",
        WHOLE + f", floorplan_ai_session_id, x_fraction) VALUES ('ai', '{DIGEST}', 1, 1, 1, 'door', 1, 0.5)",
    ),
    ("floorplan_suggestion_without_session_is_wrong", PROPOSAL + "" + SEEN + "'door')"),
    ("floorplan_suggestion_without_session_is_wrong", PROPOSAL + ", answer" + SEEN + "'door', 'right')"),
    (
        "floorplan_suggestion_reference_fits_type",
        WHOLE + f", floorplan_ai_session_id) VALUES ('ai', '{DIGEST}', 1, 1, 1, 'floor', 1)",
    ),
    *[
        (
            "floorplan_suggestion_reference_fits_type",
            PROPOSAL + f", floorplan_ai_session_id, {link}" + SEEN + "'door', 1, 1)",
        )
        for link in ("floor_id", "room_id", "house_object_id")
    ],
    *[
        (
            "floorplan_suggestion_proposal_fits_type",
            PROPOSAL + f", floorplan_ai_session_id{column}" + SEEN + f"'{kind}', 1{value})",
        )
        for kind, column, value in (
            ("known_length", "", ""),
            ("light", "", ""),
            ("door", ", length_m", ", 2"),
            ("window", ", door_type", ", 'hinged'"),
            ("door", ", source_name", ", 'Hall'"),
            ("door", ", railing_sides", ", 'both'"),
            ("door", ", form_type", ", 'pendant'"),
        )
    ],
    (
        "floorplan_suggestion_placement_suggestion_type_words",
        "INSERT INTO floorplan_suggestion_placement (floorplan_suggestion_id, suggestion_type, placed_origin_x_m,"
        " placed_origin_y_m, placed_width_m, placed_depth_m, placed_rotation_degrees, placed_shear_degrees) VALUES (1, 'stairs', 0, 0, 1, 1, 0, 0)",
    ),
    *[
        (
            f"floorplan_suggestion_{name}",
            PROPOSAL
            + ", floorplan_ai_session_id, width_m, depth_m, rotation_degrees, stairs_shape, stairs_direction"
            + SEEN
            + f"'stairs', 1, {values})",
        )
        for name, values in (
            ("width_m_limit", "0, 3, 0, 'straight', 'up'"),
            ("depth_m_limit", "1, 0, 0, 'straight', 'up'"),
            ("stairs_direction_words", "1, 3, 0, 'straight', 'left'"),
            ("size_fits_type", "1, 3, NULL, 'straight', 'up'"),
            ("proposal_fits_type", "1, 3, 0, NULL, 'up'"),
        )
    ],
    *[
        (
            f"floorplan_suggestion_{name}",
            "INSERT INTO floorplan_suggestion (source_type, floorplan_id, suggestion_number, x_fraction, y_fraction, suggestion_type"
            + facts,
        )
        for name, facts in (
            ("type_fits_source", ") VALUES ('file', 2, 1, 0.5, 0.5, 'door')"),
            ("facts_fit_source", ", floorplan_ai_session_id) VALUES ('file', 2, 1, 0.5, 0.5, 'room', 1)"),
            ("facts_fit_source", ", found_in_read_count) VALUES ('file', 2, 1, 0.5, 0.5, 'room', 1)"),
            ("size_fits_type", ", form_type) VALUES ('file', 2, 1, 0.5, 0.5, 'furniture', 'sofa')"),
            ("height_m_limit", ", height_m) VALUES ('file', 2, 1, 0.5, 0.5, 'room', 0)"),
            ("source_name_limit", ", source_name) VALUES ('file', 2, 1, 0.5, 0.5, 'room', '')"),
            ("source_type_words", ") VALUES ('vacuum', 2, 1, 0.5, 0.5, 'room')"),
        )
    ],
    (
        "floorplan_suggestion_type_fits_source",
        PROPOSAL
        + ", floorplan_ai_session_id, form_type, width_m, depth_m, rotation_degrees"
        + SEEN
        + "'furniture', 1, 'sofa', 2, 1, 0)",
    ),
    *[("room_wall_attenuation_db_limit", f"UPDATE room SET wall_attenuation_db = {v}") for v in (-1, 31)],
    (
        "room_corner_wall_attenuation_db_limit",
        "INSERT INTO room_corner (room_id, outline_position, x_m, y_m, wall_attenuation_db) VALUES (1, 0, 0, 0, 31)",
    ),
    (
        "floorplan_ai_question_session_type_words",
        QUESTION + ", other_floorplan_id, session_type) VALUES (1, 1, 1, 'same_corners', 2, 'rooms')",
    ),
    ("floorplan_ai_question_facts_fit_type", QUESTION + ") VALUES (1, 1, 1, 'printed_length')"),
    ("floorplan_ai_question_facts_fit_type", QUESTION + ") VALUES (1, 1, 1, 'same_corners')"),
    ("floorplan_ai_question_facts_fit_type", QUESTION + ", printed_text) VALUES (1, 1, 1, 'printed_length', '3m')"),
    (
        "floorplan_ai_question_answer_fits_type",
        QUESTION + ", printed_text, read_length_m, answer) VALUES (1, 1, 1, 'printed_length', '3m', 3, 'corners')",
    ),
    (
        "floorplan_ai_question_answer_fits_type",
        QUESTION + ", other_floorplan_id, answer) VALUES (1, 1, 1, 'same_corners', 2, 'right')",
    ),
    (
        "floorplan_ai_question_typed_length_needs_answer",
        QUESTION + ", printed_text, read_length_m, answer) VALUES (1, 1, 1, 'printed_length', '3m', 3, 'other_length')",
    ),
    (
        "floorplan_ai_question_typed_length_needs_answer",
        QUESTION
        + ", printed_text, read_length_m, answer, typed_length_m) VALUES (1, 1, 1, 'printed_length', '3m', 3, 'right', 2)",
    ),
    (
        "floorplan_ai_question_fit_needs_corners",
        QUESTION + ", other_floorplan_id, corners_did_not_fit) VALUES (1, 1, 1, 'same_corners', 2, 1)",
    ),
    # The scenes and the presets of the flat view.
    *[
        ("scene_light_off_has_no_state", f"UPDATE scene_light SET {facts}")
        for facts in ("is_on = 0", "is_on = 0, color_mode = NULL")
    ],
    ("scene_light_color_complete", "UPDATE scene_light SET color_mode = 'hs', hue_degrees = 30"),
    (
        "scene_light_color_complete",
        "UPDATE scene_light SET color_mode = 'rgbww', rgb_color = '#010101', cold_white_fraction = 1",
    ),
    ("scene_light_rgb_color_form", "UPDATE scene_light SET color_mode = 'rgb', rgb_color = 'red'"),
    *[
        ("scene_light_color_fits_mode", f"UPDATE scene_light SET {facts}")
        for facts in (
            "color_mode = 'color_temp'",
            "color_temperature_kelvin = 3000",
            "color_mode = 'hs'",
            "color_mode = 'rgbw', rgb_color = '#010101'",
            "color_mode = 'rgb', rgb_color = '#010101', white_fraction = 1",
        )
    ],
    ("scene_light_entity_domain_words", "UPDATE scene_light SET entity_id = 4, entity_domain = 'lock'"),
    ("scene_fan_entity_domain_words", "UPDATE scene_fan SET entity_id = 4, entity_domain = 'lock'"),
    ("scene_fan_off_has_no_state", "UPDATE scene_fan SET is_on = 0"),
    ("viewer_view_projection_words", "UPDATE viewer_view SET projection = 'isometric'"),
    *[
        (f"viewer_view_{column}_limit", f"UPDATE viewer_view SET {column} = {value}")
        for column, value in (
            ("camera_target_z_m", 601),
            ("camera_tilt_degrees", -1),
            ("camera_tilt_degrees", 91),
            ("visible_length_m", 0),
            ("floor_gap_m", -1),
            ("floor_shift_m", 101),
        )
    ],
    (
        "house_object_color_color_position_limit",
        "INSERT INTO house_object_color (house_object_id, color_position, color) VALUES (1, 6, '#5b6b7a')",
    ),
    (
        "house_object_color_color_form",
        "INSERT INTO house_object_color (house_object_id, color_position, color) VALUES (1, 0, 'red')",
    ),
    # The floor components.
    (
        "floor_component_entity_inverted_needs_state",
        "INSERT INTO floor_component_entity (floor_component_id, floor_component_type, component_job, entity_id, state_inverted) VALUES (3, 'window', 'lock', 4, 1)",
    ),
    (
        "floor_component_entity_component_job_words",
        "INSERT INTO floor_component_entity (floor_component_id, floor_component_type, component_job, entity_id) VALUES (2, 'door', 'bell', 4)",
    ),
    (
        "floor_component_entity_floor_component_type_words",
        "INSERT INTO floor_component_entity (floor_component_id, floor_component_type, component_job, entity_id) VALUES (1, 'built_wall', 'lock', 4)",
    ),
    (
        "floor_component_entity_floor_component_type_words",
        "INSERT INTO floor_component_entity (floor_component_id, floor_component_type, component_job, entity_id) VALUES (2, 'door', 'lock', 4)",
        "UPDATE floor_component SET floor_component_type = 'doorway' WHERE id = 2",
    ),
    (
        "floor_component_railing_type_words",
        "UPDATE floor_component SET floor_component_type = 'open_edge', railing_type = 'wood' WHERE id = 1",
    ),
    ("floor_component_railing_needs_open_edge", "UPDATE floor_component SET railing_type = 'glass' WHERE id = 1"),
    (
        "floor_component_open_edge_is_empty",
        "UPDATE floor_component SET floor_component_type = 'open_edge', material = 'brick' WHERE id = 1",
    ),
    (
        "floor_component_open_edge_is_empty",
        "UPDATE floor_component SET floor_component_type = 'open_edge', attenuation_db = 3 WHERE id = 1",
    ),
    *[
        ("floor_component_attenuation_db_limit", f"UPDATE floor_component SET attenuation_db = {v} WHERE id = 1")
        for v in (-1, 31)
    ],
    ("floor_component_creation_method_words", "UPDATE floor_component SET creation_method = 'by_hand' WHERE id = 1"),
    *[
        ("floor_component_provisional_needs_z", f"UPDATE floor_component SET {end}_z_is_provisional = 1 WHERE id = 1")
        for end in ("bottom", "top")
    ],
    (
        "floor_component_point_opening_has_two_ends",
        "INSERT INTO floor_component_point (floor_component_id, floor_component_type, line_position, x_m, y_m) VALUES (2, 'door', 2, 0, 0)",
    ),
    (
        "floor_component_point_opening_has_two_ends",
        "INSERT INTO floor_component_point (floor_component_id, floor_component_type, line_position, x_m, y_m) VALUES (1, 'built_wall', 2, 0, 0)",
        "UPDATE floor_component SET floor_component_type = 'door', top_z_m = 2.1 WHERE id = 1",
    ),
    (
        "floor_component_door_shown_state_words",
        "INSERT INTO floor_component_door (floor_component_id, shown_state) VALUES (2, 'shut')",
    ),
    ("floor_component_window_has_bottom", "UPDATE floor_component SET bottom_z_m = NULL WHERE id = 3"),
    ("floor_component_bottom_needs_wall_or_window", "UPDATE floor_component SET bottom_z_m = 0.9 WHERE id = 2"),
    *[
        ("floor_component_opening_has_top", f"UPDATE floor_component SET top_z_m = NULL WHERE id = {number}")
        for number in (2, 3)
    ],
    (
        "floor_component_open_edge_has_no_top",
        "UPDATE floor_component SET floor_component_type = 'open_edge', attenuation_db = NULL, top_z_m = 1 WHERE id = 1",
    ),
    ("floor_component_top_above_bottom", "UPDATE floor_component SET bottom_z_m = 2, top_z_m = 2 WHERE id = 3"),
    *[
        (
            "floor_component_floor_component_type_words",
            f"UPDATE floor_component SET floor_component_type = '{v}' WHERE id = 1",
        )
        for v in ("opening", "wall")
    ],
    (
        "floor_component_door_door_type_words",
        "INSERT INTO floor_component_door (floor_component_id, door_type) VALUES (2, 'trapdoor')",
    ),
    (
        "floor_component_door_floor_component_type_words",
        "INSERT INTO floor_component_door (floor_component_id, floor_component_type) VALUES (1, 'wall')",
    ),
    # The devices and their identifiers.
    ("device_device_type_form", "UPDATE device SET device_type = 'Phone' WHERE id = 2"),
    *[
        ("device_has_one_carrier", f"UPDATE device SET {carriers} WHERE id = 3")
        for carriers in ("person_id = 1", "guest_tag = 1", "vacuum_id = NULL, person_id = 1, guest_tag = 1")
    ],
    *[
        ("device_carried_can_move", f"UPDATE device SET stationary = 1, {carrier} WHERE id = {device}")
        for device, carrier in ((2, "person_id = 1"), (2, "guest_tag = 1"), (3, "vacuum_id = 1"))
    ],
    ("device_tracking_choice_words", "UPDATE device SET tracking_choice = 'hidden' WHERE id = 2"),
    ("device_merged_into_another_one", "UPDATE device SET merged_into = 2 WHERE id = 2"),
    *[
        ("device_merged_holds_no_choice", f"UPDATE device SET {fact}, merged_into = 1 WHERE id = 2")
        for fact in (
            "name = 'Keys'",
            "tracking_choice = 'followed'",
            "tracking_choice = 'ignored'",
            "stationary = 1",
            "guest_tag = 1",
            "switches_room_lights = 0",
            "alone_in_beacon_report = 1",
            "rssi_at_1m_dbm = -59",
            "expected_room_id = 1",
            "person_id = 1",
            "last_room_cleared_ms = 1",
            "identity_resolving_key_notice_dismissed = 1",
        )
    ],
    *[("device_rssi_at_1m_dbm_limit", f"UPDATE device SET rssi_at_1m_dbm = {v} WHERE id = 2") for v in (-101, -19)],
    ("identifier_address_has_a_key", "INSERT INTO identifier_address (first_heard_ms, last_heard_ms) VALUES (1, 1)"),
    (
        "identifier_address_proof_complete",
        "UPDATE identifier_address SET device_id = 1, device_proven_ms = 1 WHERE id = 1",
    ),
    ("identifier_address_proof_complete", "UPDATE identifier_address SET device_proven_ms = 1 WHERE id = 1"),
    (
        "identifier_address_public_proof_has_time",
        "UPDATE identifier_address SET device_id = 1, device_proof = 'public', device_proven_ms = 1 WHERE id = 1",
    ),
    (
        "identifier_address_guess_near_owner_is_findmy",
        "INSERT INTO identifier_address_guess (identifier_address_id, device_id, guess_rule, confirmed_by_user, tag_near_owner) VALUES (1, 1, 'address_rotation', 0, 1)",
    ),
    (
        "identifier_address_guess_needs_no_proof",
        "UPDATE identifier_address SET device_id = 1, device_proof = 'user', device_proven_ms = 1 WHERE id = 1",
        "INSERT INTO identifier_address_guess (identifier_address_id, device_id, guess_rule, confirmed_by_user, tag_near_owner) VALUES (1, 2, 'findmy', 0, NULL)",
    ),
    (
        "identifier_address_payload_uuid_has_no_data",
        "INSERT INTO identifier_address_payload (identifier_address_id, payload_type, company_number_or_uuid, payload_data) VALUES (1, 'service_uuid', 'feed', x'01')",
    ),
    (
        "identifier_address_payload_uuid_has_no_data",
        "INSERT INTO identifier_address_payload (identifier_address_id, payload_type, company_number_or_uuid, payload_data) VALUES (1, 'manufacturer', '76', NULL)",
    ),
    (
        "identifier_advertised_identity_keeps_proof",
        "UPDATE identifier_advertised_identity SET shared = 1 WHERE id = 1",
        "UPDATE identifier_advertised_identity SET shared = 0 WHERE id = 1",
    ),
    (
        "identifier_address_advertised_name_limit",
        f"UPDATE identifier_address SET advertised_name = '{'a' * 249}' WHERE id = 1",
    ),
    (
        "identifier_advertised_identity_device_insert_needs_proof",
        "INSERT INTO identifier_advertised_identity_device (identifier_advertised_identity_id, device_id) VALUES (1, 2)",
    ),
    (
        "identifier_identity_resolving_key_tie_needs_device",
        KEY + "home_assistant_device_tied_ms) VALUES ('" + "0" * 32 + "', 1, 'Phone', 1)",
    ),
    # The scanners, and the places and the signal strengths.
    *[("house_object_placed_z_m_limit", f"UPDATE house_object SET placed_z_m = {v} WHERE id = 1") for v in (-51, 101)],
    *[
        ("house_object_place_complete", f"INSERT INTO house_object (scanner_id, {names}) VALUES (1, {values})")
        for names, values in (
            ("placed_x_m", "1"),
            ("floor_id", "1"),
            ("placed_x_m, placed_y_m", "1, 1"),
            ("floor_id, placed_x_m, placed_y_m", "1, 1, 1"),
        )
    ],
    *[
        ("house_object_provisional_needs_place", f"INSERT INTO house_object (scanner_id, {mark}) VALUES (1, 1)")
        for mark in ("placed_x_y_is_provisional", "placed_z_is_provisional")
    ],
    ("house_object_attached_needs_place", "UPDATE house_object SET attached_to = 1 WHERE id = 1"),
    ("house_object_attached_needs_place", "INSERT INTO house_object (entity_id, attached_to) VALUES (2, 1)"),
    ("calibration_point_z_m_limit", "UPDATE calibration_point SET floor_id = 1, z_m = 601 WHERE id = 1"),
    *[
        ("calibration_point_z_needs_floor", f"UPDATE calibration_point SET {fact} WHERE id = 1")
        for fact in ("z_m = 1", "floor_id = 1")
    ],
    *[
        (
            "calibration_point_weight_fraction_limit",
            f"UPDATE calibration_point SET weight_fraction = {value} WHERE id = 1",
        )
        for value in ("0", "1.5")
    ],
    ("calibration_point_provisional_needs_z", "UPDATE calibration_point SET z_is_provisional = 1 WHERE id = 1"),
    ("subzone_top_above_bottom", "UPDATE subzone SET bottom_z_m = 1.2, top_z_m = 1.1 WHERE id = 1"),
    *[("scanner_rssi_offset_db_limit", f"UPDATE scanner SET rssi_offset_db = {v} WHERE id = 1") for v in (-21, 21)],
    *[
        ("scanner_weakest_accepted_rssi_dbm_limit", f"UPDATE scanner SET weakest_accepted_rssi_dbm = {v} WHERE id = 1")
        for v in (-111, -29)
    ],
    ("scanner_retired_is_not_disabled", "UPDATE scanner SET disabled_since_ms = 1, retired_ms = 2 WHERE id = 1"),
    ("scanner_enabled_has_no_notice", "UPDATE scanner SET disabled_notice_dismissed = 1 WHERE id = 1"),
    # The entities.
    ("entity_home_assistant_entity_id_form", "INSERT INTO entity (home_assistant_entity_id) VALUES ('light')"),
    ("entity_light_type_needs_light", "UPDATE entity SET light_type = 'wled' WHERE id = 1"),
    ("entity_opener_domain", "UPDATE entity SET is_opener = 1 WHERE id = 1"),
    ("entity_media_player_entity_domain_words", PLAYER + ", entity_domain, room_chosen) VALUES (2, 'light', 1)"),
    ("entity_media_player_room_complete", PLAYER + ", room_chosen, room_id) VALUES (1, 1, 1)"),
    ("entity_media_player_room_complete", PLAYER + ", room_chosen, list_position) VALUES (1, 1, 0)"),
    (
        "entity_media_player_room_is_chosen",
        PLAYER + ", room_id, list_position, volume_limit_fraction) VALUES (1, 1, 0, 0.5)",
    ),
    ("entity_media_player_volume_limit_fraction_limit", PLAYER + ", volume_limit_fraction) VALUES (1, 0.05)"),
    ("entity_media_player_states_something", PLAYER + ") VALUES (1)"),
    ("entity_leak_sensor_needs_binary_sensor", "UPDATE entity SET leak_sensor_listing = 'excluded' WHERE id = 2"),
    ("entity_always_on_power_needs_sensor", "UPDATE entity SET always_on_power = 1 WHERE id = 2"),
    ("entity_vacation_evening_light_domain", "UPDATE entity SET vacation_evening_light = 1 WHERE id = 4"),
    # The lights that PadSpan switches.
    ("light_room_rule_off_delay_s_limit", "UPDATE light_room_rule SET off_delay_s = 29"),
    ("light_room_rule_turns_on_when_words", "UPDATE light_room_rule SET turns_on_when = 'never'"),
    ("light_room_rule_illuminance_complete", "UPDATE light_room_rule SET turns_on_when = 'below_illuminance_limit'"),
    (
        "light_room_rule_illuminance_complete",
        "UPDATE light_room_rule SET turns_on_when = 'below_illuminance_limit', illuminance_sensor_id = 2",
    ),
    (
        "light_room_rule_illuminance_complete",
        "UPDATE light_room_rule SET illuminance_sensor_id = 2, illuminance_limit_lux = 5",
    ),
    ("light_room_rule_quiet_hours_complete", "UPDATE light_room_rule SET quiet_hours_end_minute_of_day = 5"),
    (
        "light_room_rule_entity_entity_domain_words",
        "INSERT INTO light_room_rule_entity (room_id, entity_id, entity_domain) VALUES (1, 4, 'lock')",
    ),
    ("light_group_wall_control_domain_words", GROUP + "wall_control_id = 4, wall_control_domain = 'lock'"),
    ("light_group_wall_control_complete", GROUP + "wall_control_id = 2"),
    ("light_group_wall_control_off_needs_entity", GROUP + "off_action = 'wall_control_off'"),
    ("light_day_curve_brightness_in_order", CURVE + "night_brightness_fraction = 0.5, day_brightness_fraction = 0.4"),
    (
        "light_day_curve_color_in_order",
        CURVE + "sunrise_sunset_color_temperature_kelvin = 5000, midday_color_temperature_kelvin = 4000",
    ),
    *[
        (f"light_group_{column}_limit", GROUP + f"{column} = {value}")
        for column, value in (
            ("hand_change_ends_after_s", 86401),
            ("night_light_start_minute_of_day", 1440),
            ("night_light_end_minute_of_day", -1),
        )
    ],
    ("light_group_night_light_complete", GROUP + "night_light_start_minute_of_day = 5"),
    (
        "light_day_curve_sun_event_sun_event_words",
        "INSERT INTO light_day_curve_sun_event (light_day_curve_id, sun_event, offset_s) VALUES (1, 'noon', 5)",
    ),
    (
        "light_day_curve_sun_event_offset_s_limit",
        "INSERT INTO light_day_curve_sun_event (light_day_curve_id, sun_event, offset_s) VALUES (1, 'sunset', 10801)",
    ),
    *[
        (
            "light_day_curve_sun_event_fixed_time_stands_alone",
            f"INSERT INTO light_day_curve_sun_event (light_day_curve_id, sun_event, fixed_minute_of_day, {column}) VALUES (1, 'sunset', 420, 5)",
        )
        for column in ("offset_s", "earliest_minute_of_day", "latest_minute_of_day")
    ],
    (
        "light_day_curve_sun_event_states_something",
        "INSERT INTO light_day_curve_sun_event (light_day_curve_id, sun_event) VALUES (1, 'sunset')",
    ),
    (
        "light_day_curve_sun_event_limits_in_order",
        "INSERT INTO light_day_curve_sun_event (light_day_curve_id, sun_event, earliest_minute_of_day, latest_minute_of_day) VALUES (1, 'sunrise', 500, 400)",
    ),
    ("light_group_member_entity_domain_words", GROUP_MEMBER + ", entity_domain) VALUES (1, 4, 'full', 'lock')"),
    ("light_group_member_member_role_words", GROUP_MEMBER + ", entity_domain) VALUES (1, 2, 'bulb', 'light')"),
    ("light_group_member_entity_complete", GROUP_MEMBER + ") VALUES (1, 2, 'full')"),
    ("light_group_member_is_one_light", GROUP_MEMBER + ") VALUES (1, NULL, 'full')"),
    (
        "light_group_member_is_one_light",
        GROUP_MEMBER + ", entity_domain, light_wled_id) VALUES (1, 2, 'full', 'light', 1)",
    ),
    (
        "light_group_member_leader_is_wled",
        GROUP_MEMBER + ", entity_domain, leads_wled_sync) VALUES (1, 2, 'full', 'light', 1)",
    ),
    (
        "light_group_member_leader_is_wled",
        "INSERT INTO light_group_member (light_group_id, light_wled_id, member_role, leads_wled_sync) VALUES (1, 1, 'color_only', 1)",
    ),
    ("light_group_off_action_words", GROUP + "off_action = 'bulbs_off'"),
    ("light_group_wled_sync_group_limit", GROUP + "wled_sync_group = 9"),
    (
        "light_group_member_wall_control_needs_role",
        GROUP_MEMBER + ", entity_domain, wall_control_id) VALUES (1, 2, 'full', 'light', 2)",
    ),
    *[
        (
            f"light_group_{timer}_{column}_limit",
            f"INSERT INTO light_group_{timer} (light_group_id, {column}) VALUES (1, {v})",
        )
        for timer, column, v in (
            ("wake_up", "fade_s", 5401),
            ("wake_up", "color_temperature_kelvin", 1499),
            ("wake_up", "light_stays_s", 0),
            ("wake_up", "brightness_fraction", 0),
            ("bedtime", "fade_s", 7201),
        )
    ],
    *[
        (
            f"light_group_{timer}_weekday_weekday_limit",
            f"INSERT INTO light_group_{timer} (light_group_id) VALUES (1)",
            f"INSERT INTO light_group_{timer}_weekday (light_group_id, weekday, minute_of_day) VALUES (1, 7, 400)",
        )
        for timer in ("wake_up", "bedtime")
    ],
    ("light_wled_mac_address_form", "UPDATE light_wled SET mac_address = '5a:5a:5a:00:00:21'"),
    # The entities that do a job for the whole house.
    (
        "entity_house_job_house_job_words",
        "INSERT INTO entity_house_job (house_job, entity_id, entity_domain) VALUES ('siren', 2, 'light')",
    ),
    *[
        (
            "entity_house_job_domain_fits_job",
            f"INSERT INTO entity_house_job (house_job, entity_id, entity_domain) VALUES ('{job}', 2, 'light')",
        )
        for job in ("rain_sensor", "weather", "weather_warning", "text_to_speech", "ai_task", "second_ai_task")
    ],
    (
        "entity_media_player_source_states_something",
        "INSERT INTO entity_media_player_source (entity_id, source_name) VALUES (1, 'Radio')",
    ),
    # The calibration.
    (
        "calibration_point_standstill_needs_outing",
        POINT + "vacuum_standstill_id) VALUES (1, NULL, NULL, 1, 'vacuum', 1)",
    ),
    *[
        (
            "calibration_point_has_one_place",
            POINT + f"vacuum_outing_id, vacuum_standstill_id, floor_id) VALUES (1, {place})",
        )
        for place in (
            "1, 1, 1, 'vacuum', 1, 1, NULL",
            "NULL, NULL, 1, 'vacuum', 1, NULL, NULL",
            "1, NULL, 1, 'vacuum', 1, NULL, NULL",
            "NULL, NULL, 1, 'vacuum', 1, 1, 1",
        )
    ],
    ("calibration_point_outing_needs_vacuum", POINT + "vacuum_outing_id) VALUES (1, 1, 1, 1, 'spot', 1)"),
    *[
        (f"calibration_radio_model_{column}_limit", f"UPDATE calibration_radio_model SET {column} = 9")
        for column in ("test_correct_room_count", "test_previous_correct_room_count")
    ],
    ("calibration_radio_model_weights_complete", "UPDATE calibration_radio_model SET radio_fit_weight = 0.5"),
    ("calibration_radio_model_floor_test_complete", "UPDATE calibration_radio_model SET floor_test_outcome = NULL"),
    (
        "calibration_radio_model_better_floor_needs_weights",
        "UPDATE calibration_radio_model SET floor_test_outcome = 'better'",
    ),
    (
        "calibration_radio_model_floor_test_learned_correct_count_limit",
        "UPDATE calibration_radio_model SET floor_test_learned_correct_count = 10",
    ),
    ("calibration_radio_model_input_sha256_form", "UPDATE calibration_radio_model SET input_sha256 = 'x'"),
    (
        "accuracy_test_point_test_method_words",
        "INSERT INTO accuracy_test_point (calibration_point_id, test_method) VALUES (1, 'guess')",
    ),
    # The history.
    (
        "positioning_device_location_place_complete",
        "INSERT INTO positioning_device_location (device_id, solved_ms, x_m, y_m) VALUES (1, 1, 5, 5)",
    ),
    (
        "positioning_device_location_before_offset_complete",
        "INSERT INTO positioning_device_location (device_id, solved_ms, room_id, before_room_offset_x_m) VALUES (1, 1, 1, 5)",
    ),
    (
        "positioning_device_location_has_an_answer",
        "INSERT INTO positioning_device_location (device_id, solved_ms) VALUES (1, 1)",
    ),
    (
        "positioning_device_location_solve_method_words",
        "INSERT INTO positioning_device_location (device_id, solved_ms, room_id, solve_method) VALUES (1, 1, 1, 'guess')",
    ),
    (
        "positioning_room_span_ends_after_its_start",
        "INSERT INTO positioning_room_span (device_id, start_ms, end_ms, start_reason) VALUES (1, 9, 8, 'arrival')",
    ),
    (
        "identifier_heard_span_ends_after_its_start",
        "INSERT INTO identifier_heard_span (identifier_address_id, start_ms, end_ms, strongest_rssi_dbm) VALUES (1, 9, 8, -70)",
    ),
    # The scores, the learning.
    ("accuracy_daily_statistic_counts", "UPDATE accuracy_daily_statistic SET correct_room_count = 5"),
    # The guests and the automations.
    ("guest_stay_end_has_reason", STAY + "(2, 'x', 1, 2, NULL)"),
    ("guest_stay_running_has_device", STAY + "(NULL, 'x', 1, NULL, NULL)"),
    ("guest_stay_ends_after_its_start", STAY + "(2, 'x', 3, 2, 'user')"),
    ("guest_stay_room_span_ends_after_its_start", GUEST_ROOM + "9, 8, 'arrival')"),
    ("guest_stay_room_span_start_reason_words", GUEST_ROOM + "8, 9, 'visit')"),
    *[
        (
            f"guest_stay_pre_engine_total_{count}_count_limit",
            f"INSERT INTO guest_stay_pre_engine_total (guest_stay_id, first_arrival_ms, last_departure_ms, return_count, departure_count, notification_count) VALUES (1, NULL, NULL, {values})",
        )
        for count, values in (("return", "-1, 0, 0"), ("departure", "0, -1, 0"), ("notification", "0, 0, -1"))
    ],
    (
        "guest_stay_pre_engine_total_room_duration_ms_limit",
        "INSERT INTO guest_stay_pre_engine_total (guest_stay_id, first_arrival_ms, last_departure_ms, return_count, departure_count, notification_count) VALUES (1, NULL, NULL, 0, 0, 0)",
        "INSERT INTO guest_stay_pre_engine_total_room (guest_stay_id, room_id, duration_ms) VALUES (1, 1, 0)",
    ),
    ("guest_stay_plan_ends_after_its_start", "UPDATE guest_stay SET planned_end_ms = start_ms WHERE id = 1"),
    ("guest_stay_quiet_hours_complete", "UPDATE guest_stay SET quiet_hours_start_minute_of_day = 5"),
    ("presence_automation_scene_turns_on_alone", RULE + "(1, 'arrival', 'turn_off', 3, 'scene')"),
    ("presence_automation_entity_domain_words", RULE + "(1, 'arrival', 'turn_on', 4, 'lock')"),
    (
        "presence_automation_entity_domain_words",
        "UPDATE presence_automation SET entity_id = 4, entity_domain = 'lock' WHERE id = 1",
    ),
    (
        "presence_automation_scene_turns_on_alone",
        "UPDATE presence_automation SET entity_id = 3, entity_domain = 'scene' WHERE id = 1",
        "UPDATE presence_automation SET entity_action = 'turn_off' WHERE id = 1",
    ),
    (
        "guest_stay_notification_notification_type_words",
        GUEST_ROOM + "1, 2, 'arrival')",
        "INSERT INTO guest_stay_notification (guest_stay_room_span_id, notification_type) VALUES (1, 'stay_end')",
    ),
    ("entity_keeps_its_domain", "UPDATE entity SET home_assistant_entity_id = 'lock.other' WHERE id = 2"),
    ("entity_keeps_its_domain", "UPDATE entity SET home_assistant_entity_id = 'sensor.made_up' WHERE id = 5"),
    # The ingest rules.
    (
        "identifier_filter_rule_matched_value_limit",
        "INSERT INTO identifier_filter_rule (list_position, matched_property, matched_value, rule_action) VALUES (0, 'name', '', 'accept')",
    ),
    # The upgrade and the relay wizard.
    (
        "upgrade_note_note_type_form",
        "INSERT INTO upgrade_note (store_file_name, note_number, record_type, note_type) VALUES ('padspan_ha.made_up', 1, 'room_outline', 'Two rooms.')",
    ),
    ("relay_relay_type_words", RELAY + ") VALUES (1, 2, 'gate')"),
    (
        "relay_part_part_type_words",
        RELAY + ") VALUES (1, 2, 'momentary_opener')",
        "INSERT INTO relay_part (relay_id, part_type, home_assistant_id) VALUES (1, 'relay', 'a')",
    ),
    # The 3D house and the client.
    ("house_object_stairs_form_type_words", STAIRS + ", form_type) VALUES (1, 'straight', 'table')"),
    *[
        ("house_object_stairs_stairs_shape_form", STAIRS + f") VALUES (1, '{word}')")
        for word in ("", "Spiral", "two flights")
    ],
    ("house_object_stairs_stairs_style_form", STAIRS + ", stairs_style) VALUES (1, 'straight', 'Open')"),
    ("house_object_stairs_turn_direction_words", STAIRS + ", turn_direction) VALUES (1, 'straight', 'up')"),
    ("house_object_stairs_railing_sides_words", STAIRS + ", railing_sides) VALUES (1, 'straight', 'none')"),
    (
        "house_object_stairs_railing_style_words",
        STAIRS + ", railing_sides, railing_style) VALUES (1, 'straight', 'both', 'glass')",
    ),
    ("house_object_stairs_style_needs_railing", STAIRS + ", railing_style) VALUES (1, 'straight', 'single_bar')"),
    (
        "house_object_strip_shine_direction_words",
        "INSERT INTO house_object_strip (house_object_id, shine_direction) VALUES (1, 'left')",
    ),
    *[
        (
            f"house_object_{size}_limit",
            OBJECT
            + f", device_id) VALUES ('x', {', '.join('0' if size == s else '1' for s in ('width_m', 'depth_m', 'height_m'))}, 1)",
        )
        for size in ("width_m", "depth_m", "height_m")
    ],
    *[
        (f"furniture_model_{size}_limit", f"UPDATE furniture_model SET {size} = 0 WHERE id = 1")
        for size in ("width_m", "depth_m", "height_m")
    ],
    *[
        (f"furniture_model_{file}_sha256_form", f"UPDATE furniture_model SET {file}_sha256 = '{value}'")
        for file in ("model", "list_picture")
        for value in ("x", "G" * 64)
    ],
    (
        "house_object_shared_library_submission_id_limit",
        OBJECT + ", device_id, shared_library_submission_id) VALUES ('x', 1, 1, 1, 1, '')",
    ),
    *[
        ("house_object_alone_is_complete", f"UPDATE house_object SET {fact} = NULL WHERE id = 1")
        for fact in ("form_type", "width_m", "depth_m")
    ],
    ("house_object_alone_is_complete", OBJECT + ") VALUES ('x', 1, 1, 1)"),
    ("house_object_of_a_device_has_no_name", "INSERT INTO house_object (device_id, name) VALUES (1, 'Second name')"),
    (
        "house_object_library_item_fits_method",
        "UPDATE house_object SET shared_library_item_id = 'made-up-item', creation_method = 'photo' WHERE id = 1",
    ),
    ("house_object_represents_one_thing", OBJECT + ", device_id, scanner_id) VALUES ('x', 1, 1, 1, 1, 1)"),
    (
        "viewer_director_subject_references_one_thing",
        "INSERT INTO viewer_director_subject (list_position, trigger_event, person_id, device_id) VALUES (0, 'arrival', 1, 1)",
    ),
    (
        "viewer_director_subject_references_one_thing",
        "INSERT INTO viewer_director_subject (list_position, trigger_event) VALUES (0, 'arrival')",
    ),
    (
        "viewer_director_subject_trigger_fits_subject",
        "INSERT INTO viewer_director_subject (list_position, trigger_event, entity_id) VALUES (0, 'arrival', 1)",
    ),
    (
        "viewer_director_subject_trigger_fits_subject",
        "INSERT INTO viewer_director_subject (list_position, trigger_event, device_id) VALUES (0, 'entity_event', 1)",
    ),
    (
        "viewer_director_subject_camera_needs_entity",
        "INSERT INTO viewer_director_subject (list_position, trigger_event, device_id, camera_entity_id) VALUES (0, 'arrival', 1, 1)",
    ),
    (
        "viewer_director_subject_room_trigger_event_words",
        "INSERT INTO viewer_director_subject_room (viewer_director_subject_id, trigger_event, room_id) VALUES (1, 'arrival', 1)",
    ),
    (
        "viewer_director_subject_trigger_event_words",
        "INSERT INTO viewer_director_subject (list_position, person_id, trigger_event) VALUES (0, 1, 'departure')",
    ),
    *[
        ("client_notice_notice_id_form", f"INSERT INTO client_notice (notice_id, dismissed) VALUES ('{v}', 1)")
        for v in ("", "Guest tags")
    ],
    ("viewer_style_layer_layer_words", "INSERT INTO viewer_style_layer (viewer_style_id, layer) VALUES (1, 'alarms')"),
    ("viewer_style_saved_complete", "UPDATE viewer_style SET name = NULL"),
    ("viewer_style_view_needs_name", "UPDATE viewer_style SET name = NULL, list_position = NULL, viewer_view_id = 1"),
    ("viewer_style_weather_density_limit", "UPDATE viewer_style SET weather_density = 2"),
    ("viewer_style_fixed_sun_elevation_degrees_limit", "UPDATE viewer_style SET fixed_sun_elevation_degrees = 91"),
    ("viewer_view_saved_complete", "UPDATE viewer_view SET name = NULL"),
    ("viewer_view_list_position_limit", "UPDATE viewer_view SET list_position = -1"),
    *[
        ("viewer_view_target_complete", f"UPDATE viewer_view SET {column} = NULL")
        for column in ("camera_target_x_m", "camera_target_y_m", "camera_target_z_m", "visible_length_m")
    ],
    ("viewer_style_list_position_limit", "UPDATE viewer_style SET list_position = -1"),
    ("client_notice_states_something", "INSERT INTO client_notice (notice_id) VALUES ('guest_tags')"),
    (
        "client_notice_snooze_complete",
        "INSERT INTO client_notice (notice_id, snooze_count) VALUES ('floorplan_helper', 1)",
    ),
    (
        "client_notice_snooze_complete",
        "INSERT INTO client_notice (notice_id, dismissed, snoozed_until_ms) VALUES ('floorplan_helper', 1, 5)",
    ),
    (
        "client_notice_snooze_count_limit",
        "INSERT INTO client_notice (notice_id, snooze_count, snoozed_until_ms) VALUES ('floorplan_helper', -1, 5)",
    ),
    (
        "client_locate_carried_device_author_type_words",
        "INSERT INTO client_locate_carried_device (used_by, author_type, device_id) VALUES (1, 'ai', 1)",
    ),
    (
        "accuracy_calibration_score_outing_has_type",
        "INSERT INTO accuracy_calibration_score (vacuum_outing_id, test_moment, test_method, test_spot_count, correct_room_count) VALUES (1, 'before', 'nearest_points', 5, 5)",
    ),
    *[
        (
            "configuration_general_configuration_key_form",
            f"INSERT INTO configuration_general (configuration_key, value) VALUES ('{key}', 1)",
        )
        for key in ("", "Quiet", "quiet mode", "1st")
    ],
    *[
        (
            "configuration_general_value_is_one_value",
            f"INSERT INTO configuration_general (configuration_key, value) VALUES ('quiet_mode', {value})",
        )
        for value in ("x'00'", "''")
    ],
    ("calibration_walk_walk_type_words", "INSERT INTO calibration_walk (walk_type) VALUES ('garden')"),
    ("calibration_walk_room_fits_type", "INSERT INTO calibration_walk (walk_type) VALUES ('room')"),
    ("calibration_walk_room_fits_type", "INSERT INTO calibration_walk (walk_type, room_id) VALUES ('camera', 1)"),
    (
        "calibration_point_walk_fits_method",
        "INSERT INTO calibration_point (calibration_sender_id, x_m, y_m, measured_ms, creation_method) VALUES (1, 1, 1, 1, 'walk')",
    ),
    ("calibration_point_walk_fits_method", WALK, POINT + "calibration_walk_id) VALUES (1, 1, 1, 1, 'spot', 1)"),
    (
        "calibration_point_walk_has_the_room",
        WALK,
        POINT + "calibration_walk_id, stated_room_id) VALUES (1, 1, 1, 1, 'walk', 1, 1)",
    ),
    # The vacuums.
    (
        "accuracy_calibration_score_outing_type_words",
        "INSERT INTO accuracy_calibration_score (vacuum_outing_id, outing_type, test_moment, test_method, test_spot_count, correct_room_count) VALUES (1, 'full', 'before', 'nearest_points', 5, 5)",
    ),
    # The floorplan of a vacuum's map takes its floor and its placement from the map, and every other one has its own.
    (
        "floorplan_placement_fits_type",
        "UPDATE floorplan SET floorplan_type = 'vacuum_map', floor_id = NULL WHERE id = 1",
    ),
    *[
        ("floorplan_placement_fits_type", f"UPDATE floorplan SET {column} = NULL WHERE id = 1")
        for column in (
            "placed_origin_x_m",
            "placed_origin_y_m",
            "placed_width_m",
            "placed_depth_m",
            "placed_rotation_degrees",
            "placed_shear_degrees",
        )
    ],
    *[
        (
            "floorplan_vacuum_map_is_measured",
            f"INSERT INTO floorplan (name, floorplan_type, floorplan_image_id, {column}) VALUES ('x', 'vacuum_map', 1, {value})",
        )
        for column, value in (("floor_id, placement_is_provisional", "1, 0"), ("placement_is_provisional", "1"))
    ],
    ("floorplan_image_fits_type", "UPDATE floorplan SET floorplan_image_id = NULL WHERE id = 1"),
    (
        "floorplan_line_up_needs_measured_place",
        "UPDATE floorplan SET placement_is_provisional = 1, image_needs_line_up = 1 WHERE id = 1",
    ),
    (
        "floorplan_confirmed_scale_is_measured",
        "UPDATE floorplan SET placement_is_provisional = 0, image_needs_line_up = 1, scale_confirmed = 1 WHERE id = 1",
    ),
    *[
        ("floorplan_placed_shear_degrees_limit", f"UPDATE floorplan SET placed_shear_degrees = {value} WHERE id = 1")
        for value in (-90, 90, 270)
    ],
    *[
        ("floorplan_shown_part_has_area", f"UPDATE floorplan SET {part} WHERE id = 1")
        for part in (
            "shown_left_fraction = 0.6, shown_right_fraction = 0.6",
            "shown_top_fraction = 0.9, shown_bottom_fraction = 0.1",
        )
    ],
    *[
        (f"floorplan_shown_{edge}_fraction_limit", f"UPDATE floorplan SET shown_{edge}_fraction = {value} WHERE id = 1")
        for edge, value in (("left", -0.1), ("right", 1.1), ("top", -0.1), ("bottom", 1.1))
    ],
    (
        "floorplan_shown_part_needs_image",
        "UPDATE floorplan SET floorplan_type = 'blank', floorplan_image_id = NULL, shown_left_fraction = 0.1 WHERE id = 1",
    ),
    *[
        ("floorplan_image_fits_type", f"UPDATE floorplan SET floorplan_type = '{name}' WHERE id = 1")
        for name in ("blank", "starter_house")
    ],
    ("floorplan_vacuum_map_floorplan_type_words", MAP_IMAGE + ", floorplan_type) VALUES (1, 1, 0, 0, 5, 5, 'scan')"),
    ("floorplan_vacuum_map_map_width_m_limit", MAP_IMAGE + ") VALUES (1, 1, 0, 0, 0, 5)"),
    ("floorplan_vacuum_map_map_depth_m_limit", MAP_IMAGE + ") VALUES (1, 1, 0, 0, 5, 0)"),
    ("vacuum_entity_has_domain", "UPDATE vacuum SET entity_domain = 'vacuum' WHERE id = 1"),
    ("vacuum_accepted_run_driver_limit", "UPDATE vacuum SET accepted_run_driver = '' WHERE id = 1"),
    (
        "vacuum_beacon_program_failed_pause_needs_enabled",
        "INSERT INTO vacuum_beacon_program (vacuum_id, last_pause_not_resumed) VALUES (1, 1)",
    ),
    (
        "vacuum_beacon_program_enabled_has_no_disabled_reason",
        "INSERT INTO vacuum_beacon_program (vacuum_id, enabled, disabled_reason) VALUES (1, 1, 'first_pause')",
    ),
    ("vacuum_map_backup_complete", "UPDATE vacuum_map SET manufacturer_backup_id = 'x' WHERE id = 1"),
    ("vacuum_map_placement_line_up_method_words", LINE_UP + ") VALUES (1, 1, 0, 0, 0, 0, 'guess', 5)"),
    ("vacuum_map_placement_fit_complete", LINE_UP + ", fit_fraction) VALUES (1, 1, 0, 0, 0, 0, 'fit', 5, 0.9)"),
    (
        "vacuum_preset_room_references_one_thing",
        "INSERT INTO vacuum_preset_room (vacuum_preset_id, vacuum_id, list_position) VALUES (1, 1, 0)",
    ),
    (
        "vacuum_preset_room_references_one_thing",
        "INSERT INTO vacuum_preset_room (vacuum_preset_id, vacuum_id, list_position, room_id, vacuum_segment_id) VALUES (1, 1, 0, 1, 1)",
    ),
    ("vacuum_outing_outing_type_words", OUTING + ", outing_type) VALUES (1, 5, 6, 'idle', 0, 'job')"),
    (
        "vacuum_calibration_points_influence_words",
        "UPDATE vacuum SET calibration_points_influence = 'heavy' WHERE id = 1",
    ),
    (
        "vacuum_outing_calibration_points_influence_words",
        OUTING + ", calibration_points_influence) VALUES (1, 5, 6, 'idle', 0, 'off')",
    ),
    ("vacuum_outing_end_has_reason", OUTING + ") VALUES (1, 5, 6, NULL, 0)"),
    ("vacuum_outing_ends_after_its_start", OUTING + ") VALUES (1, 5, 4, 'idle', 0)"),
    ("vacuum_outing_failure_has_code", OUTING + ") VALUES (1, 5, 6, 'failed', 0)"),
    ("vacuum_outing_failure_has_code", OUTING + ", failure_code) VALUES (1, 5, NULL, NULL, 0, 'unreachable')"),
    ("vacuum_outing_tag_end_needs_fall", OUTING + ") VALUES (1, 5, 6, 'tag_fell_off', 0)"),
    (
        "vacuum_outing_home_command_needs_run",
        OUTING + ", outing_type, home_command_failed) VALUES (1, 5, 6, 'docked', 0, 'full', 1)",
    ),
    (
        "vacuum_outing_targets_need_run",
        OUTING + ", outing_type, target_count) VALUES (1, 5, 6, 'finished', 0, 'target', 3)",
    ),
    (
        "vacuum_outing_targets_need_run",
        OUTING + ", outing_type, target_count, unreached_target_count) VALUES (1, 5, 6, 'docked', 0, 'full', 3, 0)",
    ),
    (
        "vacuum_outing_targets_need_run",
        OUTING + ", target_count, unreached_target_count) VALUES (1, 5, 6, 'docked', 0, 3, 0)",
    ),
    (
        "vacuum_outing_unreached_target_count_limit",
        OUTING + ", outing_type, target_count, unreached_target_count) VALUES (1, 5, 6, 'finished', 0, 'target', 3, 4)",
    ),
    ("vacuum_outing_pause_needs_running_outing", OUTING + ", pause_ordered_ms) VALUES (1, 5, 6, 'idle', 0, 5)"),
    ("vacuum_in_use_can_be_reached", "UPDATE vacuum SET network_address = NULL WHERE id = 1"),
    ("vacuum_network_address_form", "UPDATE vacuum SET network_address = 'user@vacuum' WHERE id = 1"),
    ("vacuum_entity_domain_words", "UPDATE vacuum SET entity_domain = 'light' WHERE id = 1"),
    ("vacuum_outing_placement_check_words", OUTING + ", placement_check) VALUES (1, 5, 6, 'idle', 0, 'ok')"),
    ("vacuum_standstill_place_needs_map", STILL + ", map_x_m, map_y_m) VALUES (1, 1, 'still', 1, 1)"),
    (
        "vacuum_error_stop_outcome_words",
        "INSERT INTO vacuum_error_stop (vacuum_id, stopped_ms, outcome) VALUES (1, 5, 'going')",
    ),
    (
        "vacuum_wifi_signal_strength_access_point_bssid_form",
        "INSERT INTO vacuum_wifi_signal_strength (vacuum_id, measured_ms, connection_state, vacuum_standstill_id, access_point_bssid) VALUES (1, 1, 'connected', 1, '5a:5a:5a:00:00:0f')",
    ),
    ("vacuum_wifi_signal_strength_has_one_place", WIFI + "NULL, NULL, NULL, NULL)"),
    ("vacuum_wifi_signal_strength_has_one_place", WIFI + "1, 1, 2, 2)"),
    ("vacuum_wifi_signal_strength_place_complete", WIFI + "NULL, NULL, 2, 2)"),
    ("accuracy_finding_answer_references_its_scanner", ANSWER + ") VALUES ('ignore', 'scanner_silent')"),
    ("accuracy_finding_answer_references_its_point", ANSWER + ") VALUES ('right', 'point_contradicted')"),
    (
        "accuracy_finding_answer_references_its_point",
        ANSWER + ", calibration_point_id) VALUES ('right', 'point_contradicted', 1)",
    ),
    ("accuracy_finding_answer_references_its_door", ANSWER + ") VALUES ('ignore', 'unused_door')"),
    ("accuracy_finding_answer_references_its_rooms", ANSWER + ", room_id) VALUES ('ignore', 'open_edge', 1)"),
    ("accuracy_finding_answer_references_its_rooms", ANSWER + ") VALUES ('ignore', 'points_in_other_room')"),
    ("accuracy_finding_answer_has_its_place", ANSWER + ", x_m, y_m) VALUES ('ignore', 'floor_past_room', 1, 1)"),
    (
        "accuracy_finding_answer_has_its_place",
        ANSWER + ", room_id, other_room_id) VALUES ('built_wall', 'doorway', 1, 2)",
    ),
    *[
        ("accuracy_finding_answer_fits_the_question", ANSWER + f", scanner_id) VALUES ('{answer}', '{finding}', 1)")
        for answer, finding in (
            ("built_wall", "scanner_weak"),
            ("right", "scanner_weak"),
            ("built_wall", "scanner_misplaced"),
        )
    ],
    ("vacuum_standstill_place_complete", STILL + ", vacuum_map_id, map_x_m) VALUES (1, 1, 'still', 1, 1)"),
    ("vacuum_standstill_times_in_order", STILL + ", start_ms, end_ms) VALUES (1, 1, 'still', 4, 3)"),
    ("vacuum_standstill_place_choice_needs_pause", STILL + ", place_choice_reason) VALUES (1, 1, 'still', 'probe')"),
    ("vacuum_standstill_check_needs_no_outing", STILL + ", placement_check) VALUES (1, 1, 'still', 'fits')"),
    ("vacuum_standstill_alarm_needs_dock", STILL + ", tag_fell_off_alarm) VALUES (1, 1, 'still', 0)"),
    ("vacuum_standstill_no_outing_only_at_dock", STILL + ") VALUES (1, NULL, 'still')"),
    ("calibration_room_offset_offset_and_state", OFFSET + ") VALUES (1, 1, 1, 1, 1, 0.5, 'ready')"),
    (
        "calibration_room_offset_limited_needs_offset",
        OFFSET + ", offset_limited) VALUES (1, 1, 1, 1, 1, 0.5, 'close', 1)",
    ),
    ("house_object_creation_method_words", "UPDATE house_object SET creation_method = 'found' WHERE id = 1"),
    (
        "identifier_identity_resolving_key_creation_method_words",
        KEY + "creation_method) VALUES ('" + "0" * 32 + "', 1, 'Phone', 'post')",
    ),
    (
        "calibration_room_offset_batch_standstills_sha256_form",
        "UPDATE calibration_room_offset_batch SET standstills_sha256 = 'x' WHERE id = 1",
    ),
]


def _guards(db: sqlite3.Connection) -> dict[str, str]:
    """The message of each trigger that refuses a statement, by the trigger's name."""
    found = {
        name: re.findall(r"RAISE\(ABORT, '([^']*)'\)", sql)
        for name, sql in db.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger'")
    }
    return {name: message for name, messages in found.items() for message in messages}


@pytest.fixture(scope="module")
def house():
    db = new_database()
    for statement in BASE:
        db.execute(statement)
    yield db
    db.close()


@pytest.mark.parametrize(
    ("rule", "statements"), [(name, statements) for name, *statements in CASES], ids=[case[0] for case in CASES]
)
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


def test_a_table_for_one_type_of_its_parent_refuses_each_other_type(house) -> None:
    house.execute("SAVEPOINT types")
    house.execute(
        "INSERT INTO viewer_director_subject (id, list_position, person_id, trigger_event) VALUES (1, 0, 1, 'arrival')"
    )
    for statement in (
        "INSERT INTO viewer_director_subject_room (viewer_director_subject_id, room_id) VALUES (1, 1)",
        "INSERT INTO accuracy_calibration_score (vacuum_outing_id, outing_type, test_moment, test_method, test_spot_count, correct_room_count) VALUES (1, 'target', 'before', 'nearest_points', 5, 5)",
        STAIRS + ") VALUES (1, 'straight')",
        MAP_IMAGE + ") VALUES (1, 1, 0, 0, 5, 5)",
    ):
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY constraint failed"):
            house.execute(statement)
    house.execute("ROLLBACK TO types")
    house.execute("RELEASE types")


def test_a_comment_names_no_value_that_its_column_refuses() -> None:
    text = SCHEMA.read_text(encoding="utf-8")
    values: dict[str, set[str]] = {}
    for column, words in re.findall(r"\b(\w+) IN \(('.*?)\)", text, re.S):
        values.setdefault(column, set()).update(re.findall(r"'([^']+)'", words))
    # A value beside the name of its column, in any comment.
    said = re.findall(
        r"`(?:\w+\.)?(\w+)`(?: has the word| with the word| is)? '([a-z0-9_]+)'", re.sub(r"\n *-- *", " ", text)
    )
    assert len(said) >= 3
    assert [(column, value) for column, value in said if value not in values.get(column, ())] == []
    # A value in the comment above its column.
    for note, column, rule in re.findall(r"((?:^    --.*\n)+)    (\w+) +TEXT(.*(?:\n {8,}.*)*)", text, re.M):
        if f"{column} IN (" in rule:
            assert set(re.findall(r"(?<!\w)'([a-z0-9_]+)'", note)) <= values[column], column


def test_the_table_of_the_retention_holds_each_limit_that_a_comment_names() -> None:
    script = SCHEMA.read_text(encoding="utf-8")
    retention = script.partition("--   How long the engine keeps rows, and what a snapshot holds.")[2].partition(
        "--     The engine never deletes a row of"
    )[0]
    limits = {}
    for comment, table in re.findall(r"((?:^--[^\n]*\n)+)CREATE TABLE (\w+)", script, re.M):
        if found := re.findall(r"newest (\d+)", re.sub(r"\n--", "", comment)):
            limits[table] = set(found)
    assert len(limits) >= 5
    for table, numbers in limits.items():
        rows = re.search(rf"^--       {table}\b.*\n(?:--        .*\n)*", retention, re.M)
        assert rows, f"the table of the retention lacks {table}"
        assert numbers <= set(re.findall(r"newest (\d+)", rows[0])), table


def test_each_json_text_is_in_the_list_of_the_scripts_head(house) -> None:
    # A new fact gets a column or rows. A JSON text needs a reason, and the head of the script gives it.
    tables = dict(house.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'"))
    found = {(table, column) for table, sql in tables.items() for column in re.findall(r"json_valid\((\w+)\)", sql)}
    assert found == {
        ("configuration_change", "row_key"),
        ("floorplan_ai_read", "ai_answer"),
        ("light_wled_original_sync", "sync_configuration"),
        ("light_wled_saved_state", "saved_state"),
        ("light_wled_saved_state", "led_setup"),
        ("vacuum_map_read", "map_data"),
        ("house_object", "parameters"),
        ("house_object", "details"),
    }


def test_a_word_from_an_open_list_has_one_form_and_no_limit_on_its_length() -> None:
    # No fact says how long a word of a later version is, so a number would be a guess.
    columns = re.findall(
        r"((?:^    --.*\n)+)    (\w+) +TEXT(.*(?:\n {8,}.*)*)", SCHEMA.read_text(encoding="utf-8"), re.M
    )
    words = [(column, rule) for note, column, rule in columns if "list is open" in re.sub(r"\s*\n *-- *", " ", note)]
    assert len(words) >= 8
    assert [
        column
        for column, rule in words
        if f"CHECK ({column} GLOB '[a-z]*' AND {column} NOT GLOB '*[^a-z0-9_]*')" not in rule
    ] == []


def test_an_id_or_a_path_of_another_system_is_never_too_long(house) -> None:
    # A cut id is another id, and nothing proves how long one of them can be.
    house.execute("SAVEPOINT one_case")
    long = "a" * 5000
    for table, column in (
        ("furniture_model", "library_model_id"),
        ("scanner", "feed_source_id"),
        ("vacuum_map", "manufacturer_map_id"),
        ("room", "home_assistant_area_id"),
        ("vacuum_segment", "manufacturer_segment_id"),
    ):
        house.execute(f"UPDATE {table} SET {column} = ? WHERE id = 1", (long,))
        assert house.execute(f"SELECT {column} FROM {table} WHERE id = 1").fetchone() == (long,)
    house.execute("ROLLBACK TO one_case")
    house.execute("RELEASE one_case")


def test_each_quantity_has_one_unit(house) -> None:
    # An angle is in degrees, a share is a fraction from 0 to 1, a length is in meters, and a time of day is in minutes.
    other = {
        "radians",
        "percent",
        "percentage",
        "pct",
        "cm",
        "mm",
        "feet",
        "inches",
        "seconds",
        "minutes",
        "hours",
        "hour",
        "days",
        "mireds",
    }
    columns = [
        (table, column[1])
        for (table,) in house.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        for column in house.execute(f"PRAGMA table_info({table})")
    ]
    assert [(table, column) for table, column in columns if column.rsplit("_", 1)[-1] in other] == []


def test_each_table_rule_and_each_guard_of_the_database_has_a_case(house) -> None:
    rules = set(_guards(house))
    for (sql,) in house.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"):
        # A rule of a whole table is on a line of its own. A rule of one column follows the column.
        rules.update(re.findall(r"^    CONSTRAINT (\w+)", sql, re.M))
    assert len(rules) > 50, "the test found too few rules to prove anything"
    assert sorted(rules - {case[0] for case in CASES}) == []
