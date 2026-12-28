# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""The engine's folder holds the package and the launcher alone, each name that a running engine shows is PadSpan's, and
the contract loads the standard library only (CONVERSION_PLAN.md, section 5).

The linter holds that no file of the engine imports `homeassistant` or the integration (pyproject.toml, TID251 and
TID252). The run that checks `sys.modules` after an engine start sits with the tests of the engine's process.
"""
from __future__ import annotations

import asyncio
import io
import json
import subprocess
import sys
import threading
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[2] / "custom_components" / "padspan_ha" / "engine"
CONTRACT = ENGINE / "padspan_engine" / "contract"
# Imports each named module and prints each module that the imports loaded. The names from before the imports are left
# out, because the start of an interpreter can load a module of its environment.
LOADED = """
import importlib, json, sys
sys.path.insert(0, sys.argv[1])
before = set(sys.modules)
for name in json.loads(sys.argv[2]):
    importlib.import_module(name)
print(json.dumps(sorted(set(sys.modules) - before)))
"""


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


def test_an_import_of_each_contract_module_loads_the_standard_library_and_the_contract_alone() -> None:
    """The bridge imports the contract too, so the contract brings no package and no other module of the engine along.
    The import runs in a fresh interpreter in isolated mode."""
    stems = sorted(".".join(path.relative_to(CONTRACT).with_suffix("").parts) for path in CONTRACT.rglob("*.py"))
    names = ["padspan_engine.contract" if stem == "__init__" else f"padspan_engine.contract.{stem}" for stem in stems]
    assert {"padspan_engine.contract", "padspan_engine.contract.frames", "padspan_engine.contract.messages"} <= set(names)
    assert _loaded_beside_the_standard_library(names) == {"padspan_engine", *names}


def test_an_import_of_the_quiet_error_counts_loads_the_standard_library_and_that_module_alone() -> None:
    """Each module of the engine can import the counting function, so its module brings no other module of the engine
    along. An import of one there would make a circle."""
    name = "padspan_engine.quiet_errors"
    assert _loaded_beside_the_standard_library([name]) == {"padspan_engine", name}


def _loaded_beside_the_standard_library(names: list[str]) -> set[str]:
    """Each module outside the standard library that an import of the named modules loads in a fresh interpreter."""
    run = subprocess.run([sys.executable, "-I", "-c", LOADED, str(ENGINE), json.dumps(names)], capture_output=True, text=True,
                         timeout=60, check=False)
    assert run.returncode == 0, run.stderr[-4000:]
    loaded = set(json.loads(run.stdout))
    assert set(names) <= loaded
    return {name for name in loaded if name.split(".")[0] not in sys.stdlib_module_names}
