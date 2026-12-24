# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Where a legacy module's source is now, for a legacy test that reads it as text or loads it from its file.

The conversion moves legacy modules from custom_components/padspan_ha into the engine package
custom_components/padspan_ha/engine/padspan_engine, whole or in part (CONVERSION_PLAN.md, section 2). A split module
has a file of the same name in each place: the engine's file holds the engine's part, and the integration's file the
bridge's part. A rule about the whole legacy module covers both files, so a test reads each file that holds the
module now.
"""

from __future__ import annotations

import sys
from pathlib import Path

INTEGRATION = Path(__file__).resolve().parents[1] / "custom_components" / "padspan_ha"
ENGINE_DIR = INTEGRATION / "engine"
ENGINE_PACKAGE = ENGINE_DIR / "padspan_engine"


def module_files(name: str) -> list[Path]:
    """Each file that holds the legacy module `name` ("snapshot_builder.py") now: the engine's file, then the
    integration's. A name that no file holds raises FileNotFoundError, as a read of a missing file does."""
    files = [folder / name for folder in (ENGINE_PACKAGE, INTEGRATION) if (folder / name).is_file()]
    if not files:
        raise FileNotFoundError(f"no file holds {name}: neither the engine package nor the integration's folder")
    return files


def module_text(name: str) -> str:
    """The text of each file that holds the legacy module `name` now, the engine's file first."""
    return "\n".join(path.read_text(encoding="utf-8") for path in module_files(name))


def python_files() -> list[Path]:
    """Each Python file of the product, for a test that scans the product's source: the integration's own files and
    each file under its `engine` folder (the engine package, its subpackages and the engine's start script). A rule
    that covered each legacy module covers the code that moved into the engine package too."""
    return sorted(p for p in INTEGRATION.rglob("*.py") if "__pycache__" not in p.parts)


def product_name(path: Path) -> str:
    """A product file's path from the integration's folder ("engine/padspan_engine/const.py"), for a test's message:
    a split module has two files with the same bare name."""
    return path.relative_to(INTEGRATION).as_posix()


def module_file(name: str) -> Path:
    """The one file that holds the legacy module `name` now, for a test that loads the module from its file. A split
    module has two files, and each holds only a part of the module, so a split module raises ValueError."""
    files = module_files(name)
    if len(files) > 1:
        raise ValueError(f"{name} is split between the engine package and the integration's folder")
    return files[0]


def engine_on_path() -> None:
    """Makes `padspan_engine` importable as a top-level package, as tests/engine/conftest.py does for the engine's
    tests, for a legacy test that imports a helper from a test file under tests/engine."""
    if str(ENGINE_DIR) not in sys.path:
        sys.path.insert(0, str(ENGINE_DIR))
