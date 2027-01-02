# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The upgrade from the pre-engine version (docs/07_UPGRADE.md): one run that turns the store files into a database.

The run builds a complete database in a file with the ending `.part`, in one transaction. Only then does the file get
its name. So a stop in the middle leaves no database, and the next start begins again. The connection has no triggers
for the configuration changes, because the upgrade is no act that a person can undo.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from . import (
    upgrade_acts,
    upgrade_ai_acts,
    upgrade_ai_sessions,
    upgrade_calibration,
    upgrade_captures,
    upgrade_client,
    upgrade_configuration,
    upgrade_corrections,
    upgrade_devices,
    upgrade_entities,
    upgrade_files,
    upgrade_findings,
    upgrade_floor_components,
    upgrade_floorplan_files,
    upgrade_floorplans,
    upgrade_furniture,
    upgrade_guests,
    upgrade_history,
    upgrade_house,
    upgrade_light_groups,
    upgrade_lights,
    upgrade_objects,
    upgrade_old_keys,
    upgrade_outings,
    upgrade_rules,
    upgrade_scanners,
    upgrade_subzones,
    upgrade_vacuums,
    upgrade_viewer,
)
from .storage import database_file
from .storage.configuration_changes import author_id
from .storage.connection import connect, transaction
from .upgrade_files import UpgradeRefused
from .upgrade_notes import Notes
from .upgrade_run import NO_FACTS, UPGRADE, Facts, Run


def _configuration(run: Run) -> None:
    for key, value in upgrade_configuration.convert(run.stores.data("settings"), run.notes).items():
        run.add("configuration_general", configuration_key=key, value=value)


# The parts, in the order in which the rows need each other. The first ones create everything that a person can
# undo.
HOUSE_PARTS: tuple[Callable[[Run], None], ...] = (
    _configuration,
    upgrade_house.create,
    # It creates the floorplan of each vacuum's map, so the floorplans come after it.
    upgrade_vacuums.create,
    upgrade_floorplans.create,
    upgrade_floorplan_files.create,
    upgrade_floor_components.create,
    upgrade_scanners.create,
    upgrade_devices.create,
    upgrade_entities.create,
    upgrade_furniture.create,
    upgrade_objects.create,
    upgrade_subzones.create,
)
LATER_PARTS: tuple[Callable[[Run], None], ...] = (
    upgrade_viewer.create,
    upgrade_client.create,
    upgrade_outings.create,
    upgrade_calibration.create,
    upgrade_findings.create,
    upgrade_history.create,
    upgrade_captures.create,
    upgrade_rules.create,
    upgrade_guests.create,
    upgrade_lights.create,
    upgrade_light_groups.create,
    upgrade_rules.add_automatic_recipient,
    upgrade_ai_sessions.create,
    upgrade_old_keys.create,
)


def is_needed(config_dir: Path, data_dir: Path) -> bool:
    """True when the home has store files from the pre-engine version and no database."""
    return not (data_dir / database_file.DATABASE_NAME).exists() and bool(upgrade_files.store_paths(config_dir))


def run_upgrade(
    config_dir: Path,
    data_dir: Path,
    now_ms: int,
    *,
    facts: Facts = NO_FACTS,
    continue_without: frozenset[str] = frozenset(),
) -> Notes:
    """Creates the database of a home from its store files, and gives the list for a person.

    `facts` holds Home Assistant's floors and areas. `continue_without` names each file that nothing can read and that a
    person gave up. An error creates no database and changes no store file.
    """
    target = data_dir / database_file.DATABASE_NAME
    if target.exists():
        raise UpgradeRefused("the home has a database, and the upgrade runs only once")
    stores = upgrade_files.read_stores(config_dir, continue_without=continue_without)
    upgrade_files.copy_stores(config_dir, data_dir, stores)
    part = database_file.new_part(target)
    database_file.create_tables(part)
    with closing(connect(part)) as db:
        with transaction(db):
            run = Run(db, config_dir, stores, author_id(db, UPGRADE), now_ms, facts, data_dir)
            for fill in (*HOUSE_PARTS, *LATER_PARTS):
                fill(run)
            acts = (*upgrade_corrections.past_acts(run), *upgrade_ai_acts.past_acts(run))
            upgrade_acts.create(run, (*HOUSE_PARTS, upgrade_calibration.create), acts)
            _write_report(run)
        database_file.full_check(db)
    database_file.finish_part(part, target)
    return run.notes


def _write_report(run: Run) -> None:
    """One row for each store file, and one for each note under its file. A note about a file that the home does not have
    goes under the first file."""
    for file in run.stores.files.values():
        run.add("upgrade_store_file", store_file_name=file.name, file_sha256=file.sha256, outcome=file.outcome)
    numbers: dict[str, int] = {}
    for note in run.notes.found:
        store = note.store if note.store in run.stores.files else min(run.stores.files)
        number = numbers[store] = numbers.get(store, 0) + 1
        run.add(
            "upgrade_note",
            store_file_name=store,
            note_number=number,
            record_type=note.record_type,
            pre_engine_key=note.key,
            note_type=note.note_type,
            record_name=note.name,
            old_value=note.old_value,
            new_value=note.new_value,
        )


def changed_stores(config_dir: Path, recorded: dict[str, str]) -> list[str]:
    """The store files that differ from the ones that the upgrade read, by the hashes in `upgrade_store_file`. Nothing
    reads them again, and a person gets a notice (docs/07_UPGRADE.md, 7.3.3)."""
    present = {path.name: path for path in upgrade_files.store_paths(config_dir)}
    return [name for name, path in present.items() if upgrade_files.hash_of(path) != recorded.get(name)]
