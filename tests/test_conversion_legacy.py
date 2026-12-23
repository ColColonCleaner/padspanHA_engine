# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""tools/conversion/legacy.py finds the worktree of the starting commit, where the tools read the legacy build."""
from __future__ import annotations

import subprocess

import pytest

from tests.legacy_worktree import WORKTREE, legacy, needs_legacy_worktree


def _checkout(folder):
    mark = folder / legacy.MARK
    mark.parent.mkdir(parents=True)
    mark.write_text("DOMAIN = 'padspan_ha'\n", encoding="utf-8")
    return folder


def test_the_default_place_is_beside_the_repository() -> None:
    assert legacy.DEFAULT == legacy.ROOT.parent / "starting-commit"


def test_a_folder_with_the_legacy_integration_is_found_and_a_folder_without_it_is_not(tmp_path) -> None:
    assert legacy.find({}, tmp_path / "absent") is None
    (tmp_path / "empty").mkdir()
    assert legacy.find({}, tmp_path / "empty") is None
    assert legacy.find({}, _checkout(tmp_path / "tree")) == (tmp_path / "tree").resolve()


def test_the_variable_names_another_path_and_wins_over_the_default(tmp_path) -> None:
    named, default = _checkout(tmp_path / "named"), _checkout(tmp_path / "default")
    assert legacy.find({legacy.VARIABLE: str(named)}, default) == named.resolve()
    assert legacy.find({legacy.VARIABLE: str(tmp_path / "absent")}, default) is None


def test_root_ends_the_run_with_the_command_that_makes_the_worktree(tmp_path) -> None:
    with pytest.raises(SystemExit) as stop:
        legacy.root({}, tmp_path / "absent")
    assert legacy.HOW in str(stop.value) and legacy.STARTING_COMMIT in legacy.HOW
    assert legacy.root({}, _checkout(tmp_path / "tree")) == (tmp_path / "tree").resolve()


@needs_legacy_worktree
def test_the_worktree_is_at_the_starting_commit_with_no_change() -> None:
    head = subprocess.run(["git", "-C", str(WORKTREE), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    assert head.startswith(legacy.STARTING_COMMIT)
    status = subprocess.run(["git", "-C", str(WORKTREE), "status", "--porcelain"], capture_output=True, text=True, check=True).stdout
    assert status.strip() == "", "the worktree is the reference, and a file in it changed"
