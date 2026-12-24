# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The importer of the legacy store files (CONVERSION_PLAN.md, section 8).

A legacy store is a JSON file in Home Assistant's `.storage` folder:

    {"version": 1, "minor_version": 1, "key": "padspan_ha.<name>", "data": ...}

The importer never writes, moves or deletes such a file. For each one it
reads the bytes, takes their sha256, and follows the table `imports`:

    no row for the file          import it, and record its hash
    a row with the same hash     do nothing
    a row with another hash      leave the database as it is, and report the file as changed

One transaction writes a store's rows and its `imports` row, so a crash leaves
neither. A lost database has no row, so the files import again.

A mapper gives one store its final form. `write` puts the store's `data`
object into the database, and `read` gives it back. The round trip of the two
is what the export command returns.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from . import entity_tables
from .tables_generated import BRIDGE_SETTINGS, CHOICE_SETTINGS, ENGINE_STORES

STORE_VERSION = 1
SETTINGS_STORE = "padspan_ha.settings"
PRE_IMPORT_FOLDER = "pre-import"

IMPORTED = "imported"
UNCHANGED = "unchanged"
CHANGED = "changed"
FAILED = "failed"
MISSING = "missing"

# What the round trip of a store allows (CONVERSION_PLAN.md, section 8). The export of a store equals the file's `data`
# object, but for the paths of these two lists. Each list is by store, and each entry gives a path in the form of
# compare.differences with its reason. Each mapper keeps a store's whole document, so no store has an entry.
# A key that a legacy load function adds or changes: the path, and the legacy function that does it.
LOAD_CHANGES: dict[str, dict[str, str]] = {}
# A key that the legacy build writes and the conversion does not carry: the path, and the reason.
NOT_CARRIED: dict[str, dict[str, str]] = {}


class Mapper(Protocol):
    name: str

    def write(self, conn: sqlite3.Connection, data: Any) -> None: ...

    def read(self, conn: sqlite3.Connection) -> Any: ...

    def remove(self, conn: sqlite3.Connection) -> None: ...

    def written(self, conn: sqlite3.Connection) -> bool: ...


@dataclass(frozen=True, slots=True)
class Outcome:
    """What happened to one legacy file. `reason` names a fault with no value from the file."""

    name: str
    action: str
    reason: str = ""


class ImportError_(ValueError):
    """A file that the importer cannot take. Its text holds no value from the file."""


def _dump(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


class JsonRowMapper:
    """A small store that is always read whole: its `data` object is one row of `json_rows`."""

    def __init__(self, name: str) -> None:
        self.name = name

    def write(self, conn: sqlite3.Connection, data: Any) -> None:
        conn.execute("INSERT OR REPLACE INTO json_rows (name, data, updated_at) VALUES (?, ?, ?)", (self.name, _dump(data), time.time()))

    def read(self, conn: sqlite3.Connection) -> Any:
        row = conn.execute("SELECT data FROM json_rows WHERE name = ?", (self.name,)).fetchone()
        return json.loads(row[0]) if row else None

    def remove(self, conn: sqlite3.Connection) -> None:
        conn.execute("DELETE FROM json_rows WHERE name = ?", (self.name,))

    def written(self, conn: sqlite3.Connection) -> bool:
        """Whether the database holds the store, with no read of its data: `read` gives None exactly when this is
        False."""
        return conn.execute("SELECT 1 FROM json_rows WHERE name = ?", (self.name,)).fetchone() is not None


LICENCE_WORDS = ("license", "licence")


def belongs_to_the_bridge(key: str) -> bool:
    """True for a settings key that the engine never stores: a key of the bridge's list, and each licence key.

    A licence key is a key whose name holds a licence word at any place, as `forensics_license_key` does. The rule
    reads the name, so a licence key that no table knows stays out of the engine's database too.
    """
    return key in BRIDGE_SETTINGS or any(word in str(key).lower() for word in LICENCE_WORDS)


class SettingsMapper:
    """The engine's part of the settings store: a person's choices in one table, the product's state in another.

    A key that belongs to the bridge is left out: the bridge imports it into its own store. Another key that no
    table knows is the product's state, so the import loses nothing.
    """

    name = SETTINGS_STORE

    def write(self, conn: sqlite3.Connection, data: Any) -> None:
        if not isinstance(data, dict):
            raise ImportError_("the settings store's data is no object")
        conn.execute("DELETE FROM settings_choices")
        conn.execute("DELETE FROM settings_state")
        for key, value in data.items():
            if belongs_to_the_bridge(key):
                continue
            table = "settings_choices" if key in CHOICE_SETTINGS else "settings_state"
            conn.execute(f"INSERT INTO {table} (key, value) VALUES (?, ?)", (key, _dump(value)))

    def read(self, conn: sqlite3.Connection) -> Any:
        rows = conn.execute("SELECT key, value FROM settings_choices UNION ALL SELECT key, value FROM settings_state").fetchall()
        # The two tables with no row are a store that nobody wrote yet, as a legacy file that does not exist. The
        # settings store's load then takes its defaults, and it asks whether the install is new.
        return {key: json.loads(value) for key, value in rows} if rows else None

    def remove(self, conn: sqlite3.Connection) -> None:
        conn.execute("DELETE FROM settings_choices")
        conn.execute("DELETE FROM settings_state")

    def written(self, conn: sqlite3.Connection) -> bool:
        """Whether one of the two tables holds a row, with no read of a value: `read` gives None exactly when this
        is False."""
        return conn.execute("SELECT 1 FROM settings_choices UNION ALL SELECT 1 FROM settings_state LIMIT 1").fetchone() is not None


def engine_part_of_settings(data: dict) -> dict:
    """The keys of a legacy settings object that the engine imports."""
    return {key: value for key, value in data.items() if not belongs_to_the_bridge(key)}


def mappers() -> dict[str, Mapper]:
    """A mapper for each engine-owned store that has its final form."""
    found: dict[str, Mapper] = {name: JsonRowMapper(name) for name, form in ENGINE_STORES.items() if form == "json_row"}
    found.update(entity_tables.mappers())
    found[SETTINGS_STORE] = SettingsMapper()
    return found


def without_mapper() -> list[str]:
    """Each engine-owned store that has no mapper yet."""
    have = mappers()
    return sorted(name for name in ENGINE_STORES if name not in have)


def read_store(raw: bytes, name: str) -> tuple[Any, str]:
    """The `data` object of a store file and its version, or an ImportError_ that names the fault."""
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ImportError_("the file is no JSON") from None
    if not isinstance(document, dict) or "data" not in document:
        raise ImportError_("the file is no store: it is no object with the key data")
    if document.get("key") != name:
        raise ImportError_("the file's key differs from its name")
    version, minor = document.get("version"), document.get("minor_version", 1)
    if version != STORE_VERSION:
        raise ImportError_(f"the store's version is {version!r}, and the importer takes version {STORE_VERSION}")
    return document["data"], f"{version}.{minor}"


def import_store(conn: sqlite3.Connection, path: Path, mapper: Mapper) -> Outcome:
    """Applies the rule of the table `imports` to one file."""
    if not path.is_file():
        return Outcome(mapper.name, MISSING)
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    row = conn.execute("SELECT sha256 FROM imports WHERE name = ?", (mapper.name,)).fetchone()
    if row is not None:
        return Outcome(mapper.name, UNCHANGED if row[0] == digest else CHANGED)
    try:
        data, version = read_store(raw, mapper.name)
        with conn:
            mapper.write(conn, data)
            conn.execute("INSERT INTO imports (name, sha256, size, store_version, imported_at, result) VALUES (?, ?, ?, ?, ?, ?)",
                         (mapper.name, digest, len(raw), version, time.time(), IMPORTED))
    except ImportError_ as err:
        return Outcome(mapper.name, FAILED, str(err))
    return Outcome(mapper.name, IMPORTED)


def import_all(conn: sqlite3.Connection, storage_dir: Path) -> list[Outcome]:
    """Imports each store that has a mapper, in the order of its name."""
    return [import_store(conn, storage_dir / name, mapper) for name, mapper in sorted(mappers().items())]


def export_store(conn: sqlite3.Connection, name: str) -> Any:
    """The `data` object of one store, as the legacy build keeps it. None when the database holds no such store."""
    mapper = mappers().get(name)
    return mapper.read(conn) if mapper else None


def copy_originals(storage_dir: Path, data_dir: Path) -> list[str]:
    """Copies each legacy PadSpan store into `<data_dir>/pre-import/`, compressed. A copy that exists stays as it is.

    The originals stay in place. The copy keeps the state from the day of the upgrade, because a person who goes back
    to the legacy build for a day can change an original later.
    """
    target = data_dir / PRE_IMPORT_FOLDER
    copied: list[str] = []
    for source in sorted(storage_dir.glob("padspan_ha.*")):
        if not source.is_file():
            continue
        copy = target / f"{source.name}.gz"
        if copy.exists():
            continue
        target.mkdir(parents=True, exist_ok=True)
        with gzip.open(copy, "wb") as handle:
            handle.write(source.read_bytes())
        copied.append(source.name)
    return copied
