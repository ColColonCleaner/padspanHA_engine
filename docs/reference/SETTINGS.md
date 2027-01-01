# The settings

This is the list of the keys of the table `setting` ([4.4.7 Settings](../04_DATABASE.md#4.4.7%20Settings)). A key has a row only when somebody set a value. Without a row, the default counts.

- **Value:** `mark` is 0 or 1. The units follow the head of the script: seconds for a duration, days for how long the engine keeps rows, meters for a length. A range gives the smallest and the largest number with the unit, and both ends are possible. Words in quotation marks are the only possible texts.
- **Default:** `none` means that the function has no value until a person gives one.
- **Range:** where a function names no range or no default, they come from the command that set the value in the pre-engine version.
- **Function:** the number in [FUNCTIONS.md](./FUNCTIONS.md).
- **Old key:** the key in the settings file of the pre-engine version, for the upgrade. `none` means that the pre-engine version had the value in another place or not at all.

## The scanners and the signals

| Key | Value | Default | Function | Old key |
|---|---|---|---|---|
| `espresense_enabled` | mark | 0 | FN014 | `espresense_mqtt_enabled` |
| `espresense_topic_prefix` | text | 'espresense' | FN014 | `espresense_topic_prefix` |
| `espresense_companion_url` | text | none | FN306 | `espresense_companion_url` |
| `tasmota_enabled` | mark | 0 | FN015 | `tasmota_ble_enabled` |
| `ripple_enabled` | mark | 0 | FN305 | `ripple_enabled` |
| `bermuda_devices_ignored` | mark | 0 | FN048 | `bermuda_ignore` |
| `scanner_list_interval_s` | 0 to 60, s. 0: no read | 0 | FN016 | `ble_reseed_interval_s` |
| `scanner_list_always_5s` | mark | 0 | FN016 | `aggressive_ble_reseed` |
| `scanner_beacons_enabled` | mark | 0 | FN301 | `receiver_beacons` |

## The devices

| Key | Value | Default | Function | Old key |
|---|---|---|---|---|
| `device_away_after_s` | 60 to 86400, s | 300 | FN041 | `away_timeout_m` |
| `device_not_carried_away_after_s` | 1800 to 172800, s | none | FN042 | `thing_away_timeout_h` |
| `device_room_shown_through_gap_s` | 0 to 600, s | 0 | FN285 | `hold_last_room_s` |
| `device_address_rotation_enabled` | mark | 0 | FN037 | `mac_rotation_bridging` |
| `device_apple_type_enabled` | mark | 0 | FN298 | `apple_auto_classify` |
| `device_identify_by_walk_enabled` | mark | 0 | FN297 | `walk_to_identify_enabled` |
| `device_unidentified_hidden` | mark | 0 | FN124 | `quiet_mode` |
| `device_unidentified_listed_s` | 60 to 14400, s | 14400 | FN296 | `ble_max_age_s` |
| `device_type_apple_rssi_offset_db` | -30 to 30, dB | 0 | FN347 | none |
| `device_type_tile_rssi_offset_db` | -30 to 30, dB | -4 | FN347 | none |
| `device_type_itag_rssi_offset_db` | -30 to 30, dB | -10 | FN347 | none |
| `device_type_nut_rssi_offset_db` | -30 to 30, dB | -12 | FN347 | none |
| `device_type_mi_flora_rssi_offset_db` | -30 to 30, dB | -10 | FN347 | none |
| `device_type_exposure_notice_rssi_offset_db` | -30 to 30, dB | -12 | FN347 | none |
| `low_memory_mode_enabled` | mark | 0 | FN051 | `low_memory_mode` |

## The solver

| Key | Value | Default | Function | Old key |
|---|---|---|---|---|
| `solver_interval_s` | 1 to 60, s | 1 | FN294 | `presence_poll_interval_s` |
| `solver_processor_mode` | 'shared', 'single' or 'dedicated' | 'shared' | FN294 | `cpu_mode` |
| `solver_room_change_delay_s` | 0 to 300, s | 40 | FN284 | `room_change_delay_s` |
| `solver_method` | 'nearest_points' or 'trained_model' | 'nearest_points' | FN286 | `positioning_algorithm` |
| `solver_picks_better_method` | mark | 0 | FN286 | `positioning_pick_better` |
| `solver_unsure_rooms_marked` | mark | 0 | FN287 | `positioning_unsure` |
| `solver_motion_sensors_enabled` | mark | 0 | FN288 | `positioning_sensor_fusion` |
| `solver_still_devices_held` | mark | 0 | FN289 | `positioning_stay_put` |
| `solver_floor_by_calibration_enabled` | mark | 0 | FN290 | `positioning_floor_choice` |
| `solver_floor_by_loudest_scanner_enabled` | mark | 0 | FN109 | `positioning_room_floor` |
| `solver_signal_map_enabled` | mark | 0 | FN291 | `positioning_signal_map` |
| `solver_room_offsets_enabled` | mark | 0 | FN110 | none |
| `solver_learning_ignored` | mark | 0 | FN371 | none |
| `solver_rssi_at_1m_dbm` | -100 to 0, dBm | -59 | FN293 | `ref_power` |
| `solver_path_loss_exponent` | 1 to 4 | 2.5 | FN293 | `path_loss_exp` |
| `solver_kalman_process_noise` | 0.01 to 10 | 3 | FN293 | `kalman_q` |
| `solver_kalman_measurement_noise` | 0.5 to 50 | 8 | FN293 | `kalman_r` |
| `solver_carried_device_height_m` | 0 to 3, m | 1 | FN293 | `assumed_device_height_m` |

## The learning and the calibration

| Key | Value | Default | Function | Old key |
|---|---|---|---|---|
| `learning_enabled` | mark | 0 | FN292 | `adaptive_learning_enabled` |
| `learning_floor_loss_enabled` | mark | 0 | FN117 | `adaptive_floor_detection` |
| `learning_start_ms` | time, ms | none | FN292 | none |
| `calibration_room_walk_enabled` | mark | 1 | FN139 | `calibration_room_walk` |
| `calibration_stationary_beacon_points_enabled` | mark | 0 | FN145 | `beacon_auto_calibrate` |
| `calibration_beacon_report_enabled` | mark | 1 | FN302 | `beacon_profiling_enabled` |
| `calibration_last_check_ms` | time, ms | none | FN300 | `health_reminder_last_ts` |

## The guests, the persons and the history

| Key | Value | Default | Function | Old key |
|---|---|---|---|---|
| `guest_tags_enabled` | mark | 0 | FN044 | `guest_tags_enabled` |
| `guest_stay_retention_days` | 0, 7, 30 or 90, days. 0: the engine deletes a stay when it ends | 30 | FN047 | `guest_retention_days` |
| `occupancy_sensors_enabled` | mark | 1 | FN125 | `occupancy_hybrid_enabled` |
| `occupancy_same_person_rssi_difference_db` | 2 to 30, dB | 8 | FN125 | `occupancy_cluster_threshold` |
| `history_rssi_report_retention_days` | 1 or more, days | 7 | FN292 | none |
| `history_location_retention_days` | 1 or more, days | 30 | FN130 | none |
| `history_unidentified_retention_days` | 1, 2, 7 or 14, days | 1 | FN134 | `object_history_days` |
| `history_heard_span_enabled` | mark | 0 | FN138 | `forensics_enabled` |
| `history_heard_span_retention_days` | 7, 14, 30, 60 or 90, days | 14 | FN138 | `forensics_retention_days` |
| `capture_enabled` | mark | 0 | FN197 | `rssi_capture_enabled` |
| `capture_retention_days` | 1, 3, 7, 14 or 30, days | 14 | FN197 | `rssi_capture_retention_days` |
| `configuration_act_retention_days` | 1 or more, days | 365 | FN355 | none |

## The notifications and the messages

| Key | Value | Default | Function | Old key |
|---|---|---|---|---|
| `notify_action` | text, the name of an action of Home Assistant. A notify entity is a row of `entity_house_job` instead | none | FN170 | none |
| `guest_notify_action` | text, as for `notify_action`. The engine sets it at the start of each stay, for the next one | none | FN044 | none |
| `alarm_notification_enabled` | mark | 1 | FN192 | `emergency_notify` |
| `morning_message_enabled` | mark | 0 | FN172 | `yesterday_home_enabled` |
| `morning_message_minute_of_day` | 0 to 1439, min | 480 | FN172 | `yesterday_home_time` |
| `morning_message_notify_action` | text, as for `notify_action` | none | FN172 | `yesterday_home_target` |
| `morning_message_has_arrivals` | mark | 1 | FN172 | `yesterday_home_lines` |
| `morning_message_has_guests` | mark | 1 | FN172 | `yesterday_home_lines` |
| `morning_message_has_empty_rooms` | mark | 1 | FN172 | `yesterday_home_lines` |
| `morning_message_has_lights` | mark | 1 | FN172 | `yesterday_home_lines` |
| `morning_message_has_energy` | mark | 1 | FN172 | `yesterday_home_lines` |
| `announcement_enabled` | mark | 0 | FN173 | `tell_enabled` |
| `announcement_quiet_hours_start_minute_of_day` | 0 to 1439, min | none | FN173 | `tell_quiet` |
| `announcement_quiet_hours_end_minute_of_day` | 0 to 1439, min | none | FN173 | `tell_quiet` |

## What PadSpan gives to Home Assistant

| Key | Value | Default | Function | Old key |
|---|---|---|---|---|
| `home_assistant_tracker_enabled` | mark | 1 | FN176 | `ha_entity_tracker_enabled` |
| `home_assistant_room_sensor_enabled` | mark | 1 | FN176 | `ha_entity_area_enabled` |
| `home_assistant_room_reason_enabled` | mark | 0 | FN176 | `room_reason_attribute` |
| `home_assistant_distance_sensor_enabled` | mark | 1 | FN176 | `ha_entity_distance_enabled` |
| `home_assistant_scanner_distance_sensor_enabled` | mark | 1 | FN176 | `ha_entity_scanner_distance_enabled` |
| `home_assistant_occupancy_sensor_enabled` | mark | 0 | FN177 | `ha_entity_occupancy_enabled` |
| `home_assistant_subzone_sensors_enabled` | mark | 0 | FN178 | `subzones_enabled` |
| `home_assistant_room_change_event_enabled` | mark | 0 | FN183 | `tags_room_events_enabled` |
| `nfc_tag_names_device_enabled` | mark | 0 | FN184 | `tags_nfc_identify_enabled` |
| `nfc_tag_follows_phone_enabled` | mark | 0 | FN185 | `tags_phone_autolink_enabled` |
| `mqtt_publish_enabled` | mark | 0 | FN188 | `mqtt_publish_enabled` |
| `house_origin_latitude_degrees` | -90 to 90, degrees | none | FN303 | `fabric_origin_lat` |
| `house_origin_longitude_degrees` | -180 to 180, degrees | none | FN303 | `fabric_origin_lon` |
| `house_north_rotation_degrees` | 0 to 360, degrees | 0 | FN303 | `fabric_bearing_deg` |

## The lights, the power and the vacation mode

| Key | Value | Default | Function | Old key |
|---|---|---|---|---|
| `light_room_rules_enabled` | mark | 0 | FN175 | `lights_follow_enabled` |
| `energy_enabled` | mark | 0 | FN152 | `energy_enabled` |
| `energy_room_empty_after_s` | 60 to 14400, s | 900 | FN152 | `energy_empty_after_min` |
| `energy_shows_who_was_home` | mark | 0 | FN152 | `energy_spikes_enabled` |
| `vacation_switched_fraction` | 0.05 to 1 | 1 | FN225 | `vacation_mode_intensity` |
| `vacation_routine` | 'last_week' or 'month_average' | 'last_week' | FN225 | `vacation_mode_source` |
| `vacation_only_after_sunset` | mark | 0 | FN225 | `vacation_mode_dark_only` |
| `vacation_sunset_offset_s` | -3600 to 7200, s | 0 | FN225 | `vacation_mode_dark_offset_min` |
| `vacation_end_ms` | time, ms | none | FN225 | `vacation_mode_end_at` |
| `vacation_pauses_while_home` | mark | 0 | FN225 | `vacation_mode_pause_home` |
| `vacation_bedtime_minute_of_day` | 0 to 1439, min | none | FN225 | `vacation_mode_bedtime` |
| `vacation_light_longest_time_s` | 900 to 43200, s | none | FN225 | `vacation_mode_max_on_min` |
| `vacation_light_highest_count` | 1 to 50 | none | FN225 | `vacation_mode_max_lights` |

## The Atlas and the viewer

| Key | Value | Default | Function | Old key |
|---|---|---|---|---|
| `atlas_page_enabled` | mark | 1 | FN203 | `lights_panel_enabled` |
| `atlas_is_overview` | mark | 0 | FN281 | `overview_atlas` |
| `atlas_layout` | 'new' or 'classic' | 'new' | FN307 | `atlas_layout_v2` |
| `atlas_shows_shades` | mark | 0 | FN211 | `atlas_shades_enabled` |
| `atlas_shows_music` | mark | 0 | FN213 | `atlas_audio_enabled` |
| `atlas_shows_thermostats` | mark | 0 | FN217 | `atlas_thermostats_enabled` |
| `atlas_shows_power` | mark | 0 | FN152 | `atlas_energy_enabled` |
| `atlas_shows_air_colors` | mark | 0 | FN216 | `atlas_heatmap_enabled` |
| `atlas_shows_open_warning` | mark | 0 | FN194 | `atlas_alert_pulse` |
| `atlas_shows_emergency_light_test` | mark | 1 | FN227 | `atlas_emergency_button` |
| `music_other_players_offered` | mark | 0 | FN214 | `room_audio_ha_speakers` |
| `viewer_3d_enabled` | mark | 1 | FN231 | `atlas_3d_enabled` |
| `viewer_quality` | 'auto', 'low' or 'high' | 'auto' | FN272 | `atlas_3d_quality` |
| `viewer_home_view_after_s` | 0, 30, 60 or 300, s. 0: never | 60 | FN233 | `atlas_3d_home_idle_s` |
| `viewer_signal_strength_enabled` | mark | 0 | FN282 | `radio_map_enabled` |
| `viewer_signal_strength_gain_db` | -20 to 20, dB | 0 | FN282 | `heatmap_gain` |
| `viewer_signal_strength_contrast` | -15 to 15 | 0 | FN282 | `heatmap_contrast` |
| `viewer_signal_strength_learned_fraction` | 0 to 1 | 0 | FN282 | `heatmap_source` |
| `viewer_signal_difference_enabled` | mark | 0 | FN283 | `distortion_map_enabled` |
| `viewer_signal_difference_fraction` | 0 to 1 | 0.5 | FN283 | `distortion_intensity` |

## The floorplans, the vacuums, the furniture and the AI

| Key | Value | Default | Function | Old key |
|---|---|---|---|---|
| `house_rooms_from_home_assistant` | mark | 1 | FN329 | none |
| `vacuum_floorplan_enabled` | mark | 0 | FN077 | `vacuum_import_enabled` |
| `vacuum_rugs_placed` | mark | 1 | FN085 | `robot_build_rugs` |
| `vacuum_furniture_placed` | mark | 1 | FN085 | `robot_build_furniture` |
| `room_offset_start_ms` | time, ms | none | FN110 | none |
| `ai_floorplans_enabled` | mark | 0 | FN274 | `ai_plans_enabled` |
| `ai_floorplan_line_up_enabled` | mark | 0 | FN274 | `ai_plan_build_enabled` |
| `ai_stairs_enabled` | mark | 0 | FN274 | `ai_stairs_enabled` |
| `ai_photos_enabled` | mark | 1 | FN250 | `ai_photos_enabled` |
| `ai_monthly_credit_usd` | 0.01 to 100000, USD | none | FN276 | `ai_credit_month_usd` |
| `ai_monthly_credit_notification_fraction` | 0.5, 0.75 or 0.9 | none | FN276 | `ai_credit_warn_pct` |
| `shared_library_enabled` | mark | 0 | FN262 | `atlas_3d_library` |
| `shared_library_terms_version` | 1 or more | none | FN262 | none |
| `shared_library_terms_accepted_ms` | time, ms | none | FN262 | none |
| `shared_library_house_prefix` | text, 6 characters | none | FN262 | none |

## The panel

| Key | Value | Default | Function | Old key |
|---|---|---|---|---|
| `panel_theme` | 'night', 'graphite', 'ocean', 'dusk', 'high_contrast', 'light' or 'day' | 'night' | FN277 | `theme_palette` |
| `panel_follows_sun` | mark | 0 | FN277 | `theme_follow_sun` |
| `panel_style` | 'new' or 'classic' | 'new' | FN277 | `ui_skin` |
| `panel_lengths_in_feet` | mark | 0 | FN278 | `units_feet` |
| `panel_shown_edition` | 'free', 'bright' or 'pro' | none | FN325 | `license_tier_override` |
| `panel_bright_shows_presence` | mark | 0 | FN325 | `bright_reveal_presence` |
| `main_list_devices` | mark | 0 | FN155 | `advanced_extra_tabs` |
| `main_list_bluetooth` | mark | 0 | FN155 | `advanced_extra_tabs` |
| `main_list_presence` | mark | 0 | FN155 | `advanced_extra_tabs` |
| `main_list_monitor` | mark | 0 | FN155 | `advanced_extra_tabs` |
| `main_list_qa` | mark | 0 | FN155 | `advanced_extra_tabs` |
| `main_list_sandbox` | mark | 0 | FN155 | `advanced_extra_tabs` |
| `panel_open_pages_listed` | mark. 1: an automation can also load an open page again, or show a message on it | 0 | FN200 | `screens_remote_enabled` |
| `update_check_enabled` | mark | 1 | FN052 | `update_check_enabled` |
| `release_notes_seen_version` | text | none | FN053 | `whatsnew_seen_version` |
| `tips_enabled` | mark | 1 | FN279 | `tips_enabled` |
| `accuracy_tips_dismissed` | mark. 1: a person dismissed all tips about the accuracy, also those of later versions | 0 | FN279 | `accuracy_tips_hidden`, with the word 'all' |

## The wall screens

| Key | Value | Default | Function | Old key |
|---|---|---|---|---|
| `wall_screen_diagonal_m` | 0.254 to 3.048, m. No row: the size comes from the screen | none | FN267 | `wall_screen_in` |
| `wall_distance_m` | 0.3 to 10, m | 2.5 | FN267 | `wall_distance_m` |
| `wall_text_size_degrees` | 0.23 to 0.6, degrees of the view of a person at that distance | 0.33 | FN267 | `wall_text_arcmin` |
| `wall_night_dim_fraction` | 0 to 0.7 | 0 | FN269 | `wall_night_dim` |
| `wall_picture_moves` | mark | 0 | FN269 | `wall_pixel_shift` |
| `wall_floor_shown_s` | 15 to 300, s. No row: the floor stays | none | FN270 | `wall_floor_cycle_s` |
| `wall_fully_kiosk_enabled` | mark | 0 | FN271 | `wall_fully` |

## The purpose of the house

| Key | Value | Default | Function | Old key |
|---|---|---|---|---|
| `purpose_whole_house` | 1 to 4, the position in the order of the answers | none | FN310 | `purpose` |
| `purpose_presence` | 1 to 4, as above | none | FN310 | `purpose` |
| `purpose_floorplan` | 1 to 4, as above | none | FN310 | `purpose` |
| `purpose_lights` | 1 to 4, as above | none | FN310 | `purpose` |

## Old keys that are no setting

The settings file of the pre-engine version also has these keys. Each one goes to another place, or the upgrade omits it.

| Old keys | Where the value goes |
|---|---|
| `scanner_offsets`, `scanner_min_rssi`, `excluded_scanners`, `excluded_since`, `excluded_keep_off` | Columns of `scanner` |
| `espresense_room_map` | `room.espresense_room_id` |
| `excluded_objects`, `ingest_rules` | `identifier_ingest_rule`, and `device.tracking_choice` for a known device |
| `followed_addrs`, `follow_add`, `follow_remove` | `device.tracking_choice` |
| `irk_devices` | `identifier_identity_resolving_key` |
| `room_tag_map` | `device.expected_room_id` |
| `distance_stationary_devices` | `device.stationary` |
| `lights_follow_people` | `device.switches_room_lights` |
| `beacon_tune_disabled`, `beacon_group_overrides` | `device.alone_in_beacon_report` |
| `atlas_3d_carries` | `device.person_id` |
| `locate_self_key` | `client_locate_device` |
| `lights_follow_rooms` | `light_room_rule`, `light_room_rule_entity` |
| `wled_teams`, `power_teams` | The `light_wled` and the `light_group` tables |
| `whole_house_presets` | `house_scene` with its lights and fans |
| `padspan_automations` | `presence_automation` |
| `atlas_3d_director`, `atlas_3d_director_people` | The `viewer_director_` tables |
| `room_audio_matches`, `room_audio_sources`, `room_audio_limits` | `entity_media_player`, `entity_media_source` |
| `door_opener_ids`, `light_shapes`, `light_type_overrides`, `lights_hidden`, `atlas_excluded_entities`, `atlas_included_entities`, `leak_not_sensors`, `leak_count_anyway`, `leak_sensor_choice`, `energy_always_on`, `vacation_mode_anchors` | Columns of `entity` |
| `door_composites` | `relay_build`, `relay_build_part` |
| `tell_tts_entity`, `atlas_weather_rain_entity`, `atlas_weather_condition_entity`, `atlas_weather_warning_entity`, `atlas_3d_ai_task_entity`, `atlas_3d_ai_task_backup_entity` | `entity_house_job` |
| `lights_showcase_presets`, `lights_fit_rooms`, `lights_isolux`, `lights_hide_untouched`, `lights_hide_device_codes`, `lights_show_beacons`, `lights_automorph_enabled`, `lights_automorph_room_pct`, `lights_automorph_hardness`, `lights_automorph_style`, `lights_automorph_subtlety`, `lights_showcase`, `lights_showcase_theme`, `atlas_live_colours`, `atlas_weather_enabled`, `atlas_weather_strength`, `atlas_3d_people`, `atlas_3d_tags`, `atlas_3d_weather`, `atlas_3d_sun_follow`, `atlas_3d_sun_angle`, `atlas_3d_look`, `atlas_3d_contrast`, `overview_show_walls`, `overview_show_outdoor`, `overview_show_trails`, `overview_persistent_pins` | `viewer_appearance` |
| `overview_iso_floor_gap`, `overview_iso_horiz_gap`, `overview_iso_focus`, `overview_iso_zoom`, `overview_2d_mode` | `viewer_view` |
| `light_theme`, `day_theme` | The words 'light' and 'day' of `panel_theme` |
| `hidden_map_ids` | `floorplan`, the mark for a hidden floorplan |
| `ai_map_wizard` | `client_notice`, as the offer of the helper. The sessions say the rest |
| `tips_state`, `trial_nudge_done`, `tester_nudge_done`, `lifetime_card_done`, `addon_sale_card_done`, `boxing_day_card_done`, `house3d_free_card_done`, `c4local_offer_done`, `trial_end_week_done`, `trial_end_day_done`, `trial_end_no_thanks`, `beacon_auto_told`, `purpose_ask` | `client_notice` |
| `accuracy_tips_hidden`, without the word 'all' | `client_notice`, one row for each tip |
| `telemetry_enabled`, `telemetry_asked`, `telemetry_heard`, `telemetry_heard_ask`, `telemetry_install_id`, `telemetry_last_day`, `report_locked_key`, `first_seen_ts`, `calibration_points_seen`, `maps_seen`, `addon_report_seen`, `onboarding`, `tester_signup`, `pro_invite`, `server_offers`, `server_checked_at`, `forensics_license_key`, `forensics_license_expires`, `license_is_trial`, `license_home_token`, `license_home_label`, `license_home_status`, `license_homes_used`, `license_homes_padspan`, `license_homes_warning`, `license_install_id` | The bridge, for the report on use and the license |
| `panels_admin_only`, `enhanced_security` | The bridge, for the rights |
| `flood_latches`, `zigbee_twins_told`, `yesterday_home_sent_day`, `power_teams_colour`, `power_teams_slept`, `power_teams_woke` | The bridge, for its unfinished work |
| `vacation_mode_enabled`, `vacation_mode_enabled_at`, `vacation_mode_last_off`, `vacation_mode_pattern`, `vacation_mode_pattern_built_at`, `vacation_mode_pattern_until`, `vacation_mode_pattern_prev`, `vacation_mode_pattern_attempt`, `vacation_mode_pattern_for`, `vacation_mode_pattern_source`, `vacation_mode_pattern_prev_source`, `vacation_mode_pattern_end`, `vacation_mode_trip_source`, `vacation_mode_periods`, `vacation_mode_tracked_since` | The bridge, for the vacation mode |
| `emergency_entities` | The report of the upgrade. No screen sets this list, and the test of the emergency lights finds them by their name (FN227) |
| `atlas_weather_rain_wet_since` | The bridge, which gets it again from the sensor |
| `server_tips_rank` | Omitted. The next update check, within a day, gives the order of the tips again |
| `data_mode` | Omitted. Each browser says whether it shows the sample house (FN049) |
| `optimize_for_scale` | Omitted. The streams do what it did |
| `phone_wizard_enabled`, `iphone_irk_guide`, `onboarding_completed`, `setup_progress` | Omitted. The home's own data says which steps of the setup are complete |
| `roomplan_import_enabled`, `lights_showcase_seen`, `room_audio_matched`, `room_audio_speakers`, `launch_card_done`, `atlas_3d_showcase`, `beacon_auto_by`, `health_reminder_enabled`, `occupancy_multiplier`, `occupancy_dwell_min`, `traceback_house_focus`, `maps_iso_floor_gap`, `maps_iso_horiz_gap`, `maps_iso_focus` | Omitted. No function needs a stored value for them |
| `room_walk_default_v1_applied`, `room_speed_v1_applied`, `atlas_default_v1_applied`, `vendor_lookup_enabled` | Omitted. They only record a step of an earlier upgrade |
