# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The pre-engine version's store files: which ones exist, what they hold, and their copy (docs/07_UPGRADE.md, 7.2, 7.3).

The engine opens each file only to read it. It reads all of them before the upgrade creates the first row.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import upgrade_configuration
from .storage import database_file

STORAGE = ".storage"
COPY_FOLDER = "pre-upgrade"
PREFIX = "padspan_ha."
UNREADABLE = ".unreadable."
# The stores whose data belongs to the engine. Each other file of PadSpan HA is the bridge's, and the engine neither
# reads nor copies it, because it can hold a license key or the password of a vacuum.
ENGINE_STORES = (
    "adaptive",
    "calibration",
    "capture",
    "devices",
    "fabric",
    "findmy_bridge",
    "follow_alerts",
    "forensics",
    "guests",
    "house3d",
    "label_links",
    "location_truth",
    "lost_and_found",
    "maps",
    "model",
    "movement_history",
    "object_history",
    "objects",
    "plan_ai",
    "public_addresses",
    "robot_beacon",
    "robot_beacon_tighten",
    "settings",
    "shared_beacons",
    "subzones",
    "traceback",
    "vacuum",
    "wled_looks",
)
# Each vacuum after the first one has a store of its own, such as `padspan_ha.vacuum.2`. The file `vacuum_auth` and the
# ones like it hold passwords, and this pattern does not match them.
LATER_VACUUM = re.compile(r"vacuum\.\d+")


class UpgradeRefused(Exception):
    """The upgrade cannot run, and it changed nothing. `store` names the file that a person must look at."""

    def __init__(self, message: str, store: str = "") -> None:
        super().__init__(message)
        self.store = store


@dataclass(frozen=True, slots=True)
class StoreFile:
    """One store file that the engine found. `data` is None when nothing could read the file."""

    name: str
    sha256: str
    data: Any = None

    @property
    def outcome(self) -> str:
        """The word for `upgrade_store_file.outcome`."""
        return "unreadable" if self.data is None else "read"


@dataclass(slots=True)
class StoreFiles:
    """All store files that belong to the engine, by their names."""

    files: dict[str, StoreFile] = field(default_factory=dict)

    def data(self, store: str) -> Any:
        """What a store holds, such as `data("fabric")`. An empty object when the home has no such store."""
        found = self.files.get(PREFIX + store)
        return found.data if found is not None and found.data is not None else {}


def store_paths(config_dir: Path) -> list[Path]:
    """The engine's store files in a home, and each one that the pre-engine version itself set aside as unreadable."""
    return [
        path
        for path in sorted((config_dir / STORAGE).glob(PREFIX + "*"))
        if path.is_file() and _is_the_engines(path.name)
    ]


def _is_the_engines(name: str) -> bool:
    store = name.partition(UNREADABLE)[0].removeprefix(PREFIX)
    return store in ENGINE_STORES or LATER_VACUUM.fullmatch(store) is not None


def read_stores(config_dir: Path, *, continue_without: frozenset[str] = frozenset()) -> StoreFiles:
    """Reads each store file. One that nothing can read stops the upgrade, unless a person said to continue without it."""
    found = StoreFiles()
    for path in store_paths(config_dir):
        content = path.read_bytes()
        sha256 = hashlib.sha256(content).hexdigest()
        if UNREADABLE in path.name or path.name in continue_without:
            found.files[path.name] = StoreFile(path.name, sha256)
            continue
        found.files[path.name] = StoreFile(path.name, sha256, _data_of(path.name, content))
    return found


def hash_of(path: Path) -> str:
    """The SHA-256 hash of a store file, as `upgrade_store_file` holds it."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _data_of(name: str, content: bytes) -> Any:
    """What Home Assistant's `Store` wrote: an object with the version, the store's own name and its data."""
    try:
        document = json.loads(content)
    except ValueError as error:
        raise UpgradeRefused(f"the store file {name} is not readable: {error}", name) from error
    if (
        not isinstance(document, dict)
        or document.get("key") != name
        or not isinstance(document.get("data"), (dict, list))
    ):
        raise UpgradeRefused(f"the file {name} does not hold a store of PadSpan HA", name)
    if document.get("version") != 1:
        raise UpgradeRefused(
            f"the store file {name} has the version {document.get('version')}, and the upgrade reads version 1", name
        )
    return document["data"]


def copy_stores(config_dir: Path, data_dir: Path, stores: StoreFiles) -> None:
    """Writes a compressed copy of each store file into the engine's folder. The configuration's copy has only the
    keys that the engine reads, so no license key and no sign-in data reaches that folder."""
    folder = data_dir / COPY_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    for name, file in stores.files.items():
        if name.partition(UNREADABLE)[0] == upgrade_configuration.STORE:
            if not isinstance(file.data, dict):
                continue  # nothing can tell the engine's keys from the others in it
            content = json.dumps(
                {key: value for key, value in file.data.items() if key in ENGINE_KEYS}, ensure_ascii=False
            ).encode()
        else:
            content = (config_dir / STORAGE / name).read_bytes()
        target = folder / f"{name}.gz"
        part = database_file.new_part(target)
        part.write_bytes(gzip.compress(content, mtime=0))
        database_file.finish_part(part, target)


# The keys that the engine reads in the old configuration. A key that is not here never leaves the original file.
ENGINE_KEYS = upgrade_configuration.OLD_KEYS
