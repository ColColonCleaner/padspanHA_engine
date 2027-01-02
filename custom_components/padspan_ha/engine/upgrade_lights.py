# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the lights of each room and the scenes are upgraded (docs/07_UPGRADE.md, 7.7)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .upgrade_readers import as_dict, as_list, as_number, dict_of, minutes_between, seconds_ms
from .upgrade_run import Run

SETTINGS = "padspan_ha.settings"
TURNS_ON_WHEN = {"sun": "after_sunset", "lux": "below_illuminance_limit"}
SHORTEST_DELAY_S, LONGEST_DELAY_S = 30, 3600
# Below this limit, the rule would never turn a light on.
LOWEST_LIMIT_LUX = 1.0
# The color modes whose color has no numbers.
PLAIN_MODES = ("onoff", "brightness", "white")


def create(run: Run) -> None:
    settings = run.stores.data("settings")
    for name, rule in as_dict(settings, "lights_follow_rooms").items():
        _add_room_rule(run, name, dict_of(rule))
    for position, scene in enumerate(as_list(settings, "whole_house_presets")):
        _add_scene(run, position, dict_of(scene))


# -- the lights of a room --------------------------------------------------------------------------------------------------


def _add_room_rule(run: Run, name: str, rule: Mapping[str, Any]) -> None:
    room_id = run.house.room_of_the_past(run, name)
    turns_on_when = TURNS_ON_WHEN.get(str(rule.get("dark")), "always")
    sensor_id = limit = None
    if turns_on_when == "below_illuminance_limit":
        sensor_id = run.entity(str(rule.get("lux_entity")))
        limit = _in_range(run, name, as_number(rule.get("lux_below")) or 0.0, LOWEST_LIMIT_LUX, 100_000.0)
    hours = minutes_between(rule.get("quiet"))
    delay = as_number(rule.get("off_delay_s"))
    run.add(
        "light_room_rule",
        room_id=room_id,
        off_delay_s=120 if delay is None else round(_in_range(run, name, delay, SHORTEST_DELAY_S, LONGEST_DELAY_S)),
        # A rule with no sensor to read turned the lights on at each time.
        turns_on_when="always" if turns_on_when == "below_illuminance_limit" and sensor_id is None else turns_on_when,
        illuminance_sensor_id=sensor_id,
        illuminance_limit_lux=limit if sensor_id is not None else None,
        quiet_hours_start_minute_of_day=hours[0] if hours else None,
        quiet_hours_end_minute_of_day=hours[1] if hours else None,
    )
    for text in dict.fromkeys(map(str, (*as_list(rule, "lights"), *as_list(rule, "sensors")))):
        domain = text.partition(".")[0]
        entity_id = run.entity(text) if domain in ("light", "switch", "binary_sensor") else None
        if entity_id is None:
            run.notes.add(SETTINGS, "lights_follow_rooms", "entity_id_not_readable", text, name=name)
        else:
            run.add("light_room_rule_entity", room_id=room_id, entity_id=entity_id, entity_domain=domain)


def _in_range(run: Run, name: str, value: float, lowest: float, highest: float) -> float:
    kept = min(max(value, lowest), highest)
    if kept != value:
        run.notes.add(
            SETTINGS, "lights_follow_rooms", "number_outside_range", name, name=name, old_value=value, new_value=kept
        )
    return kept


# -- the scenes ------------------------------------------------------------------------------------------------------------


def _add_scene(run: Run, position: int, scene: Mapping[str, Any]) -> None:
    """The states of lights and fans that a person saved. An entity with no readable state goes to the list."""
    name = str(scene.get("name") or "").strip()
    states: dict[int, tuple[str, Mapping[str, Any]]] = {}
    for text, state in as_dict(scene, "entities").items():
        domain = text.partition(".")[0]
        is_readable = domain in ("light", "fan") and dict_of(state).get("state") in ("on", "off")
        entity_id = run.entity(text) if is_readable else None
        if entity_id is None:
            run.notes.add(SETTINGS, "whole_house_presets", "state_not_readable", text, name=name)
        else:
            states[entity_id] = (domain, state)
    if not name or not states:
        run.notes.add(SETTINGS, "whole_house_presets", "scene_with_nothing_in_it", str(position), name=name)
        return
    saved_ms = seconds_ms(scene.get("created_at"))
    scene_id = run.add("scene", at_ms=saved_ms, name=name, list_position=position)
    for entity_id, (domain, state) in states.items():
        values: dict[str, Any] = {}
        if state["state"] == "on":
            values = _light(state) if domain == "light" else _fan(state)
        run.add(f"scene_{domain}", scene_id=scene_id, entity_id=entity_id, is_on=int(state["state"] == "on"), **values)


def _light(state: Mapping[str, Any]) -> dict[str, Any]:
    brightness, mode = as_number(state.get("brightness")), state.get("color_mode")
    color = {} if mode in PLAIN_MODES else _color(str(mode), state)
    return {
        "brightness_fraction": None if brightness is None else _fraction(brightness, 255),
        "effect": str(state.get("effect") or "") or None,
        "color_mode": mode if color or mode in PLAIN_MODES else None,
        **color,
    }


def _color(mode: str, state: Mapping[str, Any]) -> dict[str, Any]:
    """The color in the one form that the mode uses. Empty: the old state has no color in that form."""
    if mode == "color_temp":
        kelvin = as_number(state.get("color_temp_kelvin"))
        return {} if kelvin is None else {"color_temperature_kelvin": round(min(max(kelvin, 1000), 12000))}
    parts = [as_number(part) for part in as_list(state, f"{mode}_color")]
    numbers = [part for part in parts if part is not None]
    if len(numbers) != {"hs": 2, "xy": 2, "rgb": 3, "rgbw": 4, "rgbww": 5}.get(mode, -1):
        return {}
    if mode == "hs":
        return {"hue_degrees": min(max(numbers[0], 0), 360), "saturation_fraction": _fraction(numbers[1], 100)}
    if mode == "xy":
        return {"chromaticity_x": _fraction(numbers[0], 1), "chromaticity_y": _fraction(numbers[1], 1)}
    color: dict[str, Any] = {"rgb_color": "#" + bytes(min(max(round(part), 0), 255) for part in numbers[:3]).hex()}
    whites = {"rgbw": ("white_fraction",), "rgbww": ("cold_white_fraction", "warm_white_fraction")}.get(mode, ())
    return color | {column: _fraction(part, 255) for column, part in zip(whites, numbers[3:], strict=False)}


def _fan(state: Mapping[str, Any]) -> dict[str, Any]:
    speed, turns = as_number(state.get("percentage")), state.get("oscillating")
    return {
        "speed_fraction": None if speed is None else _fraction(speed, 100),
        "preset_mode": str(state.get("preset_mode") or "") or None,
        "oscillating": int(turns) if isinstance(turns, bool) else None,
        "direction": state.get("direction") if state.get("direction") in ("forward", "reverse") else None,
    }


def _fraction(value: float, whole: float) -> float:
    return min(max(value / whole, 0.0), 1.0)
