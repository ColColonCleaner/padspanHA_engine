# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The legacy modules that moved into the engine package in Phase 1 (CONVERSION_PLAN.md, section 12), by a run.

A fresh interpreter imports each moved module with the standard library alone,
the name tables answer from the engine package, and the inventory of the
bridge's inputs is current with the module table. The place of each moved
module and the names that it imports are properties of the tree, and
tools/conversion/static_checks.py holds them.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from tests.legacy_worktree import needs_legacy_worktree

REPO =Path(__file__).resolve().parents[2]
LEGACY_FOLDER = REPO / "custom_components" / "padspan_ha"
ENGINE = LEGACY_FOLDER / "engine"
PACKAGE = ENGINE / "padspan_engine"
TABLES = REPO / "tools" / "conversion" / "tables"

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
    """Each pure module of the engine's side, and each module that moved with its importer."""
    closure = json.loads((TABLES / "closure.json").read_text(encoding="utf-8"))["modules"]
    sides = json.loads((TABLES / "modules.json").read_text(encoding="utf-8"))["modules"]
    with_importer = json.loads((TABLES / "modules-on-each-side.json").read_text(encoding="utf-8"))["moved_with_its_importer"]["modules"]
    pure = [name for name, row in closure.items() if row["class"] == "pure" and sides[name]["side"] == "engine"]
    return sorted([*pure, *with_importer])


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


@needs_legacy_worktree
def test_the_inputs_inventory_is_current_with_the_module_table() -> None:
    """A move changes a module's side in modules.json, and ha-inputs.json lists each module by that side. This file
    runs at each move, so the inventory cannot stay behind the module table until the whole check list runs."""
    run = subprocess.run([sys.executable, str(REPO / "tools" / "conversion" / "ha_inputs.py"), "--check", str(TABLES / "ha-inputs.json")],
                         cwd=REPO, capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stdout + run.stderr
