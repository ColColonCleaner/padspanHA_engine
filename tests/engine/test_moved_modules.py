# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The legacy modules that moved into the engine package in Phase 1 (CONVERSION_PLAN.md, section 12).

The closure table names each module that imports no `homeassistant` module and
takes no `hass` object, and the module table gives each one its side. A module
with the class `pure` and the side `engine` sits in the engine package, and no
longer in the integration's folder.
"""
from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

REPO =Path(__file__).resolve().parents[2]
LEGACY_FOLDER = REPO / "custom_components" / "padspan_ha"
ENGINE = LEGACY_FOLDER / "engine"
PACKAGE = ENGINE / "padspan_engine"
TABLES = REPO / "tools" / "conversion" / "tables"
# A module that moved with a pure module that imports it. Its one function with a `hass` parameter went.
MOVED_WITH_ITS_IMPORTER = {"device_tables": "ble_enrichment"}

IMPORT_EACH = """
import importlib, json, sys
names = json.loads(sys.argv[1])
failed = {}
for name in names:
    try:
        importlib.import_module("padspan_engine." + name)
    except Exception as err:
        failed[name] = type(err).__name__ + ": " + str(err)
tops = sorted({m.split(".")[0] for m in sys.modules})
print(json.dumps({"failed": failed, "tops": tops, "stdlib": sorted(sys.stdlib_module_names)}))
"""


def _moved() -> list[str]:
    closure = json.loads((TABLES / "closure.json").read_text(encoding="utf-8"))["modules"]
    sides = json.loads((TABLES / "modules.json").read_text(encoding="utf-8"))["modules"]
    pure = [name for name, row in closure.items() if row["class"] == "pure" and sides[name]["side"] == "engine"]
    return sorted([*pure, *MOVED_WITH_ITS_IMPORTER])


def test_the_tables_name_31_pure_engine_modules_and_one_more_moved_with_its_importer() -> None:
    assert len(_moved()) == 32
    sides = json.loads((TABLES / "modules.json").read_text(encoding="utf-8"))["modules"]
    for name, importer in MOVED_WITH_ITS_IMPORTER.items():
        assert sides[name]["side"] == "engine" and sides[name]["closure"] == "hass_object"
        assert f"from . import {name}" in (PACKAGE / f"{importer}.py").read_text(encoding="utf-8")


def test_each_moved_module_is_in_the_engine_package_and_no_longer_in_the_integrations_folder() -> None:
    for name in _moved():
        assert (PACKAGE / f"{name}.py").is_file(), f"{name}.py is not in the engine package"
        assert not (LEGACY_FOLDER / f"{name}.py").exists(), f"{name}.py is still in the integration's folder"


def test_no_moved_module_takes_a_hass_object() -> None:
    for name in _moved():
        tree = ast.parse((PACKAGE / f"{name}.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.arg):
                assert node.arg != "hass", f"{name}.py, line {node.lineno}: a parameter named hass"
            elif isinstance(node, ast.Name):
                assert node.id != "hass", f"{name}.py, line {node.lineno}: the name hass"


def test_a_fresh_interpreter_imports_each_moved_module_with_the_standard_library_alone() -> None:
    run = subprocess.run([sys.executable, "-c", IMPORT_EACH, json.dumps(_moved())], cwd=ENGINE, capture_output=True, text=True,
                         timeout=120, check=False, env={"PYTHONPATH": str(ENGINE), "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")})
    assert run.returncode == 0, run.stderr
    result = json.loads(run.stdout)
    assert result["failed"] == {}
    outside = [top for top in result["tops"] if top not in result["stdlib"] and top != "padspan_engine" and not top.startswith("_")]
    assert outside == [], f"an import of a moved module loads {outside}"


def test_the_name_tables_moved_with_their_module_and_answer() -> None:
    assert sorted(p.name for p in (PACKAGE / "data").iterdir()) == ["bt_companies.tsv", "bt_members.tsv", "mac_makers.bin"]
    assert not (LEGACY_FOLDER / "data").exists()
    from padspan_engine import device_tables
    device_tables.load_tables()
    sizes = device_tables.table_sizes()
    assert all(count > 100 for count in sizes.values()), sizes
    assert "Apple" in (device_tables.company(0x004C) or "")
