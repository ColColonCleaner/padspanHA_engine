# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The suite's shared pytest support: the run's log, and nothing of Home Assistant.

A test of the engine gets its support from tests/engine/conftest.py. No module
named `homeassistant` enters `sys.modules` here, so a test of the engine runs
as the engine's own process does.

The legacy suite's stand-ins for the `homeassistant` package, MockHass and
MockStore left this file when the first legacy modules moved into the engine
package (CONVERSION_PLAN.md, section 2). The worktree of the starting commit
holds them, in its own tests/conftest.py. A legacy test file that still sits in
this folder fails at its import, as the legacy module that it tests does, until
its phase ports it or deletes it.
"""
from __future__ import annotations

# The run's log: a line for each test with its result and time, a line every few seconds while a test runs, and the
# longest test files first (tests/run_log.py). Hooks in a conftest module are found by their names.
from tests.run_log import (  # noqa: F401
    pytest_collection_modifyitems, pytest_configure, pytest_report_teststatus, pytest_runtest_logreport,
    pytest_runtest_logstart, pytest_sessionfinish,
)
