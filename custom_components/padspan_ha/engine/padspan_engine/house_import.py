# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""The parts of the house import (padspan_ha.house_import) that a rule of the engine needs: the refusal of a plan or a file, and the path of a file under Home Assistant's config folder.

The import itself is still in the legacy file of the same name (house_import.py), which imports these names from here. The engine's import of the model libraries (house3d_models.py) reads them.
"""
from __future__ import annotations

from pathlib import Path


class PlanError(ValueError):
    """The plan file cannot be imported as written: its message names the field."""


def resolve_config_file(config_dir: str, rel: str) -> Path:
    """A file's path, which must lie under the config folder: the plan file, or a new map's image."""
    base = Path(config_dir).resolve()
    path = (base / rel).resolve()
    if base not in path.parents or not path.is_file():
        raise PlanError(f"{rel}: no file of that name under the config folder")
    return path
