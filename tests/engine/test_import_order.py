# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Each module of the engine package imports as the first one of a program.

A test file, a tool and the engine's launcher each import some module of the package first, and which one is first
differs. Two modules that import each other can each import well after a third one and fail as the first one. So
this file imports each module of the package first, once each, in one fresh interpreter: before each import it
removes the package's modules from `sys.modules`.

A module of handlers imports the registry's names from `command_registry.py`, and `commands.py` imports each module
of handlers. The second case holds that no module but `commands.py` and the engine's process imports `commands.py`,
which is the rule that keeps those imports free of a circle.
"""
from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[2] / "custom_components" / "padspan_ha" / "engine"
PACKAGE = ENGINE / "padspan_engine"
EACH_FIRST = """
import importlib, json, sys
failed = {}
for name in json.loads(sys.argv[1]):
    for key in [k for k in sys.modules if k == "padspan_engine" or k.startswith("padspan_engine.")]:
        del sys.modules[key]
    try:
        importlib.import_module("padspan_engine." + name)
    except Exception as err:
        failed[name] = type(err).__name__ + ": " + str(err)
print(json.dumps(failed))
"""
# Each module that may import `commands.py`: the engine's process, which runs a command.
MAY_IMPORT_COMMANDS = ("process",)


def _modules() -> list[str]:
    found = []
    for path in sorted(PACKAGE.rglob("*.py")):
        parts = path.relative_to(PACKAGE).with_suffix("").parts
        if "__pycache__" in parts or parts[-1] == "__init__":
            continue
        found.append(".".join(parts))
    return found


def test_each_module_of_the_engine_package_imports_as_the_first_one() -> None:
    names = _modules()
    assert len(names) > 100 and "commands" in names and "snapshot_builder" in names and "storage.db" in names
    run = subprocess.run([sys.executable, "-c", EACH_FIRST, json.dumps(names)], cwd=ENGINE, capture_output=True, text=True,
                         timeout=600, check=False, env={"PYTHONPATH": str(ENGINE), "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")})
    assert run.returncode == 0, run.stderr[-4000:]
    failed = json.loads(run.stdout.strip().splitlines()[-1])
    assert failed == {}, f"{len(failed)} modules fail as the first import of a program: {failed}"


def test_no_module_of_handlers_imports_the_module_that_imports_them() -> None:
    importers = []
    for path in sorted(PACKAGE.glob("*.py")):
        if path.stem in ("commands", *MAY_IMPORT_COMMANDS):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level == 1 and (
                    node.module == "commands" or (node.module is None and any(a.name == "commands" for a in node.names))):
                importers.append(path.name)
    assert importers == [], f"each of these takes the registry's names from command_registry.py: {importers}"
    registry = ast.parse((PACKAGE / "command_registry.py").read_text(encoding="utf-8"))
    taken = sorted(node.module or "" for node in ast.walk(registry) if isinstance(node, ast.ImportFrom) and node.level == 1)
    assert taken == ["context"], f"the registry imports the engine's context alone, and it imports {taken}"
