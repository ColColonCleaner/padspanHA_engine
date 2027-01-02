# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The configuration keys: the name of each choice for the whole house, with its type, its range and its default.

A row of `configuration_general` holds the value of a key that somebody set. Without a row, the default counts.
docs/reference/CONFIGURATION.md shows the same list with the function of each key, and a test compares the two.
"""

from __future__ import annotations

from dataclasses import dataclass

Value = int | float | str


@dataclass(frozen=True, slots=True)
class Key:
    """One configuration key. Without `choices` and without `is_text`, its value is a number from `low` to `high`."""

    name: str
    low: float | None = None
    high: float | None = None
    choices: tuple[Value, ...] = ()
    is_text: bool = False
    # The exact number of characters of a text. None: 1 or more.
    length: int | None = None
    # None: the function has no value until a person gives one.
    default: Value | None = None

    def fault_of(self, value: object) -> str:
        """Why the key does not take this value. Empty: it takes it."""
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            return f"{self.name} takes a number or a text"
        if self.choices:
            return "" if value in self.choices else f"{self.name} takes one of {', '.join(map(str, self.choices))}"
        if self.is_text:
            fits = isinstance(value, str) and (len(value) == self.length if self.length else len(value) >= 1)
            return "" if fits else f"{self.name} takes a text of {self.length or 'at least 1'} characters"
        if (
            isinstance(value, str)
            or not (self.low is None or value >= self.low)
            or not (self.high is None or value <= self.high)
        ):
            return f"{self.name} takes a number from {self.low} to {self.high}"
        return ""


def _mark(name: str, *, default: int) -> Key:
    """A choice that is on (1) or off (0)."""
    return Key(name, choices=(0, 1), default=default)


_LIST = (
    # The scanners and the signals
    _mark("espresense_enabled", default=0),
    Key("espresense_topic_prefix", is_text=True, default="espresense"),
    Key("espresense_companion_url", is_text=True),
    _mark("tasmota_enabled", default=0),
    _mark("ripple_enabled", default=0),
    _mark("bermuda_devices_ignored", default=0),
    Key("scanner_list_interval_s", low=0, high=60, default=0),
    _mark("scanner_list_always_5s", default=0),
    _mark("scanner_beacons_enabled", default=0),
    # The devices
    Key("device_away_after_s", low=60, high=86400, default=300),
    Key("device_not_carried_away_after_s", low=1800, high=172800),
    Key("device_room_shown_through_gap_s", low=0, high=600, default=0),
    _mark("device_address_rotation_enabled", default=0),
    _mark("device_apple_type_enabled", default=0),
    _mark("device_identify_by_walk_enabled", default=0),
    _mark("device_unidentified_hidden", default=0),
    Key("device_unidentified_listed_s", low=60, high=14400, default=14400),
    Key("device_type_apple_rssi_offset_db", low=-30, high=30, default=0),
    Key("device_type_tile_rssi_offset_db", low=-30, high=30, default=-4),
    Key("device_type_itag_rssi_offset_db", low=-30, high=30, default=-10),
    Key("device_type_nut_rssi_offset_db", low=-30, high=30, default=-12),
    Key("device_type_mi_flora_rssi_offset_db", low=-30, high=30, default=-10),
    Key("device_type_exposure_notice_rssi_offset_db", low=-30, high=30, default=-12),
    _mark("low_memory_mode_enabled", default=0),
    # The solver
    Key("solver_interval_s", low=1, high=60, default=1),
    Key("solver_processor_mode", choices=("shared", "single", "dedicated"), default="shared"),
    Key("solver_room_change_delay_s", low=0, high=300, default=40),
    Key("solver_method", choices=("nearest_points", "trained_model"), default="nearest_points"),
    _mark("solver_picks_better_method", default=0),
    _mark("solver_unsure_rooms_marked", default=0),
    _mark("solver_motion_sensors_enabled", default=0),
    _mark("solver_still_devices_held", default=0),
    _mark("solver_floor_by_calibration_enabled", default=0),
    _mark("solver_floor_by_loudest_scanner_enabled", default=0),
    _mark("solver_signal_map_enabled", default=0),
    _mark("solver_room_offsets_enabled", default=0),
    _mark("solver_learning_ignored", default=0),
    Key("solver_rssi_at_1m_dbm", low=-100, high=0, default=-59),
    Key("solver_path_loss_exponent", low=1, high=4, default=2.5),
    Key("solver_kalman_process_noise", low=0.01, high=10, default=3),
    Key("solver_kalman_measurement_noise", low=0.5, high=50, default=8),
    Key("solver_carried_device_height_m", low=0, high=3, default=1),
    # The learning and the calibration
    _mark("learning_enabled", default=0),
    _mark("learning_floor_loss_enabled", default=0),
    Key("learning_start_ms", low=0),
    _mark("calibration_walk_enabled", default=1),
    _mark("calibration_stationary_beacon_points_enabled", default=0),
    _mark("calibration_beacon_report_enabled", default=1),
    Key("calibration_last_check_ms", low=0),
    # The guests, the persons and the history
    _mark("guest_tags_enabled", default=0),
    Key("guest_stay_retention_days", choices=(0, 7, 30, 90), default=30),
    _mark("occupancy_sensors_enabled", default=1),
    Key("occupancy_same_person_rssi_difference_db", low=2, high=30, default=8),
    Key("positioning_signal_strength_retention_days", low=1, default=7),
    Key("positioning_location_retention_days", low=1, default=30),
    Key("identifier_unidentified_retention_days", choices=(1, 2, 7, 14), default=1),
    _mark("identifier_heard_span_enabled", default=0),
    Key("identifier_heard_span_retention_days", choices=(7, 14, 30, 60, 90), default=14),
    _mark("capture_enabled", default=0),
    Key("capture_retention_days", choices=(1, 3, 7, 14, 30), default=14),
    Key("configuration_act_retention_days", low=1, default=365),
    # The notifications and the messages
    Key("morning_message_minute_of_day", low=0, high=1439, default=480),
    _mark("morning_message_has_arrivals", default=1),
    _mark("morning_message_has_guests", default=1),
    _mark("morning_message_has_empty_rooms", default=1),
    _mark("morning_message_has_lights", default=1),
    _mark("morning_message_has_energy", default=1),
    _mark("alarm_substitute_phone_enabled", default=1),
    _mark("announcement_enabled", default=0),
    Key("announcement_quiet_hours_start_minute_of_day", low=0, high=1439),
    Key("announcement_quiet_hours_end_minute_of_day", low=0, high=1439),
    # What PadSpan gives to Home Assistant
    _mark("home_assistant_tracker_enabled", default=1),
    _mark("home_assistant_room_sensor_enabled", default=1),
    _mark("home_assistant_room_reason_enabled", default=0),
    _mark("home_assistant_distance_sensor_enabled", default=1),
    _mark("home_assistant_scanner_distance_sensor_enabled", default=1),
    _mark("home_assistant_occupancy_sensor_enabled", default=0),
    _mark("home_assistant_subzone_sensors_enabled", default=0),
    _mark("home_assistant_room_change_event_enabled", default=0),
    _mark("nfc_tag_names_device_enabled", default=0),
    _mark("nfc_tag_follows_phone_enabled", default=0),
    _mark("mqtt_publish_enabled", default=0),
    Key("house_origin_latitude_degrees", low=-90, high=90),
    Key("house_origin_longitude_degrees", low=-180, high=180),
    Key("house_north_rotation_degrees", low=0, high=360, default=0),
    # The lights, the power and the vacation mode
    _mark("light_room_rules_enabled", default=0),
    _mark("energy_enabled", default=0),
    Key("energy_room_empty_after_s", low=60, high=14400, default=900),
    _mark("energy_shows_who_was_home", default=0),
    Key("vacation_switched_fraction", low=0.05, high=1, default=1),
    Key("vacation_routine", choices=("last_week", "month_average"), default="last_week"),
    _mark("vacation_only_after_sunset", default=0),
    Key("vacation_sunset_offset_s", low=-3600, high=7200, default=0),
    Key("vacation_end_ms", low=0),
    _mark("vacation_pauses_while_home", default=0),
    Key("vacation_bedtime_minute_of_day", low=0, high=1439),
    Key("vacation_light_longest_time_s", low=900, high=43200),
    Key("vacation_light_highest_count", low=1, high=50),
    # The Atlas and the viewer
    _mark("atlas_page_enabled", default=1),
    _mark("atlas_is_overview", default=0),
    Key("atlas_layout", choices=("new", "classic"), default="new"),
    _mark("atlas_shows_emergency_light_test", default=1),
    _mark("music_other_players_offered", default=0),
    Key("viewer_quality", choices=("auto", "low", "high"), default="auto"),
    Key("viewer_home_view_after_s", choices=(0, 30, 60, 300), default=60),
    Key("viewer_signal_strength_gain_db", low=-20, high=20, default=0),
    Key("viewer_signal_strength_contrast", low=-15, high=15, default=0),
    Key("viewer_signal_strength_learned_fraction", low=0, high=1, default=0),
    Key("viewer_signal_difference_fraction", low=0, high=1, default=0.5),
    # The floorplans, the vacuums, the furniture and the AI
    _mark("house_rooms_from_home_assistant", default=1),
    _mark("vacuum_floorplan_enabled", default=0),
    _mark("vacuum_rugs_placed", default=1),
    _mark("vacuum_furniture_placed", default=1),
    Key("room_offset_start_ms", low=0),
    _mark("ai_floorplans_enabled", default=0),
    _mark("ai_floorplan_line_up_enabled", default=0),
    _mark("ai_stairs_enabled", default=0),
    _mark("ai_photos_enabled", default=1),
    Key("ai_monthly_credit_usd", low=0.01, high=100000),
    Key("ai_monthly_credit_notification_fraction", choices=(0.5, 0.75, 0.9)),
    _mark("shared_library_enabled", default=0),
    Key("shared_library_terms_version", low=1),
    Key("shared_library_terms_accepted_ms", low=0),
    Key("shared_library_house_prefix", is_text=True, length=6),
    # The panel
    Key(
        "panel_theme", choices=("night", "graphite", "ocean", "dusk", "high_contrast", "light", "day"), default="night"
    ),
    _mark("panel_follows_sun", default=0),
    Key("panel_style", choices=("new", "classic"), default="new"),
    _mark("panel_lengths_in_feet", default=0),
    Key("panel_shown_edition", choices=("free", "bright", "pro")),
    _mark("panel_bright_shows_presence", default=0),
    _mark("main_list_devices", default=0),
    _mark("main_list_bluetooth", default=0),
    _mark("main_list_presence", default=0),
    _mark("main_list_monitor", default=0),
    _mark("main_list_qa", default=0),
    _mark("main_list_sandbox", default=0),
    _mark("panel_open_pages_listed", default=0),
    _mark("update_check_enabled", default=1),
    Key("release_notes_seen_version", is_text=True),
    _mark("tips_enabled", default=1),
    _mark("accuracy_tips_dismissed", default=0),
    # The wall screens
    Key("wall_screen_diagonal_m", low=0.254, high=3.048),
    Key("wall_distance_m", low=0.3, high=10, default=2.5),
    Key("wall_text_size_degrees", low=0.23, high=0.6, default=0.33),
    Key("wall_night_dim_fraction", low=0, high=0.7, default=0),
    _mark("wall_picture_moves", default=0),
    Key("wall_floor_shown_s", low=15, high=300),
    _mark("wall_fully_kiosk_enabled", default=0),
    # The purpose of the house
    Key("purpose_whole_house", low=1, high=4),
    Key("purpose_presence", low=1, high=4),
    Key("purpose_floorplan", low=1, high=4),
    Key("purpose_lights", low=1, high=4),
)
KEYS = {key.name: key for key in _LIST}
