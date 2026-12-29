# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""tools/parity/map_table.py derives the sides and the views of each parity row.

Each case uses made-up rows and tables. tools/conversion/checks.json runs the
tool's check of the committed map.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "parity" / "map_table.py"
PKG = "custom_components/padspan_ha/"
MODULES = {PKG + "solver.py": "engine", PKG + "store.py": "split", PKG + "lights.py": "bridge", PKG + "ws_maps.py": "command",
           PKG + "old.py": "retire"}
COMMANDS = {"padspan_ha/maps_list": "engine", "padspan_ha/wled_get": "bridge"}


def _load():
    spec = importlib.util.spec_from_file_location("parity_map", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mt = _load()


def _place(files: list[str], commands: tuple = ()) -> dict:
    return mt.place({"id": "P0001", "files": files, "commands": list(commands)}, MODULES, COMMANDS)


def test_a_module_gives_its_side_and_a_split_module_gives_both() -> None:
    assert _place([PKG + "solver.py"])["sides"] == ["engine"]
    assert _place([PKG + "lights.py"])["sides"] == ["bridge"]
    assert _place([PKG + "store.py"])["sides"] == ["engine", "bridge"]


def test_a_file_of_the_panel_gives_the_client_and_a_view_file_gives_its_name() -> None:
    entry = _place([PKG + "www/padspan-ha/views/calibration.js", PKG + "www/padspan-ha/panel.js", PKG + "www/padspan-ha/styles.css"])
    assert entry == {"sides": ["client"], "views": ["calibration"], "topics": []}


def test_a_row_takes_the_topic_of_each_of_its_commands_that_is_a_read_of_a_topic() -> None:
    row = {"id": "P0001", "files": [PKG + "ws_maps.py"], "commands": ["padspan_ha/maps_list", "padspan_ha/status", "padspan_ha/maps_delete"]}
    topics = {"padspan_ha/maps_list": "maps", "padspan_ha/status": "status"}
    assert mt.place(row, MODULES, COMMANDS, topics)["topics"] == ["maps", "status"]
    assert mt.place(row, MODULES, COMMANDS)["topics"] == []


def test_a_file_of_handlers_gives_no_side_and_its_command_does() -> None:
    assert _place([PKG + "ws_maps.py"])["sides"] == []
    assert _place([PKG + "ws_maps.py"], ("padspan_ha/maps_list",))["sides"] == ["engine"]
    assert _place([PKG + "ws_maps.py"], ("padspan_ha/maps_list", "padspan_ha/wled_get"))["sides"] == ["engine", "bridge"]


def test_a_module_that_the_rebuild_does_not_carry_gives_no_side() -> None:
    assert _place([PKG + "old.py"])["sides"] == []


def test_a_blueprint_and_a_file_of_the_integration_that_is_no_module_give_the_bridge() -> None:
    assert _place(["blueprints/automation/padspan_ha/room_lights.yaml"])["sides"] == ["bridge"]
    assert _place([PKG + "strings.json", PKG + "translations/de.json"])["sides"] == ["bridge"]


def test_a_row_of_tools_scripts_documents_and_tests_alone_gives_tools() -> None:
    assert _place(["scripts/build_manual_reference.py", "docs/manual/D-for-developers.md", "tests/test_manual_reference.py"])["sides"] == ["tools"]
    assert _place(["tests/test_x.py", PKG + "solver.py"])["sides"] == ["engine"]


def test_the_sides_have_one_order() -> None:
    entry = _place([PKG + "www/padspan-ha/panel.js", PKG + "lights.py", PKG + "solver.py"])
    assert entry["sides"] == ["engine", "bridge", "client"]


def test_a_row_with_no_side_is_a_fault_and_the_counts_sum_to_the_rows() -> None:
    rows = [{"id": "P0001", "files": [PKG + "solver.py"], "commands": []}, {"id": "P0002", "files": ["LICENSE"], "commands": []},
            {"id": "P0003", "files": [PKG + "solver.py", PKG + "www/padspan-ha/panel.js"], "commands": []}]
    table, faults = mt.build_map(rows, MODULES, COMMANDS)
    assert faults == ["P0002: its files and its commands give no side"]
    assert table["counts"] == {"": 1, "engine": 1, "engine and client": 1}
    assert sum(table["counts"].values()) == len(rows)
