# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""What a delete of one row may take along by a link (storage/schema.sql, docs/04_DATABASE.md 4.5.4).

A row that goes along goes with no word, so somebody judged each line of the two lists. A new link of this kind fails the
test until its line is here.
"""
from __future__ import annotations

import re

from schema_db import new_database

# For each table: the links whose rows go with its row. Each one is a part of a thing that only a person deletes, or a result
# that the engine makes again. The engine itself deletes a device, an address, an entity and an old act, so a person's work
# and a measured history below one of these is not in the list, and neither is anything below a person.
TAKEN = {
    "undo_act": "undo_act_change.undo_act_id undo_act_floorplan_placement.undo_act_id",
    "floor": "learning_floor_attenuation.home_floor_id learning_floor_attenuation.other_floor_id robovac_reached_cell.floor_id",
    "room": (
        "learning_room_fingerprint.room_id learning_room_neighbour.neighbour_room_id learning_room_neighbour.room_id learning_room_transition.from_room_id "
        "learning_room_transition.to_room_id robovac_room_offset.room_id room_wall.room_id undo_act_change.room_id"
    ),
    "floorplan": (
        "floorplan_ai_read.floorplan_id floorplan_ai_suggestion.floorplan_id floorplan_extension.floorplan_id floorplan_file.floorplan_id+floorplan_type "
        "floorplan_helper_progress.floorplan_id floorplan_image.floorplan_id floorplan_reference_measurement.floorplan_id+placement_is_provisional "
        "floorplan_tie_in.floorplan_id floorplan_tie_in.reference_floorplan_id undo_act.corrected_floorplan_id undo_act.target_floorplan_id "
        "undo_act_floorplan_placement.floorplan_id"
    ),
    "floorplan_file": "floorplan_file_piece.floorplan_id floorplan_file_room.floorplan_id floorplan_file_wall_end.floorplan_id",
    "floorplan_file_room": "floorplan_file_room_corner.floorplan_id+file_room_number",
    "floorplan_file_piece": "house3d_recipe.file_floorplan_id+file_piece_number",
    "floorplan_ai_session": "floorplan_ai_read.floorplan_ai_session_id undo_act.floorplan_ai_session_id",
    "floor_barrier": (
        "floor_barrier_door.floor_barrier_id+barrier_type floor_barrier_point.floor_barrier_id+barrier_type robovac_finding_answer.floor_barrier_id "
        "undo_act_change.floor_barrier_id"
    ),
    "device": (
        "identifier_address_guess.device_id identifier_address_question.device_id identifier_address_refusal.device_id identifier_eddystone.device_id "
        "identifier_entity.device_id identifier_ibeacon_device.device_id undo_act_change.device_id"
    ),
    "device_alert": "device_alert_room.device_id",
    "identifier_address": "identifier_address_guess.identifier_address_id identifier_address_payload.identifier_address_id identifier_address_question.identifier_address_id",
    "identifier_ibeacon": "identifier_ibeacon_device.identifier_ibeacon_id",
    "receiver": "calibration_radio_receiver_line.receiver_id learning_room_fingerprint.receiver_id robovac_finding_answer.receiver_id undo_act_change.receiver_id",
    "entity": "undo_act_change.entity_id",
    "entity_light_run": "entity_light_run_point.entity_id",
    "house_preset": "house_preset_entity.house_preset_id",
    "light_room_rule": "light_room_rule_entity.room_id",
    "light_power_team": "light_power_team_day_end.light_power_team_id light_power_team_light.light_power_team_id light_power_team_weekday_time.light_power_team_id",
    "light_wled": "light_wled_look.light_wled_id",
    "relay_build": "relay_build_part.relay_build_id relay_build_relay.relay_build_id+build_type",
    "calibration_sender": "calibration_radio_sender_level.calibration_sender_id",
    "calibration_point": "calibration_accuracy_test_point.calibration_point_id calibration_receiver_level.calibration_point_id undo_act_change.calibration_point_id",
    "calibration_accuracy_test": "calibration_accuracy_test_point.calibration_accuracy_test_id",
    "calibration_radio_model": "calibration_radio_receiver_line.calibration_radio_model_id calibration_radio_sender_level.calibration_radio_model_id",
    "history_heard_span": "history_heard_span_receiver.identifier_address_id+start_ms",
    "capture_session": "capture_device.capture_session_id capture_input_change.capture_session_id capture_truth_span.capture_session_id",
    "capture_device": "capture_device_address.capture_device_id capture_device_location.capture_device_id capture_truth_span.capture_device_id+capture_session_id",
    "capture_device_address": "capture_rssi_report.capture_device_address_id",
    "accuracy_score_day": "accuracy_score_day_room.known_place_type+day_start_ms",
    "subzone": "subzone_corner.subzone_id undo_act_change.subzone_id",
    "guest_stay": "guest_stay_alert.guest_stay_id guest_stay_off_limits_room.guest_stay_id guest_stay_room_time.guest_stay_id",
    "house3d_model": "house3d_model_file.house3d_model_id",
    "house3d_piece": "house3d_recipe.house3d_piece_id undo_act_change.house3d_piece_id",
    "house3d_director_subject": "house3d_director_subject_room.house3d_director_subject_id",
    "robovac": "robovac_preset.robovac_id robovac_tag_alarm.robovac_id robovac_wifi_report.robovac_id",
    "robovac_map": "robovac_map_read.robovac_map_id robovac_reached_cell.seeded_from_robovac_map_id",
    "robovac_preset": "robovac_preset_room.robovac_preset_id",
    "robovac_outing": (
        "robovac_outing_accuracy.robovac_outing_id robovac_outing_error_stop.robovac_outing_id robovac_outing_room.robovac_outing_id "
        "robovac_outing_track.robovac_outing_id"
    ),
    "robovac_room_offset_batch": "robovac_room_offset.robovac_room_offset_batch_id",
    "upgrade_store_file": "upgrade_omission.store_file_name",
}

# For each table: the links that become empty. Each such row stays true without the link.
EMPTIED = {
    "undo_act": "floorplan_reference_measurement.undo_act_id robovac_finding_answer.undo_act_id",
    "room": "robovac_tag_alarm.room_id",
    "floorplan": "robovac_map.floorplan_id+floorplan_type undo_act_change.before_drawn_on_floorplan_id",
    "floorplan_ai_session": "floorplan_ai_suggestion.floorplan_ai_session_id",
    "floorplan_ai_suggestion": "floorplan_ai_suggestion.stairs_suggestion_id",
    "device": "calibration_sender.device_id capture_device.device_id guest_stay.device_id receiver.device_id",
    "entity": "floorplan_ai_suggestion.entity_id",
    "house3d_piece": "floorplan_ai_suggestion.house3d_piece_id subzone.house3d_piece_id",
    "robovac_preset": "robovac_outing.robovac_preset_id",
}


def _links(action: str) -> dict[str, list[str]]:
    """For each table, each link to it with this action at a delete."""
    db = new_database()
    found: dict[str, dict[tuple[str, int], list[str]]] = {}
    for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'").fetchall():
        for number, _seq, parent, column, _to, _update, at_delete, _match in db.execute(f"PRAGMA foreign_key_list({table})"):
            if at_delete == action:
                found.setdefault(parent, {}).setdefault((table, number), []).append(column)
    return {parent: sorted(f"{table}.{'+'.join(columns)}" for (table, _number), columns in rows.items()) for parent, rows in found.items()}


def test_a_delete_takes_no_other_row_along_than_the_listed_ones() -> None:
    assert _links("CASCADE") == {parent: words.split() for parent, words in TAKEN.items()}


def test_a_delete_empties_no_other_link_than_the_listed_ones() -> None:
    assert _links("SET NULL") == {parent: words.split() for parent, words in EMPTIED.items()}


def test_each_link_names_what_it_does_at_a_delete() -> None:
    assert _links("NO ACTION") == {} == _links("SET DEFAULT")


def test_no_trigger_deletes_or_changes_a_persons_work() -> None:
    triggers = " ".join(sql for (sql,) in new_database().execute("SELECT sql FROM sqlite_master WHERE type = 'trigger'"))
    # A guess and an identity with no proof are results of the engine's own.
    assert sorted(re.findall(r"DELETE FROM (\w+)", triggers)) == ["identifier_address_guess", "identifier_ibeacon"]
    assert "UPDATE " not in triggers.replace("AFTER UPDATE ", "")
