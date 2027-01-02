# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The upgrade from the pre-engine version (docs/07_UPGRADE.md): one run that turns the store files into a database.

The run builds a complete database in a file with the ending `.part`, in one transaction. Only then does the file get
its name. So a stop in the middle leaves no database, and the next start begins again. The connection has no triggers
for the configuration changes, because the upgrade is no act that a person can undo.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import upgrade_configuration, upgrade_files
from .storage import database_file
from .storage.configuration_changes import Author, author_id
from .storage.connection import connect, transaction
from .upgrade_files import StoreFiles, UpgradeRefused
from .upgrade_notes import Notes

UPGRADE = Author("upgrade")


@dataclass(slots=True)
class Run:
    """One upgrade while it runs. Each part reads its stores from `stores`, creates rows with `add`, and says in `notes`
    what it omitted or changed."""

    db: sqlite3.Connection
    stores: StoreFiles
    author_id: int
    now_ms: int
    notes: Notes = field(default_factory=Notes)

    def add(self, table: str, *, at_ms: int | None = None, **values: Any) -> int:
        """Creates one row and gives its `id`. `at_ms` is the time in the old file, where it has one."""
        time = self.now_ms if at_ms is None else at_ms
        row = values | {
            "created_ms": time,
            "created_by": self.author_id,
            "updated_ms": time,
            "updated_by": self.author_id,
        }
        done = self.db.execute(
            f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values())
        )
        return done.lastrowid or 0


def _configuration(run: Run) -> None:
    for key, value in upgrade_configuration.convert(run.stores.data("settings"), run.notes).items():
        run.add("configuration_general", configuration_key=key, value=value)


# The parts, in the order in which the rows need each other.
PARTS: tuple[Callable[[Run], None], ...] = (_configuration,)


def is_needed(config_dir: Path, data_dir: Path) -> bool:
    """True when the home has store files from the pre-engine version and no database."""
    return not (data_dir / database_file.DATABASE_NAME).exists() and bool(upgrade_files.store_paths(config_dir))


def run_upgrade(
    config_dir: Path, data_dir: Path, now_ms: int, *, continue_without: frozenset[str] = frozenset()
) -> Notes:
    """Creates the database of a home from its store files, and gives the list for a person.

    `continue_without` names each file that nothing can read and that a person gave up. An error creates no database
    and changes no store file.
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
            run = Run(db, stores, author_id(db, UPGRADE), now_ms)
            for fill in PARTS:
                fill(run)
            _write_report(run)
        database_file.full_check(db)
    database_file.finish_part(part, target)
    return run.notes


def _write_report(run: Run) -> None:
    """One row for each store file, and one for each note under its file."""
    for file in run.stores.files.values():
        run.add("upgrade_store_file", store_file_name=file.name, file_sha256=file.sha256, outcome=file.outcome)
    numbers: dict[str, int] = {}
    for note in run.notes.found:
        number = numbers[note.store] = numbers.get(note.store, 0) + 1
        run.add(
            "upgrade_note",
            store_file_name=note.store,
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
