# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Each legacy test has a fate, and no legacy test runs (CONVERSION_PLAN.md, section 2).

A legacy test proves the legacy build, so this check runs none. It lists each
legacy test from the worktree of the starting commit by a parse of each test
file, with no import of one. The table `tools/conversion/tables/legacy-tests.json`
gives a legacy test its fate. A key of the table is a test file, a test class
or one test, as `tests/test_a.py`, `tests/test_a.py::TestB` or
`tests/test_a.py::test_c`. The longest key that covers a test gives its fate:

    test    a new test runs the same case in the rebuilt code. `test` names it, or a list names each one, as
            `<file>::<function>` or `<file>::<class>::<function>`. The file is in the tree, it holds that test, and
            it is no file of the starting commit: a legacy test that only moved did not get a new form.
    lint    a rule of the linter holds the form that the legacy test looked for. `rule` names it, and the linter's
            configuration in `pyproject.toml` selects it.
    gone    the case goes. `why` gives the reason.

The check fails for a row that covers no legacy test, for a row with no valid
fate, for a new test that the tree lacks, for a linter rule that the
configuration does not select, and for a legacy test file that is still in the
tree when each of its tests has a fate. A legacy test with no row is counted.
With `--complete`, which is the gate at the conversion's end, it is a fault.

    python tools/conversion/legacy_tests.py --check tools/conversion/tables/legacy-tests.json
    python tools/conversion/legacy_tests.py --check <table> --complete          each legacy test must have a fate
    python tools/conversion/legacy_tests.py --check <table> --report <file>     also writes each legacy test with its fate
"""
from __future__ import annotations

import argparse
import ast
import importlib.util
import json
import sys
import tomllib
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEST_FOLDERS = ("tests", "tests_ha")
FATES = ("test", "lint", "gone")
NO_FATE = "none"


def legacy():
    """tools/conversion/legacy.py as a module."""
    spec = importlib.util.spec_from_file_location("conversion_legacy", Path(__file__).resolve().with_name("legacy.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def tests_of(path: Path) -> list[str]:
    """Each test that pytest collects by name from one file, as `<function>` or `<class>::<function>`.

    A file that is absent or that does not parse gives no test."""
    try:
        with warnings.catch_warnings():
            # A legacy file's string with an invalid escape gives a SyntaxWarning at the parse.
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return []
    found: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            found.append(node.name)
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            found.extend(f"{node.name}::{item.name}" for item in node.body
                         if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith("test"))
    return found


def test_files(root: Path) -> list[str]:
    """Each test file under the test folders, as a path from `root`."""
    return [path.relative_to(root).as_posix() for folder in TEST_FOLDERS
            for path in sorted((root / folder).rglob("test_*.py")) if path.is_file()]


def legacy_tests(worktree: Path) -> dict[str, list[str]]:
    """Each legacy test file of the starting commit with its tests."""
    return {name: tests_of(worktree / name) for name in test_files(worktree)}


def keys_of(test_id: str) -> list[str]:
    """Each table key that covers a test id, the longest first: the id itself, its class and its file."""
    parts = test_id.split("::")
    return ["::".join(parts[:count]) for count in range(len(parts), 0, -1)]


def row_of(test_id: str, table: dict[str, dict]) -> str | None:
    """The longest key of the table that covers the test."""
    return next((key for key in keys_of(test_id) if key in table), None)


def selected_rules(root: Path) -> list[str]:
    """Each rule or rule prefix that the linter's configuration selects."""
    try:
        lint = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8")).get("tool", {}).get("ruff", {}).get("lint", {})
    except (OSError, tomllib.TOMLDecodeError):
        return []
    return [str(rule) for name in ("select", "extend-select") for rule in lint.get(name) or []]


def row_faults(key: str, row: object, root: Path, legacy_names: set[str], rules: list[str]) -> list[str]:
    """Each fault of one row's fate."""
    if not isinstance(row, dict) or row.get("fate") not in FATES:
        return [f"the row has no fate of {', '.join(FATES)}: {key}"]
    if row["fate"] == "gone":
        return [] if str(row.get("why") or "").strip() else [f"the row's fate is `gone` with no `why`: {key}"]
    if row["fate"] == "lint":
        rule = str(row.get("rule") or "").strip()
        if not rule:
            return [f"the row's fate is `lint` with no `rule`: {key}"]
        if not any(rule.startswith(selected) or selected == "ALL" for selected in rules):
            return [f"the linter's configuration in pyproject.toml does not select the rule {rule}: {key}"]
        return []
    named = row.get("test")
    names = [named] if isinstance(named, str) else list(named or [])
    if not names:
        return [f"the row's fate is `test` with no `test`: {key}"]
    faults = []
    for name in names:
        file, _, test = str(name).partition("::")
        if file in legacy_names:
            faults.append(f"the new test is in a file of the starting commit, so it is a legacy test: {key}: {name}")
        elif not test or test not in tests_of(root / file):
            faults.append(f"the tree holds no such test: {key}: {name}")
    return faults


def judge(tests: dict[str, list[str]], table: dict[str, dict], root: Path) -> dict:
    """Each legacy test's fate, and each fault of the table."""
    ids = [f"{name}::{test}" for name, found in tests.items() for test in found]
    rules = selected_rules(root)
    covering = {key for test_id in ids for key in keys_of(test_id)}
    faults: list[str] = []
    for key, row in sorted(table.items()):
        if key not in covering:
            faults.append(f"the row covers no legacy test of the starting commit: {key}")
        faults.extend(row_faults(key, row, root, set(tests), rules))
    fates: dict[str, str] = {}
    for test_id in ids:
        key = row_of(test_id, table)
        row = table.get(key) if key else None
        fates[test_id] = row["fate"] if isinstance(row, dict) and row.get("fate") in FATES else NO_FATE
    for name, found in sorted(tests.items()):
        if found and (root / name).is_file() and all(fates[f"{name}::{test}"] != NO_FATE for test in found):
            faults.append(f"each test of the legacy test file has a fate, and the file is still in the tree: {name}")
    return {"fates": fates, "faults": faults}


def main(argv: list[str], root: Path = ROOT, worktree: Path | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", required=True, help="the table of the fates")
    parser.add_argument("--complete", action="store_true", help="a legacy test with no fate is a fault")
    parser.add_argument("--report", help="a file that takes each legacy test with its fate")
    args = parser.parse_args(argv)
    table = json.loads(Path(args.check).read_text(encoding="utf-8"))["tests"]
    tests = legacy_tests(worktree or legacy().root())
    result = judge(tests, table, root)
    fates = result["fates"]
    if args.report:
        Path(args.report).write_text("".join(f"{fate}\t{test_id}\n" for test_id, fate in sorted(fates.items())),
                                     encoding="utf-8", newline="\n")
    count = {fate: sum(1 for value in fates.values() if value == fate) for fate in (*FATES, NO_FATE)}
    faults = list(result["faults"])
    if args.complete and count[NO_FATE]:
        faults.append(f"{count[NO_FATE]} legacy tests have no fate")
    for fault in faults:
        print("FAULT: " + fault)
    print(f"{'FAIL' if faults else 'PASS'}: {len(fates)} legacy tests in {len(tests)} files of the starting commit, "
          f"and none ran. A new test: {count['test']}, a linter rule: {count['lint']}, gone: {count['gone']}, "
          f"no fate yet: {count[NO_FATE]}")
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
