# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The round trip on a private copy of a real installation's stores (CONVERSION_PLAN.md, section 12).

The check runs only where the environment variable PADSPAN_PRIVATE_DATA names a
folder that holds a copy of a config folder's `.storage` folder, as Home
Assistant keeps it. It reads the copy and never changes it, and its database
lives in a temporary folder.

It prints no value. A failure names the store, the place of the key inside it
and the kind of difference, so a person can send its output as it is.

    PADSPAN_PRIVATE_DATA=<folder> python -m pytest tests/engine/test_private_data.py -s
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

from padspan_engine.storage import folders, startup

VARIABLE = "PADSPAN_PRIVATE_DATA"
PRIVATE = os.environ.get(VARIABLE, "")
pytestmark = pytest.mark.skipif(not PRIVATE, reason=f"the variable {VARIABLE} names no folder with a private copy")


def _hashes(folder: Path) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}


def test_each_engine_store_of_the_private_copy_comes_back_equal_and_the_copy_does_not_change(tmp_path) -> None:
    config = Path(PRIVATE)
    storage = config / startup.STORAGE_FOLDER
    assert storage.is_dir(), f"{VARIABLE} names a folder with no {startup.STORAGE_FOLDER} folder"
    before = _hashes(storage)
    conn = startup.open_database(tmp_path / "data")
    try:
        report = startup.take_legacy_data(conn, config, tmp_path / "data")
        differs, lacking = startup.round_trip(conn, storage)
        frames = {}
        for path in sorted((storage / folders.TRACEBACK_FOLDER).glob("*.jsonl")) if (storage / folders.TRACEBACK_FOLDER).is_dir() else []:
            lines = [line for line in path.read_text(encoding="utf-8").splitlines() if folders._frame_time(line) is not None]
            frames[path.name] = (len(lines), len(folders.export_traceback_segment(conn, path.stem)))
        again = startup.take_legacy_data(conn, config, tmp_path / "data")
    finally:
        conn.close()
    told = report.as_dict()
    print(f"\nimported: {len(told['imported'])} files. The installation lacks: {', '.join(lacking) or 'no engine store'}")
    for failed in told["failed"]:
        print(f"not imported: {failed['name']}: {failed['reason']}")
    for name, lines in differs.items():
        for line in lines:
            print(f"differs: {name}: {line}")
    for name, (in_file, in_database) in frames.items():
        if in_file != in_database:
            print(f"differs: {folders.TRACEBACK_FOLDER}/{name}: {in_file} frames in the file and {in_database} in the database")
    assert told["failed"] == [], "a store file was not imported"
    assert differs == {}, "a store came back with a difference"
    assert all(in_file == in_database for in_file, in_database in frames.values()), "a Traceback segment came back with another count"
    assert again.as_dict()["imported"] == [] and again.as_dict()["changed"] == [], "a second import took a file again"
    assert _hashes(storage) == before, "the check changed a file of the private copy"
