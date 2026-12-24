# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
# See LICENSE file or https://www.gnu.org/licenses/gpl-3.0.html
"""house3d_models.py: Sweet Home 3D furniture libraries (.sh3f) for Live Aboard (Projects T0389 A225).

The import reads a library's PluginFurnitureCatalog.properties, writes each piece's model, materials and pictures under
the models folder with a catalog.json, refuses a path that leaves the folder or a file type it does not serve, and
keeps to its size limits. A dry run writes nothing.

This file keeps the case of the bridge's action description. The cases of the library's rules and of the engine's two
commands are in tests/engine/test_house3d_models.py and tests/engine/test_house3d_models_engine.py."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha"


def test_the_action_is_described_in_services_yaml() -> None:
    services = yaml.safe_load((ROOT / "services.yaml").read_text(encoding="utf-8"))
    assert set(services["models_import"]["fields"]) == {"file", "library", "dry_run"}
    assert services["models_import"]["fields"]["dry_run"]["default"] is True
