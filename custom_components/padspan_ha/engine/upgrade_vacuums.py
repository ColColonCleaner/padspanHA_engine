# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""How the vacuums and what a person chose for them are upgraded (docs/07_UPGRADE.md, 7.8.1).

The pre-engine version kept one store for each vacuum. The first store also lists the later vacuums.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from . import upgrade_vacuum_maps
from .upgrade_readers import as_dict, as_list, as_number, as_word, dict_of, time_ms
from .upgrade_run import Run

FIRST = "padspan_ha.vacuum"
INFLUENCES = {"off": "off", "light": "low", "medium": "medium", "heavy": "high"}
OLDER_INFLUENCES = {"none": "off", "fill": "medium", "full": "high"}
MODES = {"vacuum": "vacuum", "mop": "mop", "both": "vacuum_and_mop"}
DISABLED_REASONS = {"f1_failed": "first_pause", "resume_failed": "not_resumed"}
OUTCOMES = {
    "stands": "left_to_person",
    "cannot": "cannot_go_home",
    "failed": "not_sent",
    "no_move": "did_not_move",
    "again": "stopped_again",
    "home": "home",
}


@dataclass(slots=True)
class Vacuum:
    """One vacuum with its row, for the part with the outings."""

    vacuum_id: int
    store: str
    data: dict[str, Any]
    is_in_use: bool
    # Each line-up that the store still has, by the hash with which a record names it.
    line_ups: dict[str, upgrade_vacuum_maps.LineUp] = field(default_factory=dict)
    # The row of each preset by its old id.
    presets: dict[str, int] = field(default_factory=dict)
    # The start, the end and the row of each standstill at a target.
    targets: list[tuple[int, int, int]] = field(default_factory=list)


def create(run: Run) -> None:
    listed = {}
    for entry in map(dict_of, as_list(run.stores.data("vacuum"), "fleet")):
        if as_word(entry.get("id")):
            listed[entry["id"]] = entry
        else:
            run.notes.add(FIRST, "vacuum", "vacuum_not_readable", name=as_word(entry.get("name")))
    with_store = {name.removeprefix(FIRST).lstrip(".") or "1" for name in run.stores.files if _is_of_a_vacuum(name)}
    for old_id in sorted(with_store | set(listed)):
        vacuum = _add_vacuum(run, old_id, listed.get(old_id))
        if vacuum is None:
            continue
        run.vacuums[old_id] = vacuum
        _add_program(run, vacuum)
        _add_error_stop(run, vacuum)
        vacuum.line_ups = upgrade_vacuum_maps.create(run, vacuum.store, vacuum.vacuum_id, as_dict(vacuum.data, "link"))
        _add_presets(run, vacuum)
    in_use = [_program(vacuum) for vacuum in run.vacuums.values() if vacuum.is_in_use]
    if any(program.get("tighten") is True for program in in_use):
        run.add("configuration_general", configuration_key="solver_room_offsets_enabled", value=1)


def _is_of_a_vacuum(store: str) -> bool:
    return store == FIRST or store.startswith(FIRST + ".")


def _add_vacuum(run: Run, old_id: str, entry: Mapping[str, Any] | None) -> Vacuum | None:
    """The row of one vacuum. None: the store says nothing about a vacuum. Every home had the first store."""
    store = FIRST if old_id == "1" else f"{FIRST}.{old_id}"
    data = dict_of(run.stores.files[store].data) if store in run.stores.files else {}
    robot, link = as_dict(data, "robot"), as_dict(data, "link")
    entity = str(robot.get("entity") or link.get("vacuum_entity") or dict_of(entry).get("entity_id") or "")
    address = _address(robot, link, dict_of(entry))
    entity_id = run.entity(entity) if entity.startswith("vacuum.") else None
    if entity_id is None and address is None and not any(data.get(key) for key in ("link", "runs")):
        return None
    is_listed = old_id == "1" or entry is not None
    if not is_listed:
        run.notes.add(store, "vacuum", "vacuum_not_in_the_list", old_id, name=entity or address)
    elif run.db.execute("SELECT 1 FROM vacuum WHERE entity_id = ? AND retired_ms IS NULL", (entity_id,)).fetchone():
        run.notes.add(store, "vacuum", "entity_of_another_vacuum", old_id, name=entity)
        entity_id = None
    is_in_use = is_listed and (entity_id is not None or address is not None)
    source = str(link.get("ref") or "")
    vacuum_id = run.add(
        "vacuum",
        entity_id=entity_id,
        entity_domain="vacuum" if entity_id is not None else None,
        network_address=address,
        map_entity_id=run.entity(source) if source.startswith(("camera.", "image.")) else None,
        list_position=len(run.vacuums),
        shows_live_place=int(link.get("enabled") is not False),
        new_clean_operation_mode=MODES.get(str(robot.get("start_mode"))),
        sends_home_during_outside_cleans=int(robot.get("home_on_error_all") is True),
        collects_wifi_while_driving=int(robot.get("wifi_moving") is True),
        accepted_run_driver=_newest(robot, "ok_kinds"),
        accepted_area_clean_driver=_newest(robot, "ok_area_kinds"),
        calibration_points_influence=INFLUENCES.get(str(robot.get("level")))
        or OLDER_INFLUENCES.get(str(robot.get("use"))),
        retired_ms=None if is_in_use else run.now_ms,
    )
    return Vacuum(vacuum_id, store, data, is_in_use)


def _address(robot: Mapping[str, Any], link: Mapping[str, Any], entry: Mapping[str, Any]) -> str | None:
    """The name or the IP address in the old URL. A user and a password in it never reach the database."""
    of_the_map = str(link.get("ref") or "") if link.get("read") == "url" else ""
    url = str(robot.get("url") or "").strip() or of_the_map or str(entry.get("url") or "")
    try:
        parts = urlsplit(url if "//" in url else f"//{url}")
        host, port = parts.hostname or "", parts.port
    except ValueError:
        return None
    if not host or " " in host or len(host) > 240:
        return None
    return host if port in (None, 80) else f"{host}:{port}"


def _newest(robot: Mapping[str, Any], key: str) -> str | None:
    return next((str(driver) for driver in reversed(as_list(robot, key)) if driver), None)


def _program(vacuum: Vacuum) -> dict[str, Any]:
    return as_dict(as_dict(vacuum.data, "robot"), "beacon")


def _add_program(run: Run, vacuum: Vacuum) -> None:
    program = _program(vacuum)
    if not program:
        return
    enabled, skipped = program.get("on") is True, program.get("bypass")
    run.add(
        "vacuum_beacon_program",
        vacuum_id=vacuum.vacuum_id,
        enabled=int(enabled),
        pauses_outside_cleans=int(program.get("outside") is True),
        # With an outing in it, the choice was for a clean that started already.
        skips_next_clean=int(isinstance(skipped, dict) and not skipped.get("outing")),
        pause_proven=int(program.get("f1") == "passed"),
        avoids_mapping_passes=int(program.get("mapping_failed") is True),
        last_pause_not_resumed=int(enabled and (as_number(program.get("resume_failed")) or 0) > 0),
        disabled_reason=None if enabled else DISABLED_REASONS.get(str(program.get("off_why"))),
    )


def _add_error_stop(run: Run, vacuum: Vacuum) -> None:
    stop = as_dict(as_dict(vacuum.data, "robot"), "trouble")
    stopped_ms = time_ms(stop.get("at"))
    if stopped_ms is not None:
        run.add(
            "vacuum_error_stop",
            at_ms=stopped_ms,
            vacuum_id=vacuum.vacuum_id,
            stopped_ms=stopped_ms,
            room_id=run.house.rooms.get(str(stop.get("room"))),
            error_text=str(stop.get("error") or "") or None,
            outcome=OUTCOMES.get(str(stop.get("what"))),
        )


# -- the presets ----------------------------------------------------------------------------------------------------------


def _add_presets(run: Run, vacuum: Vacuum) -> None:
    segments: dict[str, int] = {}
    for position, preset in enumerate(map(dict_of, as_list(as_dict(vacuum.data, "robot"), "presets"))):
        key, name = str(preset.get("id") or ""), str(preset.get("name") or "")
        if not name:
            run.notes.add(vacuum.store, "vacuum_preset", "preset_not_readable", key)
            continue
        preset_id = vacuum.presets[key] = run.add(
            "vacuum_preset", vacuum_id=vacuum.vacuum_id, name=name, list_position=position
        )
        taken: set[tuple[str, int]] = set()
        for stored in [*as_list(preset, "segments"), *as_list(preset, "rooms")]:
            target = _preset_room(run, vacuum, segments, stored)
            if target is None:
                old = (stored.get("name") or stored.get("id")) if isinstance(stored, dict) else stored
                run.notes.add(vacuum.store, "vacuum_preset", "preset_room_not_found", key, name=name, old_value=old)
            elif target not in taken:
                run.add(
                    "vacuum_preset_room",
                    vacuum_preset_id=preset_id,
                    vacuum_id=vacuum.vacuum_id,
                    list_position=len(taken),
                    **dict([target]),
                )
                taken.add(target)


def _preset_room(run: Run, vacuum: Vacuum, segments: dict[str, int], stored: Any) -> tuple[str, int] | None:
    """The column and the value for one room in a preset: a room in the house by its name, or a segment on the vacuum's
    present map."""
    if not isinstance(stored, dict):
        return ("room_id", run.house.rooms[str(stored)]) if str(stored) in run.house.rooms else None
    key = str(stored.get("id") or "")
    map_id = upgrade_vacuum_maps.present_map(vacuum.line_ups)
    if map_id is None or not key:
        return None
    if key not in segments:
        segments[key] = run.add(
            "vacuum_segment",
            vacuum_map_id=map_id,
            vacuum_id=vacuum.vacuum_id,
            manufacturer_segment_id=key,
            name=str(stored.get("name") or "") or None,
        )
    return "vacuum_segment_id", segments[key]
