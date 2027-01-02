# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's tests import the package `padspan_engine`, which the engine's own launcher makes from its folder."""

from __future__ import annotations

import importlib.util
from pathlib import Path

LAUNCHER = Path(__file__).resolve().parents[2] / "custom_components" / "padspan_ha" / "engine" / "run_padspan_engine.py"


def _load_launcher():
    spec = importlib.util.spec_from_file_location("run_padspan_engine", LAUNCHER)
    launcher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)
    return launcher


_load_launcher().load_package()
