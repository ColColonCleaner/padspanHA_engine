# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How each choice for the whole house is upgraded (docs/07_UPGRADE.md, 7.4, and docs/reference/CONFIGURATION.md).

The pre-engine version kept every choice in the store file `padspan_ha.settings`, with the defaults among them. A choice
gets a row here only when it differs from the new default, because the old file cannot say whether a person chose it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from .configuration_keys import KEYS, Value
from .upgrade_notes import Notes

STORE = "padspan_ha.settings"
PAGES = ("devices", "bluetooth", "presence", "monitor", "qa", "sandbox")
MESSAGE_PARTS = {
    "comings": "morning_message_has_arrivals",
    "guests": "morning_message_has_guests",
    "empty_rooms": "morning_message_has_empty_rooms",
    "lights": "morning_message_has_lights",
    "energy": "morning_message_has_energy",
}
PURPOSES = {
    "whole_house": "purpose_whole_house",
    "presence": "purpose_presence",
    "plan": "purpose_floorplan",
    "lights": "purpose_lights",
}

# A conversion gives the new value. None: the home has no such choice, and the key gets no row.
Convert = Callable[[Any], Value | None]


class NotReadable(ValueError):
    """The old value has a form that no rule here knows."""


def _mark(value: Any) -> int:
    if not isinstance(value, bool):
        raise NotReadable
    return int(value)


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise NotReadable
    return value


def _times(factor: float) -> Convert:
    """A number in another unit. 0 stays 0."""
    return lambda value: _number(value) * factor


def _off_at_zero(factor: float) -> Convert:
    """The same, where 0 meant that the person set no limit."""
    return lambda value: _number(value) * factor or None


def _per(divisor: float) -> Convert:
    """A number that was a percentage or another multiple. A division gives the nearest number, and a factor does not."""
    return lambda value: _number(value) / divisor


def _word(words: Mapping[Any, str]) -> Convert:
    def _convert(value: Any) -> str:
        if not isinstance(value, (str, bool)) or value not in words:
            raise NotReadable
        return words[value]

    return _convert


def _text(value: Any) -> str | None:
    if not isinstance(value, str):
        raise NotReadable
    return value or None


def _minute_of_day(value: Any) -> int | None:
    """A time such as `08:00`, in minutes after midnight."""
    if value in ("", None):
        return None
    hour, separator, minute = value.partition(":") if isinstance(value, str) else ("", "", "")
    if not separator or not hour.isdecimal() or not minute.isdecimal() or int(hour) > 23 or int(minute) > 59:
        raise NotReadable
    return int(hour) * 60 + int(minute)


def _seconds_as_ms(value: Any) -> int | None:
    """A time in seconds since 1970. 0 and null meant that there is none."""
    return round(_number(value) * 1000) or None if value is not None else None


def _old_default_solve_interval(value: Any) -> float | None:
    """5s was the old default, so a home with 5s gets the new one (CONVERSION_PLAN.md, D13)."""
    return None if value == 5 else _number(value)


def _same(*names: str) -> dict[str, tuple[str, Convert]]:
    """Marks, by the old key and the new one in each pair."""
    return {old: (new, _mark) for old, _, new in (name.partition(" ") for name in names)}


# Each old key that gives one new key: the new key, and how its value is converted.
ONE_TO_ONE: dict[str, tuple[str, Convert]] = {
    **_same(
        "espresense_mqtt_enabled espresense_enabled",
        "tasmota_ble_enabled tasmota_enabled",
        "ripple_enabled ripple_enabled",
        "bermuda_ignore bermuda_devices_ignored",
        "aggressive_ble_reseed scanner_list_always_5s",
        "receiver_beacons scanner_beacons_enabled",
        "mac_rotation_bridging device_address_rotation_enabled",
        "apple_auto_classify device_apple_type_enabled",
        "walk_to_identify_enabled device_identify_by_walk_enabled",
        "quiet_mode device_unidentified_hidden",
        "low_memory_mode low_memory_mode_enabled",
        "positioning_pick_better solver_picks_better_method",
        "positioning_unsure solver_unsure_rooms_marked",
        "positioning_sensor_fusion solver_motion_sensors_enabled",
        "positioning_stay_put solver_still_devices_held",
        "positioning_floor_choice solver_floor_by_calibration_enabled",
        "positioning_room_floor solver_floor_by_loudest_scanner_enabled",
        "positioning_signal_map solver_signal_map_enabled",
        "adaptive_learning_enabled learning_enabled",
        "adaptive_floor_detection learning_floor_loss_enabled",
        "calibration_room_walk calibration_walk_enabled",
        "beacon_auto_calibrate calibration_stationary_beacon_points_enabled",
        "beacon_profiling_enabled calibration_beacon_report_enabled",
        "guest_tags_enabled guest_tags_enabled",
        "occupancy_hybrid_enabled occupancy_sensors_enabled",
        "forensics_enabled identifier_heard_span_enabled",
        "rssi_capture_enabled capture_enabled",
        "emergency_notify alarm_substitute_phone_enabled",
        "tell_enabled announcement_enabled",
        "ha_entity_tracker_enabled home_assistant_tracker_enabled",
        "ha_entity_area_enabled home_assistant_room_sensor_enabled",
        "room_reason_attribute home_assistant_room_reason_enabled",
        "ha_entity_distance_enabled home_assistant_distance_sensor_enabled",
        "ha_entity_scanner_distance_enabled home_assistant_scanner_distance_sensor_enabled",
        "ha_entity_occupancy_enabled home_assistant_occupancy_sensor_enabled",
        "subzones_enabled home_assistant_subzone_sensors_enabled",
        "tags_room_events_enabled home_assistant_room_change_event_enabled",
        "tags_nfc_identify_enabled nfc_tag_names_device_enabled",
        "tags_phone_autolink_enabled nfc_tag_follows_phone_enabled",
        "mqtt_publish_enabled mqtt_publish_enabled",
        "lights_follow_enabled light_room_rules_enabled",
        "energy_enabled energy_enabled",
        "energy_spikes_enabled energy_shows_who_was_home",
        "vacation_mode_dark_only vacation_only_after_sunset",
        "vacation_mode_pause_home vacation_pauses_while_home",
        "lights_panel_enabled atlas_page_enabled",
        "overview_atlas atlas_is_overview",
        "atlas_emergency_button atlas_shows_emergency_light_test",
        "room_audio_ha_speakers music_other_players_offered",
        "vacuum_import_enabled vacuum_floorplan_enabled",
        "robot_build_rugs vacuum_rugs_placed",
        "robot_build_furniture vacuum_furniture_placed",
        "ai_plans_enabled ai_floorplans_enabled",
        "ai_plan_build_enabled ai_floorplan_line_up_enabled",
        "ai_stairs_enabled ai_stairs_enabled",
        "ai_photos_enabled ai_photos_enabled",
        "atlas_3d_library shared_library_enabled",
        "theme_follow_sun panel_follows_sun",
        "units_feet panel_lengths_in_feet",
        "bright_reveal_presence panel_bright_shows_presence",
        "screens_remote_enabled panel_open_pages_listed",
        "update_check_enabled update_check_enabled",
        "tips_enabled tips_enabled",
        "wall_pixel_shift wall_picture_moves",
        "wall_fully wall_fully_kiosk_enabled",
    ),
    "espresense_topic_prefix": ("espresense_topic_prefix", _text),
    "espresense_companion_url": ("espresense_companion_url", _text),
    "ble_reseed_interval_s": ("scanner_list_interval_s", _number),
    "away_timeout_m": ("device_away_after_s", _times(60)),
    "thing_away_timeout_h": ("device_not_carried_away_after_s", _off_at_zero(3600)),
    "hold_last_room_s": ("device_room_shown_through_gap_s", _number),
    "ble_max_age_s": ("device_unidentified_listed_s", _number),
    "presence_poll_interval_s": ("solver_interval_s", _old_default_solve_interval),
    "cpu_mode": ("solver_processor_mode", _word({"shared": "shared", "single": "single", "dedicated": "dedicated"})),
    "room_change_delay_s": ("solver_room_change_delay_s", _number),
    "positioning_algorithm": ("solver_method", _word({"knn": "nearest_points", "rf": "trained_model"})),
    "ref_power": ("solver_rssi_at_1m_dbm", _number),
    "path_loss_exp": ("solver_path_loss_exponent", _number),
    "kalman_q": ("solver_kalman_process_noise", _number),
    "kalman_r": ("solver_kalman_measurement_noise", _number),
    "assumed_device_height_m": ("solver_carried_device_height_m", _number),
    "health_reminder_last_ts": ("calibration_last_check_ms", _seconds_as_ms),
    "guest_retention_days": ("guest_stay_retention_days", _number),
    "occupancy_cluster_threshold": ("occupancy_same_person_rssi_difference_db", _number),
    "object_history_days": ("identifier_unidentified_retention_days", _number),
    "forensics_retention_days": ("identifier_heard_span_retention_days", _number),
    "rssi_capture_retention_days": ("capture_retention_days", _number),
    "yesterday_home_time": ("morning_message_minute_of_day", _minute_of_day),
    "fabric_origin_lat": ("house_origin_latitude_degrees", lambda value: None if value is None else _number(value)),
    "fabric_origin_lon": ("house_origin_longitude_degrees", lambda value: None if value is None else _number(value)),
    "fabric_bearing_deg": ("house_north_rotation_degrees", _number),
    "energy_empty_after_min": ("energy_room_empty_after_s", _times(60)),
    "vacation_mode_intensity": ("vacation_switched_fraction", _per(100)),
    "vacation_mode_source": ("vacation_routine", _word({"last_week": "last_week", "month": "month_average"})),
    "vacation_mode_dark_offset_min": ("vacation_sunset_offset_s", _times(60)),
    "vacation_mode_end_at": ("vacation_end_ms", _seconds_as_ms),
    "vacation_mode_bedtime": ("vacation_bedtime_minute_of_day", _minute_of_day),
    "vacation_mode_max_on_min": ("vacation_light_longest_time_s", _off_at_zero(60)),
    "vacation_mode_max_lights": ("vacation_light_highest_count", _off_at_zero(1)),
    "atlas_layout_v2": ("atlas_layout", _word({True: "new", False: "classic"})),
    "atlas_3d_quality": ("viewer_quality", _word({"auto": "auto", "low": "low", "high": "high"})),
    "atlas_3d_home_idle_s": ("viewer_home_view_after_s", _number),
    "heatmap_gain": ("viewer_signal_strength_gain_db", _number),
    "heatmap_contrast": ("viewer_signal_strength_contrast", _number),
    "heatmap_source": ("viewer_signal_strength_learned_fraction", _per(100)),
    "distortion_intensity": ("viewer_signal_difference_fraction", _per(100)),
    "ai_credit_month_usd": ("ai_monthly_credit_usd", _off_at_zero(1)),
    "ai_credit_warn_pct": ("ai_monthly_credit_notification_fraction", lambda value: _per(100)(value) or None),
    "ui_skin": ("panel_style", _word({"2025": "new", "classic": "classic"})),
    "license_tier_override": (
        "panel_shown_edition",
        lambda value: None if value in ("", None) else _word({"free": "free", "bright": "bright", "pro": "pro"})(value),
    ),
    "whatsnew_seen_version": ("release_notes_seen_version", _text),
    "wall_screen_in": ("wall_screen_diagonal_m", _off_at_zero(0.0254)),
    "wall_distance_m": ("wall_distance_m", _number),
    "wall_text_arcmin": ("wall_text_size_degrees", lambda value: None if value == 20 else _per(60)(value)),
    "wall_night_dim": ("wall_night_dim_fraction", _number),
    "wall_floor_cycle_s": ("wall_floor_shown_s", _off_at_zero(1)),
}
# The other old keys that this module reads. Each one gives several new keys, or works together with another one.
OTHERS = (
    "yesterday_home_lines",
    "tell_quiet",
    "theme_palette",
    "light_theme",
    "day_theme",
    "advanced_extra_tabs",
    "accuracy_tips_hidden",
    "purpose",
)
OLD_KEYS = frozenset(ONE_TO_ONE) | frozenset(OTHERS)


def convert(old: Mapping[str, Any], notes: Notes) -> dict[str, Value]:
    """The value of each configuration key that differs from its default. `notes` gets each value that changed or that
    nothing could read."""
    found: dict[str, Value] = {}
    # The pre-engine version read each scanner's list every 5s when the file said nothing (CONVERSION_PLAN.md, D2).
    old = {"ble_reseed_interval_s": 5} | dict(old)

    def _put(old_key: str, new_key: str, value: Value | None) -> None:
        if value is None:
            return
        key = KEYS[new_key]
        if key.fault_of(value) and not isinstance(value, str) and not key.choices:
            limit = key.low if key.low is not None and value < key.low else key.high
            assert limit is not None
            notes.add(STORE, "configuration_key", "number_outside_range", old_key, old_value=value, new_value=limit)
            value = limit
        if fault := key.fault_of(value):
            notes.add(STORE, "configuration_key", "value_not_readable", old_key, old_value=old.get(old_key), name=fault)
        elif value != key.default:
            found[new_key] = value

    for old_key, (new_key, convert_value) in ONE_TO_ONE.items():
        if old_key in old:
            try:
                _put(old_key, new_key, convert_value(old[old_key]))
            except NotReadable:
                notes.add(STORE, "configuration_key", "value_not_readable", old_key, old_value=old[old_key])
    for old_key, several in _several(old, notes):
        for new_key, value in several.items():
            _put(old_key, new_key, value)
    return found


def _several(old: Mapping[str, Any], notes: Notes) -> list[tuple[str, dict[str, Value | None]]]:
    """The old keys of `OTHERS`, each with the new keys that it gives."""
    found: list[tuple[str, dict[str, Value | None]]] = []

    def _list(old_key: str) -> list[Any] | None:
        value = old.get(old_key)
        if value is not None and not isinstance(value, list):
            notes.add(STORE, "configuration_key", "value_not_readable", old_key, old_value=value)
        return value if isinstance(value, list) else None

    if (parts := _list("yesterday_home_lines")) is not None:
        found.append(("yesterday_home_lines", {new: int(part in parts) for part, new in MESSAGE_PARTS.items()}))
    if quiet := old.get("tell_quiet"):
        try:
            start, _, end = quiet.partition("-") if isinstance(quiet, str) else ("x", "", "x")
            hours: dict[str, Value | None] = {
                "announcement_quiet_hours_start_minute_of_day": _minute_of_day(start or "x"),
                "announcement_quiet_hours_end_minute_of_day": _minute_of_day(end or "x"),
            }
            found.append(("tell_quiet", hours))
        except NotReadable:
            notes.add(STORE, "configuration_key", "value_not_readable", "tell_quiet", old_value=quiet)
    # The two light themes were marks of their own, and each one won over the theme.
    theme = {"contrast": "high_contrast", "": None}.get(old.get("theme_palette") or "", old.get("theme_palette"))
    theme = "day" if old.get("day_theme") is True else "light" if old.get("light_theme") is True else theme
    found.append(("theme_palette", {"panel_theme": theme}))
    if (pages := _list("advanced_extra_tabs")) is not None:
        found.append(("advanced_extra_tabs", {f"main_list_{page}": int(page in pages) for page in PAGES}))
    if (hidden := _list("accuracy_tips_hidden")) is not None:
        found.append(("accuracy_tips_hidden", {"accuracy_tips_dismissed": int("all" in hidden)}))
    if (answers := _list("purpose")) is not None:
        known = [answer for answer in dict.fromkeys(map(str, answers)) if answer in PURPOSES]
        found.append(("purpose", {PURPOSES[answer]: place for place, answer in enumerate(known, start=1)}))
    return found
