# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Where the product's Python source is now, for a script that reads it as text.

The conversion moves legacy modules from custom_components/padspan_ha into the engine package
custom_components/padspan_ha/engine/padspan_engine, whole or in part (CONVERSION_PLAN.md, section 2). A split module
has a file of the same name in each place: the engine's file holds the engine's part, and the integration's file the
bridge's part. A script that reads a legacy module by its name reads each file that holds it now, and a script that
reads each Python file of the product reads the engine package too.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INTEGRATION = ROOT / "custom_components" / "padspan_ha"
ENGINE = INTEGRATION / "engine" / "padspan_engine"


def python_files() -> list[Path]:
    """Each Python file of the product: the integration's own files and each file of the engine package."""
    return sorted(p for p in INTEGRATION.rglob("*.py") if "__pycache__" not in p.parts)


@lru_cache(maxsize=None)
def modules() -> dict[str, tuple[Path, ...]]:
    """Each module of the product, with each file that holds it now, the engine's file first.

    A file directly in the engine package takes its bare name ("const.py"), the name of the legacy module that it
    came from, so a split module is one entry with two files. Each other file takes its path from the integration's
    folder: the integration's own files keep their bare names, and the engine package's own `__init__.py` and the
    files of its subpackages keep their longer paths, as no legacy module had those names.
    """
    out: dict[str, list[Path]] = {}
    for path in python_files():
        relative = path.relative_to(INTEGRATION)
        if path.parent == ENGINE and path.name != "__init__.py":
            key = path.name
        else:
            key = relative.as_posix()
        out.setdefault(key, []).append(path)
    return {key: tuple(sorted(files, key=lambda p: p.parent != ENGINE)) for key, files in sorted(out.items())}


ENGINE_IMPORT = "engine.padspan_engine."      # a relative import of the integration's folder that names the engine package


def imported_module(module: str) -> str | None:
    """The key in `modules()` of the module that a relative import of the integration's folder names, or None when
    no file of the product holds it. A bridge file imports a module that moved whole from the engine package
    (`from .engine.padspan_engine.forensics_store import ...`), and that names the same module as its bare name."""
    name = module[len(ENGINE_IMPORT):] if module.startswith(ENGINE_IMPORT) else module
    key = name + ".py"
    return key if key in modules() else None


def module_files(name: str) -> tuple[Path, ...]:
    """Each file that holds the module `name` ("settings_store.py") now: the engine's file, then the integration's."""
    try:
        return modules()[name]
    except KeyError:
        raise FileNotFoundError(f"no file of the product holds {name}: neither the integration's folder nor the "
                                f"engine package has it") from None
