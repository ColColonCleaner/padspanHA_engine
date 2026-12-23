#!/usr/bin/env python
# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Run the checks of the conversion phase in work (CONVERSION_PLAN.md, section 2).

    python tools/conversion/run_checks.py          run each check of checks.json, and exit 1 if one fails
    python tools/conversion/run_checks.py --list   print each command, and run nothing

The tree is broken on purpose while the conversion runs, so a push runs only
the checks that the phase in work lists in tools/conversion/checks.json. The
test workflow and a local run before a commit use this one command, so both
run the same checks.

A check is a Python module call: `args` after the interpreter, then `paths`.
A path that does not exist is a fault of the list, and nothing runs then.

Where the list holds `"legacy_worktree": true`, a check of the phase reads the
legacy build from the worktree of the starting commit (tools/conversion/legacy.py).
Without that worktree nothing runs, because a test that needs it skips itself.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHECKS = Path(__file__).resolve().with_name("checks.json")


def legacy():
    """tools/conversion/legacy.py as a module."""
    spec = importlib.util.spec_from_file_location("conversion_legacy", Path(__file__).resolve().with_name("legacy.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_checks(path: Path = CHECKS) -> dict:
    """The phase number and its checks."""
    return json.loads(path.read_text(encoding="utf-8"))


def missing_paths(checks: dict, root: Path = ROOT) -> list[str]:
    """Each listed path that the tree does not hold, as `<check name>: <path>`."""
    return [f"{check['name']}: {path}" for check in checks["checks"] for path in check["paths"] if not (root / path).exists()]


def commands(checks: dict, python: str = sys.executable) -> list[tuple[str, list[str]]]:
    """Each check's name with its full command."""
    return [(check["name"], [python, *check["args"], *check["paths"]]) for check in checks["checks"]]


def main(argv: list[str], path: Path = CHECKS, root: Path = ROOT, worktree: Path | None | bool = False) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--list", action="store_true", help="print each command, and run nothing")
    args = parser.parse_args(argv)
    checks = load_checks(path)
    missing = missing_paths(checks, root)
    for line in missing:
        print(f"MISSING {line}")
    if missing:
        print("no check ran, because the list names a path that does not exist")
        return 2
    if checks.get("legacy_worktree") and not args.list:
        found = legacy().find() if worktree is False else worktree
        if found is None:
            print(f"MISSING the worktree of the starting commit. From the repository's root, run: {legacy().HOW}")
            print("no check ran, because a check of the phase reads the legacy build from that worktree")
            return 2
    failed: list[str] = []
    for name, command in commands(checks):
        print(f"phase {checks['phase']}: {name}: {' '.join(command[1:])}", flush=True)
        if args.list:
            continue
        if subprocess.run(command, cwd=root, check=False).returncode != 0:
            failed.append(name)
    for name in failed:
        print(f"FAILED {name}")
    if not args.list:
        print(f"{'FAIL' if failed else 'PASS'}: phase {checks['phase']}, {len(checks['checks'])} checks, {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
