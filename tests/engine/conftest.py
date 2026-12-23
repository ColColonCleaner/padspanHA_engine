# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's tests import `padspan_engine` as a top-level package, as the engine's own process does."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ENGINE_DIR = Path(__file__).resolve().parents[2] / "custom_components" / "padspan_ha" / "engine"
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))


@pytest.fixture(autouse=True)
def _fresh_quiet_error_counts():
    """The counts of the quietly handled errors (quiet_errors.py) live for the whole process. Each test starts from none."""
    from padspan_engine import quiet_errors
    quiet_errors.reset()
    yield


@pytest.fixture(scope="session", autouse=True)
def _name_tables():
    """The built-in name tables (device_tables.py), read once for the session, so any test can read a maker."""
    from padspan_engine import device_tables
    device_tables.load_tables()
