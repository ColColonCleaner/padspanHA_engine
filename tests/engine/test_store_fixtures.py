# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The synthetic store files: each one imports and exports equal, and each engine store has a file.

`tests/engine/fixtures/build_store_files.py` writes the files with the legacy
store code of a worktree at the starting commit. The last case runs its check
where such a worktree exists: beside the repository as `starting-commit`, or at
the path in the variable PADSPAN_LEGACY_WORKTREE.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from padspan_engine.storage import db, importer
from padspan_engine.storage.tables_generated import ENGINE_STORES

REPO = Path(__file__).resolve().parents[2]
STORES = REPO / "tests" / "engine" / "fixtures" / "stores"
BUILDER = REPO / "tests" / "engine" / "fixtures" / "build_store_files.py"
UPGRADE_FIXTURE = REPO / "tests_ha" / "upgrade_fixtures" / "v0.38.231.json"
NAMES = sorted(p.name for p in STORES.iterdir() if p.is_file())


@pytest.fixture
def conn(tmp_path):
    connection = db.open_database(tmp_path / "data" / db.DATABASE_NAME)
    yield connection
    connection.close()


def _worktree() -> Path | None:
    named = os.environ.get("PADSPAN_LEGACY_WORKTREE")
    path = Path(named) if named else REPO.parent / "starting-commit"
    return path if (path / "custom_components" / "padspan_ha" / "const.py").is_file() else None


def test_each_engine_store_has_a_synthetic_file_here_or_in_the_upgrade_fixture() -> None:
    house = set(json.loads(UPGRADE_FIXTURE.read_text(encoding="utf-8"))["storage"])
    assert set(NAMES) <= set(ENGINE_STORES)
    assert not set(NAMES) & house
    assert set(ENGINE_STORES) - house == set(NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_each_file_has_the_form_of_a_store_file_with_data(name) -> None:
    document = json.loads((STORES / name).read_text(encoding="utf-8"))
    assert list(document) == ["version", "minor_version", "key", "data"]
    assert document["key"] == name and document["data"]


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


def test_the_legacy_store_code_of_the_starting_commit_writes_the_same_files() -> None:
    worktree = _worktree()
    if worktree is None:
        pytest.skip("no worktree of the starting commit: git worktree add --detach ../starting-commit 9c6fc55a6")
    run = subprocess.run([sys.executable, str(BUILDER), "--worktree", str(worktree), "--check"],
                         capture_output=True, text=True, timeout=300, check=False)
    assert run.returncode == 0, run.stdout + run.stderr
