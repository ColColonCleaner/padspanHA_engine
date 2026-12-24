"""Load PadSpan's own positioning modules outside Home Assistant.

The benchmark must score the code PadSpan actually runs (knn_locate, the
held-out spatial solve), not a copy of it. Those modules are in the engine
package (custom_components/padspan_ha/engine/padspan_engine), which imports
no homeassistant module, so each one is imported as the engine's own process
imports it: `padspan_engine.<name>`, with the folder that holds the package
on the path, as engine/run_padspan_engine.py puts it there.

Nothing here touches a real install; it only reads the source files.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parents[2] / "custom_components" / "padspan_ha" / "engine"
PACKAGE = "padspan_engine"


def module(name: str):
    """PadSpan's own module `name` (e.g. "heldout", "calibration_store"), from the engine package."""
    if not (ENGINE_DIR / PACKAGE / f"{name}.py").is_file():
        raise ModuleNotFoundError(f"the engine package has no module {name}", name=f"{PACKAGE}.{name}")
    if str(ENGINE_DIR) not in sys.path:
        sys.path.insert(0, str(ENGINE_DIR))
    return importlib.import_module(f"{PACKAGE}.{name}")
