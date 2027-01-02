# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the viewer's styles and views, and what its director follows, are upgraded (docs/07_UPGRADE.md, 7.7.1).

The pre-engine version had a flat map, an Overview and a 3D house, each with its own choices. Here one viewer has one style for
the house. When nobody changed a choice, the house gets no row, and the viewer has the client's default style.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from typing import Any

from .upgrade_device_keys import shown
from .upgrade_readers import as_dict, as_list, as_number, dict_of
from .upgrade_run import Run

SETTINGS = "padspan_ha.settings"
# What the old screens always drew.
LAYERS = (
    "room_outlines",
    "room_names",
    "doors",
    "windows",
    "railings",
    "stairs",
    "people",
    "lights",
    "strips",
    "fans",
    "locks",
    "motion_sensors",
    "readings",
)
# Each choice for a layer that was off by default.
LAYER_CHOICES = {
    "lights_automorph_enabled": "glow",
    "lights_isolux": "brightness_lines",
    "atlas_shades_enabled": "shades",
    "atlas_audio_enabled": "music",
    "atlas_thermostats_enabled": "thermostats",
    "atlas_energy_enabled": "power",
    "atlas_heatmap_enabled": "air_colors",
    "atlas_alert_pulse": "open_warnings",
    "radio_map_enabled": "signal_strength",
    "distortion_map_enabled": "signal_difference",
    "atlas_3d_tags": "scanners",
    "atlas_3d_enabled": "furniture",
    "overview_show_walls": "built_walls",
    "overview_show_outdoor": "outdoor_rooms",
    "overview_show_trails": "trails",
    "overview_persistent_pins": "away_devices",
}
# Each other choice for the style, with the old default.
STYLE_DEFAULTS: dict[str, Any] = {
    "lights_showcase": False,
    "lights_showcase_theme": "classic",
    "lights_fit_rooms": False,
    "lights_hide_untouched": False,
    "lights_hide_device_codes": False,
    "lights_automorph_room_pct": 0,
    "lights_automorph_hardness": 0,
    "lights_automorph_style": "glow",
    "lights_automorph_subtlety": 0,
    "atlas_live_colours": False,
    "atlas_weather_enabled": True,
    "atlas_weather_strength": 1.0,
    "atlas_3d_weather": True,
    "atlas_3d_sun_follow": True,
    "atlas_3d_look": "atlas",
    "atlas_3d_contrast": False,
}
VIEW_DEFAULTS: dict[str, Any] = {
    "overview_iso_floor_gap": 150,
    "overview_iso_horiz_gap": 0,
    "overview_iso_focus": None,
    "overview_2d_mode": False,
}
# The old picture was 760 pixels wide with a margin of 45 on each side. It showed the house from a corner, at the tilt at
# which a meter to each side and a meter up are equally long.
PICTURE_PX = 670.0
CORNER_DEGREES, CORNER_TILT_DEGREES = 315.0, math.degrees(math.atan(math.sin(math.pi / 4)))
ALONG_X = math.cos(math.pi / 6)
# The picture's width in a house with no outline, in meters.
USUAL_WIDTH_M = 18.0


def create(run: Run) -> None:
    settings = run.stores.data("settings")
    _add_house_view(run, settings)
    _add_house_style(run, settings)
    for position, stored in enumerate(as_list(settings, "lights_showcase_presets")):
        _add_saved_style(run, settings, position, dict_of(stored))
    _add_director(run, settings)


def _is_changed(settings: Mapping[str, Any], defaults: Mapping[str, Any]) -> bool:
    return any(settings.get(key, default) != default for key, default in defaults.items())


# -- the views -------------------------------------------------------------------------------------------------------------


def _add_house_view(run: Run, settings: Mapping[str, Any]) -> None:
    # The old Overview stored 0 and nothing for the same choice, which is all floors.
    if _is_changed({**settings, "overview_iso_focus": settings.get("overview_iso_focus") or None}, VIEW_DEFAULTS):
        _add_view(run, settings, name=None, position=None)


def _add_view(run: Run, choices: Mapping[str, Any], *, name: str | None, position: int | None) -> int:
    """A view that fits the house, or one floor, into the picture."""
    is_flat = choices.get("overview_2d_mode") is True
    gap, shift = (as_number(choices.get(f"overview_iso_{part}_gap")) for part in ("floor", "horiz"))
    pixels = _pixels_for_a_meter(run)
    heights = [height for (height,) in run.db.execute("SELECT height_m FROM floor")]
    storey = sum(heights) / len(heights) if heights else 0.0
    return run.add(
        "viewer_view",
        name=name,
        list_position=position,
        projection="orthographic",
        camera_rotation_degrees=0.0 if is_flat else CORNER_DEGREES,
        camera_tilt_degrees=90.0 if is_flat else CORNER_TILT_DEGREES,
        floor_id=_floor_of_view(run, choices.get("overview_iso_focus"), name),
        # The gap in the picture went from one floor to the next one, so the height of a floor is a part of it.
        floor_gap_m=min(max((150 if gap is None else gap) / pixels - storey, 0.0), 50.0),
        floor_shift_m=min(max((shift or 0) / pixels / ALONG_X, -100.0), 100.0),
    )


def _pixels_for_a_meter(run: Run) -> float:
    """The old picture's scale. It fitted the outlines of all indoor rooms."""
    across = [x - y for outline in run.house.outlines.values() if outline.is_indoor for x, y in outline.corners]
    width = max(across) - min(across) if across else 0.0
    return PICTURE_PX / ((width or USUAL_WIDTH_M) * ALONG_X)


def _floor_of_view(run: Run, number: Any, name: str | None) -> int | None:
    """The floor that the old picture showed alone. Its choices were all floors, then each floor, and after each floor the two
    floors around the next step. No view here shows two."""
    surfaces = run.house.surfaces_m
    floors = sorted(surfaces, key=surfaces.__getitem__)
    if not isinstance(number, int) or not 0 < number < 2 * len(floors):
        return None
    if number % 2 == 0:
        run.notes.add(SETTINGS, "overview_iso_focus", "view_of_two_floors", name=name, old_value=number)
        return None
    return run.house.floors[floors[number // 2]]


# -- the styles ------------------------------------------------------------------------------------------------------------


def _add_house_style(run: Run, settings: Mapping[str, Any]) -> None:
    if not _is_changed(settings, STYLE_DEFAULTS | dict.fromkeys(LAYER_CHOICES, False)):
        return
    theme = _theme(settings)
    hidden = str(settings.get("lights_showcase_theme") or "classic")
    if settings.get("lights_showcase") is not True and hidden != "classic":
        run.notes.add(SETTINGS, "lights_showcase_theme", "theme_was_off", old_value=hidden)
    if settings.get("atlas_3d_enabled") is True:
        look, flat_weather = settings.get("atlas_3d_look"), settings.get("atlas_weather_enabled") is not False
        if look in ("own", "studio") and {"own": "plain"}.get(look, look) != theme:
            run.notes.add(SETTINGS, "atlas_3d_look", "house_3d_had_another_style", old_value=look, new_value=theme)
        if flat_weather and settings.get("atlas_3d_weather") is False:
            run.notes.add(SETTINGS, "atlas_3d_weather", "house_3d_had_another_style", old_value=False, new_value=True)
    layers = [*LAYERS, "devices"]
    if settings.get("overview_atlas") is not True:
        layers.append("floorplans")
    _add_style(run, settings, settings, layers, name=None, list_position=None)


def _add_saved_style(run: Run, settings: Mapping[str, Any], position: int, stored: Mapping[str, Any]) -> None:
    """A style that a person saved on the flat map. What it does not say comes from the house's own style."""
    name, choices = str(stored.get("name") or "").strip(), as_dict(stored, "values")
    if not name or not choices:
        run.notes.add(SETTINGS, "lights_showcase_presets", "style_not_readable", str(position), name=name)
        return
    view_id = None
    if any(key in choices for key in VIEW_DEFAULTS):
        view_id = _add_view(run, {**settings, **choices}, name=name, position=position)
    layers = [*LAYERS, *(["devices"] if choices.get("lights_show_beacons") is True else [])]
    _add_style(run, {**settings, **choices}, choices, layers, name=name, list_position=position, viewer_view_id=view_id)


def _add_style(run: Run, choices: Mapping[str, Any], own: Mapping[str, Any], layers: list[str], **values: Any) -> None:
    reach, smoothness, faintness, density = (
        as_number(choices.get(key))
        for key in (
            "lights_automorph_room_pct",
            "lights_automorph_hardness",
            "lights_automorph_subtlety",
            "atlas_weather_strength",
        )
    )
    angle = as_number(choices.get("atlas_3d_sun_angle"))
    style_id = run.add(
        "viewer_style",
        theme=_theme(choices),
        strong_contrast=int(choices.get("atlas_3d_contrast") is True),
        fixed_sun_elevation_degrees=(
            min(max(90.0 if angle is None else angle, 0.0), 90.0)
            if choices.get("atlas_3d_sun_follow") is False
            else None
        ),
        weather_density=min(max(1.0 if density is None else density, 0.5), 1.5),
        light_colors_enabled=int(choices.get("atlas_live_colours") is True),
        lights_fitted_to_room=int(choices.get("lights_fit_rooms") is True),
        glow_shape=_word(choices.get("lights_automorph_style")) or "glow",
        glow_reach_fraction=min(max((reach or 0) / 100, 0.0), 1.0),
        glow_edge_smoothness=min(max((smoothness or 0) / 100, -1.0), 1.0),
        glow_faintness_fraction=min(max((faintness or 0) / 100, 0.0), 1.0),
        **values,
    )
    found = [*layers, *(layer for key, layer in LAYER_CHOICES.items() if choices.get(key) is True)]
    if choices.get("atlas_weather_enabled") is not False:
        found.append("weather")
    if choices.get("lights_hide_device_codes") is not True:
        found.append("marker_codes")
    # The old map could hide each light that nobody had changed, and most of these had no place.
    if own.get("lights_hide_untouched") is not True:
        found.append("unplaced_lights")
    for layer in found:
        run.add("viewer_style_layer", viewer_style_id=style_id, layer=layer)


def _theme(choices: Mapping[str, Any]) -> str:
    """The theme from the flat map. One that was off becomes `plain`."""
    if choices.get("lights_showcase") is not True:
        return "plain"
    return _word(choices.get("lights_showcase_theme")) or "classic"


def _word(text: Any) -> str | None:
    return text if isinstance(text, str) and re.fullmatch(r"[a-z][a-z0-9_]*", text) else None


# -- the director ----------------------------------------------------------------------------------------------------------


def director_device(subject: Any) -> str | None:
    """The old key of a device in the director's list, or None for a person."""
    key = str(dict_of(subject).get("key") or "")
    return key.removeprefix("beacon:") if key.startswith("beacon:") else None


def _add_director(run: Run, settings: Mapping[str, Any]) -> None:
    """The things to which the director moves the camera: first the entities, and then the persons and the devices."""
    position = 0
    for subject in map(dict_of, as_list(settings, "atlas_3d_director")):
        entity, camera = str(subject.get("entity")), str(subject.get("camera") or "")
        is_known = entity.partition(".")[0] in ("event", "binary_sensor", "alarm_control_panel")
        entity_id = run.entity(entity) if is_known else None
        if entity_id is None:
            run.notes.add(SETTINGS, "atlas_3d_director", "entity_id_not_readable", entity)
            continue
        camera_id = run.entity(camera) if camera.startswith("camera.") else None
        run.add(
            "viewer_director_subject",
            list_position=position,
            entity_id=entity_id,
            trigger_event="entity_event",
            camera_entity_id=camera_id,
        )
        position += 1
    taken: set[tuple[str, int]] = set()
    for subject in map(dict_of, as_list(settings, "atlas_3d_director_people")):
        key, device = str(subject.get("key") or ""), director_device(subject)
        column = "person_id" if device is None else "device_id"
        found = run.person(key) if device is None else run.device(device)
        if found is None or (column, found) in taken:
            reason = "subject_not_found" if found is None else "second_subject"
            run.notes.add(SETTINGS, "atlas_3d_director_people", reason, shown(key if device is None else device))
            continue
        taken.add((column, found))
        rooms = dict.fromkeys(str(room) for room in as_list(subject, "rooms") if room)
        trigger = "listed_room_change" if rooms else "every_room_change"
        subject_id = run.add(
            "viewer_director_subject", list_position=position, trigger_event=trigger, **{column: found}
        )
        position += 1
        for room in rooms:
            room_id = run.house.room_of_the_past(run, room)
            run.add("viewer_director_subject_room", viewer_director_subject_id=subject_id, room_id=room_id)
