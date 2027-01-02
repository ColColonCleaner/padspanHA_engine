# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the viewer's styles and views, its director and the notices are upgraded (upgrade_viewer.py and upgrade_client.py),
with made-up store files."""

from __future__ import annotations

import math

import pytest

from test_upgrade_devices import ONE, PHONE_KEY, TWO, Home, registry

COS = math.cos(math.pi / 6)
STOREY_M = 2.8


@pytest.fixture
def home(tmp_path) -> Home:
    return Home(tmp_path)


def views(home: Home, columns: str) -> list[tuple]:
    return home.rows(f"SELECT {columns} FROM viewer_view ORDER BY id")


def styles(home: Home, columns: str) -> list[tuple]:
    return home.rows(f"SELECT {columns} FROM viewer_style ORDER BY id")


def layers(home: Home, style_id: int = 1) -> set[str]:
    return {layer for (layer,) in home.rows(f"SELECT layer FROM viewer_style_layer WHERE viewer_style_id = {style_id}")}


# -- the views ------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("focus", [None, 0])
def test_a_house_with_each_default_has_no_view_and_no_style(home, focus) -> None:
    defaults = {"overview_iso_floor_gap": 150, "overview_iso_horiz_gap": 0, "overview_iso_zoom": 1.5}
    more = {"lights_showcase": False, "atlas_weather_enabled": True, "atlas_3d_enabled": False}
    assert home.upgrade(defaults | more | {"overview_iso_focus": focus}) == []
    assert views(home, "id") == styles(home, "id") == []


def test_the_gap_and_the_shift_of_the_floors_become_meters(home) -> None:
    square = {"type": "poly", "points_m": [[0, 0], [10, 0], [10, 10], [0, 10]]}
    shed = {"type": "poly", "points_m": [[90, 0], [99, 0], [99, 9]], "outdoor": True}
    rooms = {"ground": {"rooms": {"Hall": square}}, "__outside__": {"rooms": {"Shed": shed}}}
    home.upgrade({"overview_iso_floor_gap": 300, "overview_iso_horiz_gap": -60}, fabric={"floors": rooms})
    pixels = 670 / (20 * COS)
    row = views(home, "floor_gap_m, floor_shift_m, camera_rotation_degrees, camera_tilt_degrees")[0]
    assert row == pytest.approx((300 / pixels - STOREY_M, -60 / pixels / COS, 315, 35.2643897))
    columns = "name, list_position, projection, camera_target_x_m, visible_length_m, floor_id"
    assert views(home, columns) == [(None, None, "orthographic", None, None, None)]


def test_a_gap_smaller_than_a_storey_is_none(home) -> None:
    home.upgrade({"overview_iso_floor_gap": 60})
    assert views(home, "floor_gap_m, floor_shift_m") == [(0, 0)]


def test_a_house_with_no_outline_has_a_usual_width(home) -> None:
    home.upgrade({"overview_iso_horiz_gap": 10})
    pixels = 670 / (18 * COS)
    assert views(home, "floor_gap_m, floor_shift_m")[0] == pytest.approx((150 / pixels - STOREY_M, 10 / pixels / COS))


def test_the_flat_overview_looks_straight_down(home) -> None:
    home.upgrade({"overview_2d_mode": True})
    assert views(home, "camera_rotation_degrees, camera_tilt_degrees") == [(0, 90)]


@pytest.mark.parametrize(
    ("focus", "floor", "note"),
    [(1, "Ground", None), (2, None, "2"), (3, "Upper", None), (9, None, None), ("x", None, None)],
)
def test_a_view_shows_one_floor_or_all_of_them(home, focus, floor, note) -> None:
    home.floors = ("Ground", "Upper")
    notes = home.upgrade({"overview_iso_focus": focus})
    assert home.rows("SELECT f.name FROM viewer_view v LEFT JOIN floor f ON f.id = v.floor_id") == [(floor,)]
    found = [row for row in notes if row[0] == "view_of_two_floors"]
    assert found == ([("view_of_two_floors", None, None, note)] if note else [])


# -- the house's own style ------------------------------------------------------------------------------------------------

ALWAYS = {"room_outlines", "room_names", "doors", "windows", "railings", "stairs", "people", "lights", "strips", "fans"}
ALWAYS |= {"locks", "motion_sensors", "readings", "devices", "floorplans", "weather", "marker_codes", "unplaced_lights"}


@pytest.mark.parametrize(
    ("key", "layer"),
    [
        ("lights_automorph_enabled", "glow"),
        ("lights_isolux", "brightness_lines"),
        ("atlas_shades_enabled", "shades"),
        ("atlas_audio_enabled", "music"),
        ("atlas_thermostats_enabled", "thermostats"),
        ("atlas_energy_enabled", "power"),
        ("atlas_heatmap_enabled", "air_colors"),
        ("atlas_alert_pulse", "open_warnings"),
        ("radio_map_enabled", "signal_strength"),
        ("distortion_map_enabled", "signal_difference"),
        ("atlas_3d_tags", "scanners"),
        ("atlas_3d_enabled", "furniture"),
        ("overview_show_walls", "built_walls"),
        ("overview_show_outdoor", "outdoor_rooms"),
        ("overview_show_trails", "trails"),
        ("overview_persistent_pins", "away_devices"),
    ],
)
def test_each_layer_that_was_on_is_on(home, key, layer) -> None:
    home.upgrade({key: True})
    assert layers(home) == ALWAYS | {layer}


@pytest.mark.parametrize(
    ("settings", "layer"),
    [
        ({"atlas_weather_enabled": False}, "weather"),
        ({"lights_hide_device_codes": True}, "marker_codes"),
        ({"lights_hide_untouched": True}, "unplaced_lights"),
        ({"atlas_live_colours": True, "overview_atlas": True}, "floorplans"),
    ],
)
def test_a_layer_that_a_person_turned_off_is_off(home, settings, layer) -> None:
    home.upgrade(settings)
    assert layers(home) == ALWAYS - {layer}


COLUMNS = (
    "theme, strong_contrast, fixed_sun_elevation_degrees, weather_density, light_colors_enabled, lights_fitted_to_room,"
    " glow_shape, glow_reach_fraction, glow_edge_smoothness, glow_faintness_fraction"
)


def test_the_style_of_the_house_keeps_each_choice(home) -> None:
    glow = {"lights_automorph_room_pct": 40, "lights_automorph_hardness": -50, "lights_automorph_subtlety": 25}
    sun = {"atlas_3d_sun_follow": False, "atlas_3d_sun_angle": 30, "atlas_3d_contrast": True}
    more = {"atlas_weather_strength": 1.25, "atlas_live_colours": True, "lights_fit_rooms": True}
    theme = {"lights_showcase": True, "lights_showcase_theme": "night_city", "lights_automorph_style": "halo"}
    assert home.upgrade(glow | sun | more | theme) == []
    assert styles(home, COLUMNS) == [("night_city", 1, 30, 1.25, 1, 1, "halo", 0.4, -0.5, 0.25)]
    assert styles(home, "name, list_position, viewer_view_id") == [(None, None, None)]


def test_a_value_that_no_row_can_hold_becomes_the_nearest_one(home) -> None:
    glow = {"lights_automorph_room_pct": 999, "lights_automorph_hardness": -999, "lights_automorph_subtlety": -5}
    more = {"atlas_weather_strength": 9, "lights_automorph_style": "Made up!", "lights_showcase_theme": "Made up!"}
    home.upgrade(glow | more | {"lights_showcase": True, "atlas_3d_sun_follow": False, "atlas_3d_sun_angle": None})
    assert styles(home, COLUMNS) == [("classic", 0, 90, 1.5, 0, 0, "glow", 1, -1, 0)]


def test_a_choice_that_nobody_changed_has_its_default(home) -> None:
    home.upgrade({"atlas_3d_contrast": True})
    assert styles(home, COLUMNS) == [("plain", 1, None, 1, 0, 0, "glow", 0, 0, 0)]


def test_a_theme_that_was_off_goes_to_the_list(home) -> None:
    notes = home.upgrade({"lights_showcase": False, "lights_showcase_theme": "night_city"})
    assert notes == [("theme_was_off", None, None, "night_city")]
    assert styles(home, "theme") == [("plain",)]


@pytest.mark.parametrize(
    ("settings", "notes"),
    [
        ({"atlas_3d_look": "studio"}, ["studio"]),
        ({"atlas_3d_look": "own"}, []),
        ({"atlas_3d_look": "own", "lights_showcase": True}, ["own"]),
        ({"atlas_3d_look": "atlas"}, []),
        ({"atlas_3d_weather": False}, ["false"]),
        ({"atlas_3d_weather": False, "atlas_weather_enabled": False}, []),
        ({"atlas_3d_look": "studio", "atlas_3d_enabled": False}, []),
    ],
)
def test_what_differed_in_the_3d_house_goes_to_the_list(home, settings, notes) -> None:
    found = home.upgrade({"atlas_3d_enabled": True} | settings)
    assert [(note, old) for note, _, _, old in found] == [("house_3d_had_another_style", old) for old in notes]


# -- the saved styles -----------------------------------------------------------------------------------------------------


def test_a_saved_style_takes_what_it_does_not_say_from_the_house(home) -> None:
    values = {
        "lights_showcase": True,
        "lights_showcase_theme": "ocean",
        "lights_isolux": True,
        "lights_fit_rooms": False,
    }
    saved = [{"name": " Evening ", "values": values}, {"name": "Bright", "values": {"lights_show_beacons": True}}]
    house = {
        "lights_fit_rooms": True,
        "atlas_live_colours": True,
        "overview_show_trails": True,
        "lights_hide_untouched": True,
    }
    assert home.upgrade(house | {"lights_showcase_presets": saved}) == []
    assert styles(home, "name, list_position, theme, lights_fitted_to_room, light_colors_enabled, viewer_view_id") == [
        (None, None, "plain", 1, 1, None),
        ("Evening", 0, "ocean", 0, 1, None),
        ("Bright", 1, "plain", 1, 1, None),
    ]
    assert layers(home, 2) == ALWAYS - {"devices", "floorplans"} | {"brightness_lines", "trails"}
    assert layers(home, 3) == ALWAYS - {"floorplans"} | {"trails"}


def test_a_saved_style_with_a_view_references_it(home) -> None:
    home.floors = ("Ground", "Upper")
    values = {"lights_showcase": True, "overview_iso_focus": 3}
    saved = [{"name": "Upstairs", "values": values}]
    home.upgrade({"lights_showcase_presets": saved, "overview_iso_horiz_gap": 20})
    assert [name for (name,) in views(home, "name")] == [None, "Upstairs"]
    assert home.rows(
        "SELECT v.name, v.list_position, f.name, v.floor_shift_m > 0 FROM viewer_style s JOIN viewer_view v ON v.id = viewer_view_id"
        " JOIN floor f ON f.id = v.floor_id"
    ) == [("Upstairs", 0, "Upper", 1)]


def test_a_saved_style_that_nothing_can_read_goes_to_the_list(home) -> None:
    saved = [{"name": "", "values": {"lights_showcase": True}}, {"name": "Empty", "values": {}}, None]
    assert home.upgrade({"lights_showcase_presets": saved}) == [
        ("style_not_readable", "0", None, None),
        ("style_not_readable", "1", "Empty", None),
        ("style_not_readable", "2", None, None),
    ]
    assert styles(home, "id") == []


# -- the director ---------------------------------------------------------------------------------------------------------


def test_the_director_keeps_its_subjects_in_one_list(home) -> None:
    entities = [
        {"entity": "event.bell", "camera": "camera.door"},
        {"entity": "light.desk", "camera": ""},
        {"entity": "binary_sensor.leak", "camera": "light.desk"},
    ]
    people = [
        {"key": "person.a", "rooms": ["Hall", "Old office", "Hall"]},
        {"key": f"beacon:ble:{ONE}", "rooms": []},
        {"key": f"beacon:{TWO}", "rooms": []},
        {"key": "beacon:irk:12", "rooms": []},
        {"key": "made up", "rooms": []},
    ]
    notes = home.upgrade(
        {"atlas_3d_director": entities, "atlas_3d_director_people": people}, devices=registry(Keys=[ONE, TWO])
    )
    assert home.rows(
        "SELECT list_position, trigger_event, e.home_assistant_entity_id, c.home_assistant_entity_id, person_id, device_id"
        " FROM viewer_director_subject s LEFT JOIN entity e ON e.id = s.entity_id LEFT JOIN entity c ON c.id = camera_entity_id ORDER BY 1"
    ) == [
        (0, "entity_event", "event.bell", "camera.door", None, None),
        (1, "entity_event", "binary_sensor.leak", None, None, None),
        (2, "listed_room_change", None, None, 1, None),
        (3, "every_room_change", None, None, None, 1),
    ]
    assert home.rows(
        "SELECT r.name FROM viewer_director_subject_room s JOIN room r ON r.id = s.room_id ORDER BY 1"
    ) == [("Hall",), ("Old office",)]
    assert notes == [
        ("entity_id_not_readable", "light.desk", None, None),
        ("second_subject", TWO, None, None),
        ("subject_not_found", "irk", None, None),
        ("subject_not_found", "made up", None, None),
    ]


@pytest.mark.parametrize(
    "settings", [{"atlas_3d_director_people": [{"key": f"beacon:{ONE}", "rooms": []}]}, {"locate_self_key": ONE}]
)
def test_a_device_that_the_viewer_uses_is_known(home, settings) -> None:
    home.upgrade(settings | {"excluded_objects": [ONE]})
    assert home.rows("SELECT tracking_choice FROM device") == [("ignored",)]


# -- the notices ----------------------------------------------------------------------------------------------------------


def notices(home: Home) -> list[tuple]:
    return home.rows(
        "SELECT notice_id, shown_ms, dismissed, snooze_count, snoozed_until_ms, feature_used FROM client_notice ORDER BY 1"
    )


def test_a_tip_is_one_notice_with_all_its_facts(home) -> None:
    tips = {"seen": {"tell": 1_700_000_000, "audio": 0}, "dismissed": ["tell", "shades"], "used": ["tell", "locate"]}
    hidden = ["all", "few_points", "Made up!"]
    notes = home.upgrade({"tips_state": tips, "accuracy_tips_hidden": hidden})
    assert notices(home) == [
        ("few_points", None, 1, 0, None, 0),
        ("locate", None, 0, 0, None, 1),
        ("shades", None, 1, 0, None, 0),
        ("tell", 1_700_000_000_000, 1, 0, None, 1),
    ]
    assert notes == [("notice_not_readable", "Made up!", None, None)]


def test_a_card_that_a_person_answered_is_dismissed(home) -> None:
    done = [
        "trial_nudge_done",
        "tester_nudge_done",
        "lifetime_card_done",
        "addon_sale_card_done",
        "boxing_day_card_done",
    ]
    done += ["house3d_free_card_done", "c4local_offer_done", "trial_end_week_done", "trial_end_day_done"]
    settings = dict.fromkeys(done, True) | {"trial_end_no_thanks": True, "beacon_auto_told": True}
    home.upgrade(settings)
    names = {key.removesuffix("_done") for key in done} | {"trial_end", "beacon_auto"}
    assert {name for name, *_ in notices(home)} == names
    assert {row[1:] for row in notices(home)} == {(None, 1, 0, None, 0)}


def test_a_card_that_nobody_answered_is_no_notice(home) -> None:
    home.upgrade({"trial_nudge_done": False, "beacon_auto_told": False, "purpose_ask": "due", "ai_map_wizard": {}})
    assert notices(home) == []


@pytest.mark.parametrize(("word", "used"), [("done", 1), ("skipped", 0)])
def test_the_question_about_the_purpose_keeps_its_answer(home, word, used) -> None:
    home.upgrade({"purpose_ask": word})
    assert notices(home) == [("purpose", None, 1, 0, None, used)]


@pytest.mark.parametrize(
    ("helper", "row"),
    [
        ({"dismissed": True, "snoozes": 3}, (1, 0, None, 0)),
        ({"snooze_until": 1_700_000_000, "snoozes": 3}, (0, 3, 1_700_000_000_000, 0)),
        ({"snooze_until": 1_700_000_000}, (0, 1, 1_700_000_000_000, 0)),
        ({"started": {"at": "intro"}}, (0, 0, None, 1)),
        ({"finished_day": "2026-12-01"}, (0, 0, None, 1)),
    ],
)
def test_the_offer_of_the_helper_keeps_what_happened(home, helper, row) -> None:
    home.upgrade({"ai_map_wizard": helper})
    assert notices(home) == [("ai_map_wizard", None, *row)]


# -- the device for the Locate screen -------------------------------------------------------------------------------------


def test_the_carried_device_goes_to_the_user_whose_person_carries_it(home) -> None:
    home.facts = {"users": {"person.a": "made-up-user"}}
    home.upgrade({"locate_self_key": f"ble:{ONE}", "atlas_3d_carries": {"person.a": [ONE]}})
    assert home.rows(
        "SELECT a.author_type, home_assistant_user_id, device_id FROM client_locate_carried_device c JOIN author a ON a.id = used_by"
    ) == [("user", "made-up-user", 1)]


@pytest.mark.parametrize(
    ("carries", "users"), [({}, {"person.a": "made-up-user"}), ({"person.a": [f"irk:{PHONE_KEY}"]}, {})]
)
def test_a_device_that_nobody_carries_goes_to_the_list(home, carries, users) -> None:
    home.facts = {"users": users}
    notes = home.upgrade(
        {"locate_self_key": f"irk:{PHONE_KEY}", "atlas_3d_carries": carries},
        devices=registry(Phone=[f"irk:{PHONE_KEY}"]),
    )
    assert notes == [("nobody_carries_the_device", "irk", "Phone", None)]
    assert home.rows("SELECT * FROM client_locate_carried_device") == []
