# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Which rows a delete may also delete or clear by a foreign key (storage/schema.sql, docs/04_DATABASE.md 4.5.4).

Such a delete says no word, so somebody judged each line of the two lists. A new foreign key of this kind fails the test
until its line is here.
"""
from __future__ import annotations

import re

from schema_db import new_database

# For each table: the foreign keys whose rows a delete of its row also deletes. Each one is a part of a thing that only a
# person deletes, or a result that the engine computes again, or an answer about a thing that says nothing without it. The engine itself deletes a device, an address, an entity and an
# old act, so a person's work and a measured history below one of these is not in the list, and neither is anything below a
# person.
DELETED = {
    "configuration_act": "configuration_change.configuration_act_id",
    "configuration_change": "configuration_change_value.configuration_change_id",
    "room": "accuracy_finding_answer.other_room_id accuracy_finding_answer.room_id room_corner.room_id vacuum_room_offset.room_id",
    "floor": "accuracy_finding_answer.floor_id",
    "floorplan": (
        "floorplan_ai_question.floorplan_id floorplan_ai_question.other_floorplan_id floorplan_ai_read.floorplan_id "
        "floorplan_ai_suggestion.floorplan_id floorplan_file.floorplan_id+floorplan_type "
        "floorplan_known_length.floorplan_id+placement_is_provisional"
    ),
    "floorplan_file": "floorplan_file_omitted_part.floorplan_id floorplan_file_piece.floorplan_id+floorplan_type floorplan_file_room.floorplan_id floorplan_file_wall_end.floorplan_id",
    "floorplan_file_room": "floorplan_file_room_corner.floorplan_id+file_room_number",
    "floorplan_file_piece": "thing_form.file_floorplan_id+file_piece_number",
    "floorplan_ai_session": "floorplan_ai_question.floorplan_ai_session_id+session_type floorplan_ai_read.floorplan_ai_session_id",
    "floorplan_ai_question": "floorplan_ai_question_point.floorplan_ai_session_id+question_number",
    "floorplan_ai_suggestion": (
        "floorplan_ai_suggestion_placement.floorplan_ai_suggestion_id+suggestion_type floorplan_ai_suggestion_point.floorplan_ai_suggestion_id+suggestion_type "
        "floorplan_ai_suggestion_stairs.floorplan_ai_suggestion_id+suggestion_type"
    ),
    "building_element": (
        "accuracy_finding_answer.building_element_id building_element_door.building_element_id+building_element_type building_element_entity.building_element_id+building_element_type "
        "building_element_point.building_element_id+building_element_type"
    ),
    "device": (
        "identifier_address_guess.device_id identifier_address_question.device_id identifier_address_refusal.device_id "
        "identifier_advertised_identity_device.device_id identifier_entity.device_id"
    ),
    "device_notification_rule": "device_notification_rule_room.device_id",
    "identifier_address": "identifier_address_guess.identifier_address_id identifier_address_payload.identifier_address_id identifier_address_question.identifier_address_id",
    "identifier_advertised_identity": "identifier_advertised_identity_device.identifier_advertised_identity_id",
    "scanner": "accuracy_finding_answer.scanner_id calibration_radio_scanner_line.scanner_id",
    "person": "person_figure.person_id",
    "entity_light_strip": "entity_light_strip_point.entity_id",
    "house_scene": "house_scene_fan.house_scene_id house_scene_light.house_scene_id",
    "light_room_rule": "light_room_rule_entity.room_id",
    "light_day_curve": "light_day_curve_sun_event.light_day_curve_id",
    "light_group": (
        "light_group_bedtime.light_group_id light_group_member.light_group_id "
        "light_group_wake_up.light_group_id"
    ),
    "light_group_wake_up": "light_group_wake_up_weekday.light_group_id",
    "light_group_bedtime": "light_group_bedtime_weekday.light_group_id",
    "light_wled": "light_wled_original_sync.light_wled_id light_wled_state.light_wled_id",
    "relay_build": "relay_build_part.relay_build_id",
    "calibration_sender": "calibration_radio_sender_signal_strength.calibration_sender_id",
    "calibration_point": "accuracy_finding_answer.calibration_point_id accuracy_test_point.calibration_point_id calibration_point_signal_strength.calibration_point_id",
    "calibration_radio_model": "calibration_radio_scanner_line.calibration_radio_model_id calibration_radio_sender_signal_strength.calibration_radio_model_id",
    "history_heard_span": "history_heard_span_scanner.identifier_address_id+start_ms",
    "capture": "capture_device.capture_id capture_input_change.capture_id capture_statement.capture_id",
    "capture_device": "capture_device_address.capture_device_id capture_device_location.capture_device_id capture_statement.capture_device_id+capture_id",
    "capture_device_address": "capture_rssi_report.capture_device_address_id",
    "subzone": "subzone_corner.subzone_id",
    "guest_stay": "guest_stay_earlier_total.guest_stay_id guest_stay_off_limits_room.guest_stay_id guest_stay_room.guest_stay_id",
    "guest_stay_room": "guest_stay_notification.guest_stay_room_id",
    "guest_stay_earlier_total": "guest_stay_earlier_total_room.guest_stay_id",
    "furniture_model": "furniture_model_file.furniture_model_id furniture_model_rotation.furniture_model_id",
    "furniture_piece": "thing_form.furniture_piece_id",
    "thing_form": "thing_form_color.thing_form_id",
    "viewer_director_subject": "viewer_director_subject_room.viewer_director_subject_id+trigger_event",
    "vacuum": "vacuum_beacon_program.vacuum_id vacuum_error_stop.vacuum_id vacuum_preset.vacuum_id vacuum_tag_alarm.vacuum_id vacuum_wifi_signal_strength.vacuum_id",
    "vacuum_map": "vacuum_map_read.vacuum_map_id",
    "vacuum_preset": "vacuum_preset_room.vacuum_preset_id+vacuum_id",
    "vacuum_outing": "accuracy_calibration_score.vacuum_outing_id+outing_type vacuum_outing_track.vacuum_outing_id",
    "vacuum_room_offset_batch": "vacuum_room_offset.vacuum_room_offset_batch_id",
    "upgrade_store_file": "upgrade_note.store_file_name",
}

# For each table: the foreign keys that a delete of its row clears. Each such row is true without the reference.
CLEARED = {
    "configuration_act": "configuration_act.first_act_id configuration_act.undoes_act_id floorplan_ai_session.first_act_id",
    "room": "vacuum_error_stop.room_id vacuum_tag_alarm.room_id",
    "floorplan": "vacuum_map.floorplan_id+floorplan_type",
    "floorplan_ai_session": "floorplan_ai_suggestion.floorplan_ai_session_id",
    "floorplan_ai_suggestion": "floorplan_ai_suggestion.stairs_suggestion_id",
    "device": "calibration_sender.device_id capture_device.device_id guest_stay.device_id scanner.device_id",
    "entity": "floorplan_ai_suggestion.entity_id",
    "building_element": "floorplan_ai_suggestion.building_element_id",
    "person": "device.person_id",
    "furniture_piece": "entity_light_strip.furniture_piece_id floorplan_ai_suggestion.furniture_piece_id subzone.furniture_piece_id",
    "vacuum_preset": "vacuum_outing.vacuum_preset_id",
    "viewer_view": "viewer_appearance.viewer_view_id",
}


def _foreign_keys(action: str) -> dict[str, list[str]]:
    """For each table, each foreign key to it with this action at a delete."""
    db = new_database()
    found: dict[str, dict[tuple[str, int], list[str]]] = {}
    for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'").fetchall():
        for number, _seq, parent, column, _to, _update, at_delete, _match in db.execute(f"PRAGMA foreign_key_list({table})"):
            if at_delete == action:
                found.setdefault(parent, {}).setdefault((table, number), []).append(column)
    return {parent: sorted(f"{table}.{'+'.join(columns)}" for (table, _number), columns in rows.items()) for parent, rows in found.items()}


def test_a_delete_deletes_no_other_row_than_the_listed_ones() -> None:
    assert _foreign_keys("CASCADE") == {parent: words.split() for parent, words in DELETED.items()}


def test_a_delete_clears_no_other_foreign_key_than_the_listed_ones() -> None:
    assert _foreign_keys("SET NULL") == {parent: words.split() for parent, words in CLEARED.items()}


def test_each_foreign_key_says_what_it_does_at_a_delete() -> None:
    assert _foreign_keys("NO ACTION") == {} == _foreign_keys("SET DEFAULT")


def test_no_trigger_deletes_or_updates_a_persons_work() -> None:
    triggers = " ".join(sql for (sql,) in new_database().execute("SELECT sql FROM sqlite_master WHERE type = 'trigger'"))
    # A guess and an identity with no proof are results of the engine's own.
    assert sorted(re.findall(r"DELETE FROM (\w+)", triggers)) == ["identifier_address_guess"]
    assert "UPDATE " not in triggers.replace("AFTER UPDATE ", "")
