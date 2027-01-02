# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the choices for Home Assistant's entities are upgraded (docs/07_UPGRADE.md, 7.7).

The pre-engine version had a list of entity ids for each choice. Here each entity has one row, and a choice is a column.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .upgrade_readers import as_dict, as_list, as_number, dict_of
from .upgrade_run import Run

SETTINGS = "padspan_ha.settings"
# Each old list, with its column and its value. Where an entity is in two lists for one column, the later list counts, as in
# the pre-engine version.
LISTS: dict[str, tuple[str, str | int]] = {
    "lights_hidden": ("marker_hidden", 1),
    "atlas_included_entities": ("house_listing", "included"),
    "atlas_excluded_entities": ("house_listing", "excluded"),
    "door_opener_ids": ("is_opener", 1),
    "leak_count_anyway": ("leak_sensor_listing", "included"),
    "leak_not_sensors": ("leak_sensor_listing", "excluded"),
    "energy_always_on": ("always_on_power", 1),
    "vacation_mode_anchors": ("vacation_evening_light", 1),
}
# The domains that a column accepts. A column that is not here accepts each one.
DOMAINS: dict[str, tuple[str, ...]] = {
    "is_opener": ("cover", "switch", "button", "script"),
    "leak_sensor_listing": ("binary_sensor",),
    "always_on_power": ("sensor",),
    "vacation_evening_light": ("light", "switch"),
}
LIGHT_TYPES = ("wled", "partition", "plain", "fan")
# Each old key for an entity with a job, with the job and the domains that can do it.
JOBS: dict[str, tuple[str, tuple[str, ...]]] = {
    "atlas_weather_rain_entity": ("rain_sensor", ("binary_sensor", "sensor")),
    "atlas_weather_condition_entity": ("weather", ("weather",)),
    "atlas_weather_warning_entity": ("weather_warning", ("binary_sensor", "sensor")),
    "tell_tts_entity": ("text_to_speech", ("tts",)),
    "atlas_3d_ai_task_entity": ("ai_task", ("ai_task",)),
    "atlas_3d_ai_task_backup_entity": ("second_ai_task", ("ai_task",)),
}
RELAY_TYPES = ("momentary_opener", "two_direction_opener", "momentary_lock", "relay_light")


def create(run: Run) -> None:
    settings = run.stores.data("settings")
    for list_name, (column, value) in LISTS.items():
        for text in as_list(settings, list_name):
            _set(run, list_name, text, column, value, DOMAINS.get(column))
    for text, light_type in as_dict(settings, "light_type_overrides").items():
        if light_type in LIGHT_TYPES:
            _set(run, "light_type_overrides", text, "light_type", light_type, ("light",))
        else:
            run.notes.add(SETTINGS, "light_type_overrides", "light_type_not_known", text, old_value=light_type)
    for old_key, (job, domains) in JOBS.items():
        if settings.get(old_key):
            entity_id = _entity(run, old_key, settings[old_key], domains)
            if entity_id is not None:
                domain = str(settings[old_key]).partition(".")[0]
                run.add("entity_house_job", house_job=job, entity_id=entity_id, entity_domain=domain)
    _add_players(run, settings)
    for record in as_list(settings, "door_composites"):
        _add_relay(run, dict_of(record))


def _entity(run: Run, list_name: str, text: Any, domains: tuple[str, ...] | None) -> int | None:
    """The `id` of an entity that an old list names. A note names one that cannot be there."""
    fits = domains is None or str(text).partition(".")[0] in domains
    entity_id = run.entity(str(text)) if fits else None
    if entity_id is None:
        run.notes.add(SETTINGS, list_name, "entity_id_not_readable" if fits else "entity_has_another_domain", str(text))
    return entity_id


def _set(run: Run, list_name: str, text: Any, column: str, value: str | int, domains: tuple[str, ...] | None) -> None:
    entity_id = _entity(run, list_name, text, domains)
    if entity_id is not None:
        run.db.execute(f"UPDATE entity SET {column} = ? WHERE id = ?", (value, entity_id))


# -- the media players -----------------------------------------------------------------------------------------------------


def _add_players(run: Run, settings: Mapping[str, Any]) -> None:
    """The room, the highest volume and the sources of each media player."""
    names = {area["area_id"]: str(area["name"]) for area in run.facts.areas}
    places: dict[str, tuple[int, int]] = {}
    for area_id, players in as_dict(settings, "room_audio_matches").items():
        room_id = run.house.rooms.get(names.get(area_id, ""))
        if room_id is None:
            run.notes.add(SETTINGS, "room_audio_matches", "players_of_no_room", area_id, old_value=players)
            continue
        for position, player in enumerate(players if isinstance(players, list) else []):
            places.setdefault(str(player), (room_id, position))
    limits = as_dict(settings, "room_audio_limits")
    for player in dict.fromkeys((*places, *limits)):
        limit = as_number(limits.get(player))
        entity_id = _entity(run, "room_audio_matches", player, ("media_player",))
        if entity_id is not None and (player in places or limit is not None):
            place = places.get(player)
            run.add(
                "entity_media_player",
                entity_id=entity_id,
                room_id=place[0] if place else None,
                room_chosen=int(place is not None),
                list_position=place[1] if place else None,
                volume_limit_fraction=None if limit is None else min(max(limit, 0.1), 1),
            )
    for player, choices in as_dict(settings, "room_audio_sources").items():
        entity_id = _entity(run, "room_audio_sources", player, ("media_player",))
        if entity_id is not None:
            _add_sources(run, entity_id, dict_of(choices))


def _add_sources(run: Run, entity_id: int, choices: Mapping[str, Any]) -> None:
    names = {source: str(name) for source, name in as_dict(choices, "names").items() if name}
    hidden, order = (list(map(str, as_list(choices, part))) for part in ("hidden", "order"))
    for source in dict.fromkeys((*order, *names, *hidden)):
        if source:
            run.add(
                "entity_media_player_source",
                entity_id=entity_id,
                source_name=source,
                name=names.get(source),
                list_position=order.index(source) if source in order else None,
                hidden=int(source in hidden),
            )


# -- what the relay wizard created -----------------------------------------------------------------------------------------


def _add_relay(run: Run, record: Mapping[str, Any]) -> None:
    """The record of an opener, a lock or a light that the wizard created. Two records with one entity are one."""
    key, name = str(record.get("id") or "") or None, str(record.get("name") or "") or None
    entity_id = run.entity(str(record.get("entity_id")))
    taken = run.db.execute("SELECT 1 FROM relay WHERE entity_id = ?", (entity_id,)).fetchone()
    if entity_id is None or taken or record.get("kind") not in RELAY_TYPES:
        reason = "second_relay_of_an_entity" if taken else "relay_not_readable"
        run.notes.add(SETTINGS, "door_composites", reason, key, name=name, old_value=record.get("entity_id"))
        return
    relay_id = run.add("relay", entity_id=entity_id, relay_type=record["kind"])
    made = as_dict(record, "generated")
    parts = [
        *(("script", found) for found in as_list(made, "scripts")),
        *(("automation", found) for found in as_list(made, "automations")),
        ("helper", made.get("helper_id")),
        ("template_entry", made.get("template_entry_id")),
    ]
    for part_type, found in dict.fromkeys((part_type, str(found)) for part_type, found in parts if found):
        run.add("relay_part", relay_id=relay_id, part_type=part_type, home_assistant_id=found)
