# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine package imports no `homeassistant` module, and the contract imports the standard library only.

This is the scan of the package's imports (CONVERSION_PLAN.md, section 5). The
run that checks `sys.modules` after an engine start sits with the tests of the
engine's process.
"""
from __future__ import annotations

import ast
import asyncio
import io
import sys
import threading
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[2] / "custom_components" / "padspan_ha" / "engine"
PACKAGE = ENGINE / "padspan_engine"
CONTRACT = PACKAGE / "contract"


def _imports(path: Path) -> list[tuple[str, int]]:
    """Each module that a file imports, with its dots for a relative import."""
    found: list[tuple[str, int]] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
        if isinstance(node, ast.Import):
            found += [(alias.name, 0) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            found.append((node.module or "", node.level))
    return found


def _files(folder: Path) -> list[Path]:
    return sorted(p for p in folder.rglob("*.py") if "__pycache__" not in p.parts)


def test_the_engine_folder_holds_the_package_and_the_launcher_and_nothing_else() -> None:
    names = sorted(p.name for p in ENGINE.iterdir() if p.name != "__pycache__")
    assert set(names) <= {"padspan_engine", "run_padspan_engine.py"}, names
    assert "padspan_engine" in names


def test_each_name_that_a_running_engine_shows_carries_padspans_name(capsys) -> None:
    """The engine is PadSpan's engine. A file in Home Assistant's config folder, a line of a process list and a
    command on the frame stream each say whose engine it is (CONVERSION_PLAN.md, section 5)."""
    from padspan_engine import process
    from padspan_engine.storage import db

    readers = []

    def _read() -> bytes:
        """The end of the input, with the name of the thread that asks for it."""
        readers.append(threading.current_thread().name)
        return b""

    assert asyncio.run(process.EngineProcess(_read, io.BytesIO()).run()) == process.EXIT_OK
    process.log("an example line")
    assert capsys.readouterr().err == "padspan_engine: an example line\n"
    assert readers == ["padspan-engine-stdin"]
    seen = {"the launcher": next(p.name for p in ENGINE.glob("*.py")), "the lock file": process.LOCK_NAME,
            "the database": db.DATABASE_NAME, "the info command": process.INFO_COMMAND}
    for what, name in seen.items():
        assert "padspan" in name, f"{what} is {name}"


def test_no_file_of_the_engine_imports_home_assistant_or_the_integration() -> None:
    for path in [*_files(PACKAGE), *[p for p in ENGINE.glob("*.py")]]:
        for module, level in _imports(path):
            top = module.split(".")[0]
            assert top != "homeassistant", f"{path.name} imports {module}"
            assert top != "custom_components", f"{path.name} imports {module}"


def test_no_file_of_the_engine_package_reaches_above_the_package_with_a_relative_import() -> None:
    for path in _files(PACKAGE):
        depth = len(path.relative_to(PACKAGE).parts)
        for module, level in _imports(path):
            assert level <= depth, f"{path.relative_to(PACKAGE)} imports {'.' * level}{module}, which leaves the package"


def test_the_contract_imports_the_standard_library_only() -> None:
    assert _files(CONTRACT), "the contract holds no module"
    for path in _files(CONTRACT):
        for module, level in _imports(path):
            if level:
                continue
            top = module.split(".")[0]
            assert top in sys.stdlib_module_names, f"contract/{path.name} imports {module}"
