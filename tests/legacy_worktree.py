# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""A mark for a test that reads the legacy build from the worktree of the starting commit.

    from tests.legacy_worktree import needs_legacy_worktree

    @needs_legacy_worktree
    def test_the_committed_table_is_current(): ...

Such a test skips itself where the worktree is absent. tools/conversion/run_checks.py
refuses to run the phase's checks without the worktree, so a skip never hides a check there.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("conversion_legacy_for_tests", Path(__file__).resolve().parents[1] / "tools" / "conversion" / "legacy.py")
legacy = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(legacy)

WORKTREE = legacy.find()
needs_legacy_worktree = pytest.mark.skipif(WORKTREE is None, reason=f"no worktree of the starting commit: {legacy.HOW}")
