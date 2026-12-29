# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The synthetic store files: each one imports and exports equal, and each engine store has a file.

`tests/engine/fixtures/build_store_files.py` writes the files with the legacy
store code of the worktree at the starting commit (tools/conversion/legacy.py).
tools/conversion/checks.json runs its check, which compares each byte.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from padspan_engine.storage import db, importer
from padspan_engine.storage.tables_generated import ENGINE_STORES

REPO = Path(__file__).resolve().parents[2]
STORES = REPO / "tests" / "engine" / "fixtures" / "stores"
UPGRADE_FIXTURE = REPO / "tests_ha" / "upgrade_fixtures" / "v0.38.231.json"
NAMES = sorted(p.name for p in STORES.iterdir() if p.is_file())


@pytest.fixture
def conn(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    connection.close()


def test_each_engine_store_has_a_synthetic_file_here_or_in_the_upgrade_fixture() -> None:
    house = set(json.loads(UPGRADE_FIXTURE.read_text(encoding="utf-8"))["storage"])
    assert set(NAMES) <= set(ENGINE_STORES)
    assert not set(NAMES) & house
    assert set(ENGINE_STORES) - house == set(NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_each_file_imports_and_exports_equal(conn, tmp_path, name) -> None:
    folder = tmp_path / ".storage"
    folder.mkdir()
    shutil.copyfile(STORES / name, folder / name)
    outcome = importer.import_store(conn, folder / name, importer.mappers()[name])
    assert outcome.action == importer.IMPORTED, outcome
    assert importer.export_store(conn, name) == json.loads((STORES / name).read_text(encoding="utf-8"))["data"]


def test_the_files_import_twice_with_no_change(conn, tmp_path) -> None:
    folder = tmp_path / ".storage"
    shutil.copytree(STORES, folder)
    first = {o.name: o.action for o in importer.import_all(conn, folder)}
    assert all(first[name] == importer.IMPORTED for name in NAMES)
    dump = "\n".join(conn.iterdump())
    second = {o.name: o.action for o in importer.import_all(conn, folder)}
    assert all(second[name] == importer.UNCHANGED for name in NAMES)
    assert "\n".join(conn.iterdump()) == dump
