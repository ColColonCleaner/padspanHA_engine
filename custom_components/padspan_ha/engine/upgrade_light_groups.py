# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the WLED lights, the light groups and their day curves are upgraded (docs/07_UPGRADE.md, 7.7).

The pre-engine version had two kinds of groups: smart bulbs behind a wall control, each with its own numbers for the day, and
WLED lights that kept their colors. Both become a light group. Groups with equal numbers share one curve.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from .upgrade_readers import as_dict, as_list, as_number, dict_of, minute_of_day, seconds_ms
from .upgrade_run import ENTITY_ID, Run

SETTINGS = "padspan_ha.settings"
WLED = "padspan_ha.wled_looks"
# Each number of a curve: its column, its default, its range and the divisor for the new unit.
CURVE: dict[str, tuple[str, int, int, int, int]] = {
    "max_brightness": ("day_brightness_fraction", 100, 1, 100, 100),
    "min_brightness": ("night_brightness_fraction", 25, 1, 100, 100),
    "max_kelvin": ("midday_color_temperature_kelvin", 5000, 1500, 9000, 1),
    "min_kelvin": ("sunrise_sunset_color_temperature_kelvin", 2200, 1500, 9000, 1),
    "sleep_brightness": ("dim_warm_brightness_fraction", 5, 1, 100, 100),
    "sleep_kelvin": ("dim_warm_color_temperature_kelvin", 2000, 1500, 9000, 1),
}
LONGEST_OFFSET_MINUTES = 180


def create(run: Run) -> None:
    lights = _add_wled_lights(run)
    settings = run.stores.data("settings")
    bulbs, wled = as_list(settings, "power_teams"), as_list(settings, "wled_teams")
    if not bulbs and not wled:
        return
    curves = {_curve({}): run.add("light_day_curve")}
    for group in bulbs:
        _add_bulb_group(run, curves, dict_of(group))
    for group in wled:
        _add_wled_group(run, curves[_curve({})], lights, dict_of(group))


# -- the WLED lights -------------------------------------------------------------------------------------------------------


def _add_wled_lights(run: Run) -> dict[str, int]:
    """Each WLED light with a record or in a group. Gives its `id` by its device in Home Assistant."""
    records = {
        address: record
        for text, record in as_dict(run.stores.data("wled_looks"), "devices").items()
        if isinstance(record, dict) and (address := _address(run, text, record)) is not None
    }
    devices = {str(record.get("device_id")): address for address, record in records.items()}
    before: dict[str, dict[str, Any]] = {}
    for group in as_list(run.stores.data("settings"), "wled_teams"):
        for device in _members(dict_of(group)):
            address = devices.get(device) or _colons(run.facts.wled_addresses.get(device, ""))
            if address is not None:
                devices[device] = address
                before[address] = as_dict(as_dict(dict_of(group), "prior"), device)
    ids: dict[str, int] = {}
    for address in dict.fromkeys((*records, *devices.values())):
        record = records.get(address, {})
        ids[address] = run.add(
            "light_wled",
            mac_address=address,
            wled_sync_controls=int(record.get("join") != "padspan"),
            sets_state_again=int(record.get("hold") is not False),
        )
        _add_original_sync(run, ids[address], record, before.get(address, {}))
        _add_saved_states(run, ids[address], record)
    return {device: ids[address] for device, address in devices.items()}


def _address(run: Run, text: str, record: Mapping[str, Any]) -> str | None:
    address = _colons(text)
    if address is None:
        run.notes.add(WLED, "device", "address_not_readable", text, name=str(record.get("name") or "") or None)
    return address


def _colons(text: str) -> str | None:
    """The address of a controller with its colons. The old stores have only its 12 digits."""
    digits = re.sub(r"[^0-9A-F]", "", text.upper())
    return ":".join(re.findall("..", digits)) if len(digits) == 12 else None


def _add_original_sync(run: Run, light_id: int, record: Mapping[str, Any], before: Mapping[str, Any]) -> None:
    """The light's own sync, from before PadSpan or a group changed it."""
    kept = dict_of(record.get("prior_sync"))
    sync = as_dict(kept, "cfg") or before
    if sync:
        run.add(
            "light_wled_original_sync",
            at_ms=seconds_ms(kept.get("at")),
            light_wled_id=light_id,
            sync_configuration=json.dumps(sync),
            light_keeps_configuration=int(record.get("sync_off") == "live"),
        )


def _add_saved_states(run: Run, light_id: int, record: Mapping[str, Any]) -> None:
    found = {
        seconds_ms(look.get("at")): look
        for look in reversed([record.get("look"), *as_list(record, "history")])
        if isinstance(look, dict) and isinstance(look.get("state"), dict)
    }
    for saved_ms, look in sorted((at_ms or run.now_ms, look) for at_ms, look in found.items()):
        run.add(
            "light_wled_saved_state",
            at_ms=saved_ms,
            light_wled_id=light_id,
            saved_ms=saved_ms,
            saved_state=json.dumps({"state": look["state"], "warnings": as_list(look, "warnings")}),
            led_setup=json.dumps({"setup": look.get("setup"), "version": look.get("fw"), "chip": look.get("arch")}),
        )


# -- the day curves --------------------------------------------------------------------------------------------------------


def _curve(stored: Mapping[str, Any]) -> tuple[tuple[Any, ...], ...]:
    """The numbers of a curve, each in its range and its order, and then the two ends of its day."""
    numbers = {}
    for key, (_, default, lowest, highest, _) in CURVE.items():
        value = as_number(stored.get(key))
        numbers[key] = default if value is None else round(min(max(value, lowest), highest))
    numbers["min_brightness"] = min(numbers["min_brightness"], numbers["max_brightness"])
    numbers["min_kelvin"] = min(numbers["min_kelvin"], numbers["max_kelvin"])
    numbers["sleep_kelvin"] = min(numbers["sleep_kelvin"], numbers["min_kelvin"])
    return tuple(numbers.values()), _sun_event(stored, "sunrise"), _sun_event(stored, "sunset")


def _sun_event(stored: Mapping[str, Any], event: str) -> tuple[int | None, int, int | None, int | None]:
    """One end of a day: a fixed time, an offset in seconds, and the earliest and the latest time."""
    fixed = minute_of_day(stored.get(f"{event}_time"))
    if fixed is not None:
        return fixed, 0, None, None
    earliest, latest = (minute_of_day(stored.get(f"{end}_{event}_time")) for end in ("min", "max"))
    if earliest is not None and latest is not None and earliest > latest:
        # The old version applied the latest time last, so such a day always starts or ends at that time.
        return latest, 0, None, None
    offset = min(max(as_number(stored.get(f"{event}_offset")) or 0, -LONGEST_OFFSET_MINUTES), LONGEST_OFFSET_MINUTES)
    return None, round(offset) * 60, earliest, latest


def _curve_id(run: Run, curves: dict[Any, int], stored: Mapping[str, Any], name: str) -> int:
    """The `id` for a curve with these numbers. The first group with them creates it and gives it its name."""
    curve = _curve(stored)
    if curve not in curves:
        values = {
            column: number if divisor == 1 else number / divisor
            for (column, _, _, _, divisor), number in zip(CURVE.values(), curve[0], strict=True)
        }
        curves[curve] = run.add("light_day_curve", name=name, **values)
        for event, (fixed, offset_s, earliest, latest) in zip(("sunrise", "sunset"), curve[1:], strict=True):
            if (fixed, offset_s, earliest, latest) != (None, 0, None, None):
                run.add(
                    "light_day_curve_sun_event",
                    light_day_curve_id=curves[curve],
                    sun_event=event,
                    fixed_minute_of_day=fixed,
                    offset_s=offset_s,
                    earliest_minute_of_day=earliest,
                    latest_minute_of_day=latest,
                )
    return curves[curve]


# -- the groups of smart bulbs ---------------------------------------------------------------------------------------------


def _add_bulb_group(run: Run, curves: dict[Any, int], group: Mapping[str, Any]) -> None:
    name, wall = str(group.get("name") or "").strip() or "Lights", str(group.get("power") or "")
    lights = [(str(light), "full", "") for light in as_list(group, "bulbs")]
    lights += [
        (str(light.get("light")), "color_only", str(light.get("power") or ""))
        for light in map(dict_of, as_list(group, "colour_only"))
    ]
    wrong = [light for light, _, _ in lights if not _is_entity(light, "light")]
    wrong += [
        power
        for power in (wall, *(power for _, _, power in lights))
        if power and not _is_entity(power, "light", "switch")
    ]
    if not lights or wrong:
        reason = "group_with_another_entity" if wrong else "group_with_no_light"
        run.notes.add(SETTINGS, "power_teams", reason, _id(group), name=name, old_value=wrong[0] if wrong else None)
        return
    resume, night = as_number(group.get("resume")) or 0, as_dict(group, "night")
    hours = (minute_of_day(night.get("from")), minute_of_day(night.get("to"))) if night.get("on") is True else None
    group_id = run.add(
        "light_group",
        name=name,
        wall_control_id=run.entity(wall) if wall else None,
        wall_control_domain=wall.partition(".")[0] or None,
        off_action="wall_control_off" if wall and group.get("off") != "bulbs" else "lights_off",
        color_only_follows_brightness=int(group.get("colour_brightness") is True),
        light_day_curve_id=_curve_id(run, curves, as_dict(group, "curve"), name),
        follows_day=int(group.get("adaptive") is not False),
        hand_change_ends_after_s=min(max(round(resume), 1), 1440) * 60 if resume > 0 else None,
        hand_color_stays_for_day=int(group.get("keep_colour") is True),
        night_light_start_minute_of_day=hours[0] if hours and None not in hours else None,
        night_light_end_minute_of_day=hours[1] if hours and None not in hours else None,
    )
    run.light_groups[_id(group) or name] = group_id
    for light, role, power in lights:
        if run.db.execute("SELECT 1 FROM light_group_member WHERE entity_id = ?", (run.entity(light),)).fetchone():
            run.notes.add(SETTINGS, "power_teams", "light_in_two_groups", light, name=name)
            continue
        run.add(
            "light_group_member",
            light_group_id=group_id,
            entity_id=run.entity(light),
            entity_domain="light",
            member_role=role,
            wall_control_id=run.entity(power) if power else None,
        )
    _add_wake_up(run, group_id, name, as_dict(group, "wake"))
    _add_bedtime(run, group_id, name, as_dict(group, "bedtime"))


def _id(group: Mapping[str, Any]) -> str | None:
    return str(group.get("id") or "") or None


def _is_entity(text: str, *domains: str) -> bool:
    return text.partition(".")[0] in domains and ENTITY_ID.fullmatch(text) is not None


def _minute(run: Run, name: str, stored: Any, usual: int) -> int:
    """A time of a light group, in minutes after midnight. Without one that is readable, it is the usual time."""
    found = minute_of_day(stored)
    if found is None and stored not in (None, ""):
        run.notes.add(SETTINGS, "power_teams", "time_not_readable", name=name, old_value=stored)
    return usual if found is None else found


def _add_wake_up(run: Run, group_id: int, name: str, wake: Mapping[str, Any]) -> None:
    """The wake-up of a group. One that is off and has each default is none."""
    time, weekend = _minute(run, name, wake.get("time"), 6 * 60 + 30), wake.get("weekend_time")
    times = as_list(wake, "day_times")
    own = times if len(times) == 7 else [""] * 5 + [weekend, weekend]
    days = {day: _minute(run, name, own[day], time) for day in _days(wake, range(5))}
    values: dict[str, Any] = {
        "fade_s": _whole(wake.get("minutes"), 30, 1, 90) * 60,
        "brightness_fraction": _whole(wake.get("brightness"), 100, 1, 100) / 100,
        "color_temperature_kelvin": _whole(wake.get("kelvin"), 4000, 1500, 9000),
        "light_stays_s": _whole(wake.get("back_after"), 60, 0, 720) * 60 or None,
    }
    defaults = {"fade_s": 1800, "brightness_fraction": 1, "color_temperature_kelvin": 4000, "light_stays_s": 3600}
    if wake.get("on") is not True and values == defaults and days == dict.fromkeys(range(5), 390):
        return
    run.add(
        "light_group_wake_up",
        light_group_id=group_id,
        enabled=int(wake.get("on") is True),
        skipped_day_start_ms=_day_start_ms(run, wake.get("skip")),
        **values,
    )
    for day, minute in days.items():
        run.add("light_group_wake_up_weekday", light_group_id=group_id, weekday=day, minute_of_day=minute)


def _add_bedtime(run: Run, group_id: int, name: str, bedtime: Mapping[str, Any]) -> None:
    """The bedtime of a group. One that is off and has each default is none."""
    time = _minute(run, name, bedtime.get("time"), 22 * 60 + 30)
    days, fade_s = _days(bedtime, range(7)), _whole(bedtime.get("minutes"), 30, 1, 120) * 60
    turns_off, is_on = int(bedtime.get("end") != "sleep"), bedtime.get("on") is True
    if not is_on and (time, days, fade_s, turns_off) == (1350, list(range(7)), 1800, 1):
        return
    run.add("light_group_bedtime", light_group_id=group_id, enabled=int(is_on), fade_s=fade_s, turns_off=turns_off)
    for day in days:
        run.add("light_group_bedtime_weekday", light_group_id=group_id, weekday=day, minute_of_day=time)


def _days(stored: Mapping[str, Any], default: range) -> list[int]:
    """The weekdays, from 0 for Monday."""
    days = stored.get("days")
    return [day for day in range(7) if day in days] if isinstance(days, list) else list(default)


def _whole(value: Any, default: int, lowest: int, highest: int) -> int:
    number = as_number(value)
    return default if number is None else round(min(max(number, lowest), highest))


def _day_start_ms(run: Run, date: Any) -> int | None:
    """The start of a local day such as `2026-12-31`."""
    try:
        start = datetime.strptime(str(date), "%Y-%m-%d").replace(tzinfo=ZoneInfo(run.facts.time_zone))
    except ValueError:
        return None
    return round(start.timestamp() * 1000)


# -- the groups of WLED lights ---------------------------------------------------------------------------------------------


def _members(group: Mapping[str, Any]) -> list[str]:
    """The devices of a group of WLED lights. The first one leads its sync."""
    found = [group.get("leader"), *as_list(group, "followers")]
    return list(dict.fromkeys(str(device) for device in found))


def _add_wled_group(run: Run, curve_id: int, lights: Mapping[str, int], group: Mapping[str, Any]) -> None:
    """A group of WLED lights. Its lights keep their colors, and it does not follow the day."""
    name, members = str(group.get("name") or "").strip() or "WLED", _members(group)
    known = [device for device in members if device in lights]
    for device in members:
        if device not in lights:
            run.notes.add(SETTINGS, "wled_teams", "wled_light_not_found", _id(group), name=name, old_value=device)
    if not known:
        return
    number = group.get("group") if group.get("mode") != "padspan" else None
    is_group = as_number(number) in range(1, 9)
    if number is not None and (
        not is_group or run.db.execute("SELECT 1 FROM light_group WHERE wled_sync_group = ?", (number,)).fetchone()
    ):
        run.notes.add(SETTINGS, "wled_teams", "sync_group_not_free", _id(group), name=name, old_value=number)
        number = None
    if as_list(group, "incomplete"):
        run.notes.add(SETTINGS, "wled_teams", "group_not_complete", _id(group), name=name)
    group_id = run.add("light_group", name=name, light_day_curve_id=curve_id, wled_sync_group=number)
    run.light_groups[_id(group) or name] = group_id
    for device in known:
        if run.db.execute("SELECT 1 FROM light_group_member WHERE light_wled_id = ?", (lights[device],)).fetchone():
            run.notes.add(SETTINGS, "wled_teams", "light_in_two_groups", _id(group), name=name, old_value=device)
            continue
        run.add(
            "light_group_member",
            light_group_id=group_id,
            light_wled_id=lights[device],
            member_role="keeps_color",
            leads_wled_sync=int(number is not None and device == members[0]),
        )
