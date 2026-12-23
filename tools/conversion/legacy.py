# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Where the conversion's tools read the legacy build (CONVERSION_PLAN.md, section 2).

The legacy build is the product at the starting commit. Each legacy file leaves
`main` in the phase that replaces it, so a tool that reads legacy source reads a
worktree of the starting commit, never the working tree of `main`:

    git worktree add --detach ../starting-commit 9c6fc55a6

The worktree sits beside the repository as `starting-commit`. The environment
variable PADSPAN_LEGACY_WORKTREE names another path.

    python tools/conversion/legacy.py      prints the worktree's path, or exits 1 with the command above
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STARTING_COMMIT = "9c6fc55a6"
VARIABLE = "PADSPAN_LEGACY_WORKTREE"
DEFAULT = ROOT.parent / "starting-commit"
MARK = Path("custom_components") / "padspan_ha" / "const.py"
HOW = f"git worktree add --detach ../starting-commit {STARTING_COMMIT}"


def find(environ: dict[str, str] | None = None, default: Path = DEFAULT) -> Path | None:
    """The worktree's folder, or None where no folder with the legacy integration is there."""
    named = (os.environ if environ is None else environ).get(VARIABLE)
    path = Path(named) if named else default
    return path.resolve() if (path / MARK).is_file() else None


def root(environ: dict[str, str] | None = None, default: Path = DEFAULT) -> Path:
    """The worktree's folder. Ends the run with the command that makes the worktree where it is absent."""
    path = find(environ, default)
    if path is None:
        raise SystemExit(f"no worktree of the starting commit. From the repository's root, run: {HOW}")
    return path


if __name__ == "__main__":
    print(root())
