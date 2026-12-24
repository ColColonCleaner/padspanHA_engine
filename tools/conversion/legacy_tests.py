# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Each legacy test that can run does run, and each one that cannot is known (CONVERSION_PLAN.md, section 2).

The legacy integration does not import while Phases 1 to 4 run. A legacy test
file directly in `tests/` that imports it, or that imports Home Assistant,
fails at that import, and it waits for the phase of its module. Many legacy
test files import neither: they read the source as text, they run a panel file
in node, or they test a tool. Each of those holds a rule of the product, and a
move of a file can break the rule or the test. So this check runs each legacy
test file, and it sorts each failure into one of three classes:

    imports    the failure is an import of Home Assistant or of the legacy integration. The test waits for the
               phase of its module, and it needs no entry anywhere.
    listed     `tools/conversion/tables/legacy-tests-waiting.json` holds the test with the reason (`why`), with what
               ends the wait (`until`), and with a part of the exception's text that the failure holds while the
               reason is true (`expects`). A listed test that fails with another text fails the check: the wait
               ended and something else is wrong, and the entry must not hide that.
    unlisted   any other failure. The check fails.

An entry of the table that covers no failure any more is stale, and the check
fails for it too, so the table holds only what waits.

    python tools/conversion/legacy_tests.py --check tools/conversion/tables/legacy-tests-waiting.json
    python tools/conversion/legacy_tests.py --check <table> --report <file>     also writes each failure with its class
    python tools/conversion/legacy_tests.py --check <table> tests/test_a.py     one file or more, in place of all

A run of each file takes about 13 minutes, so the run is for the whole check
list, and a step runs the files that it changed. A stale entry counts only for
the files of the run.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TESTS = "tests"
ENGINE_TESTS = "engine"
OWN_PREFIX = "test_conversion_"            # the conversion's own tests: the first check of the phase runs them
# The exception line of a failure that is an import of Home Assistant or of the legacy integration. pytest marks
# each line of the exception with `E` at its start.
IMPORT_WAIT = re.compile(
    r"^E\s+(?:ModuleNotFoundError: No module named '(?:homeassistant|custom_components\.padspan_ha)[.']"
    r"|KeyError: 'homeassistant[.']"
    r"|ImportError: cannot import name '[^']+' from '(?:homeassistant|custom_components\.padspan_ha)[.']"
    r"|AttributeError: module 'custom_components\.padspan_ha' has no attribute)",
    re.MULTILINE,
)


class Recorder:
    """A pytest plugin object that keeps each failure's id and text, and the count of the tests that passed."""

    def __init__(self) -> None:
        self.failures: dict[str, str] = {}
        self.passed = 0
        self.skipped = 0

    def pytest_collectreport(self, report) -> None:
        if report.failed:
            self.failures[report.nodeid] = report.longreprtext

    def pytest_runtest_logreport(self, report) -> None:
        if report.failed:
            self.failures.setdefault(report.nodeid, report.longreprtext)
        elif report.when == "call" and report.passed:
            self.passed += 1
        elif report.skipped:
            self.skipped += 1


def legacy_files(root: Path = ROOT) -> list[str]:
    """Each legacy test file, as a path from the repository's root: a test file under `tests/` that is not the
    engine's and not the conversion's own."""
    found = []
    for path in sorted((root / TESTS).rglob("test_*.py")):
        relative = path.relative_to(root)
        if relative.parts[1] == ENGINE_TESTS or path.name.startswith(OWN_PREFIX):
            continue
        found.append(relative.as_posix())
    return found


def is_import_wait(text: str) -> bool:
    return bool(IMPORT_WAIT.search(text))


def covers(key: str, test_id: str) -> bool:
    """Whether a table key covers a test id: the id itself, its file, or the test with each of its parameters."""
    return test_id == key or test_id.startswith((key + "::", key + "["))


def judge(failures: dict[str, str], waiting: dict[str, dict], ran: list[str]) -> dict[str, list[str]]:
    """Sorts each failure into its class, and names each table key of a file of the run that covers no failure."""
    sorted_out: dict[str, list[str]] = {"imports": [], "listed": [], "unlisted": [], "stale": [], "no_reason": [], "other_reason": []}
    used: set[str] = set()
    for test_id, text in sorted(failures.items()):
        keys = [key for key in waiting if covers(key, test_id)]
        if keys:
            used.update(keys)
            sorted_out["listed"].append(test_id)
            # An entry waits for one reason. A failure with another text is another fault, or the wait ended and
            # the test now fails for something else.
            if not any(str((waiting[key] or {}).get("expects") or "") in text for key in keys
                       if isinstance(waiting[key], dict) and waiting[key].get("expects")):
                sorted_out["other_reason"].append(test_id)
        elif is_import_wait(text):
            sorted_out["imports"].append(test_id)
        else:
            sorted_out["unlisted"].append(test_id)
    for key, entry in sorted(waiting.items()):
        if key.split("::")[0] not in ran:
            continue
        if key not in used:
            sorted_out["stale"].append(key)
        if not (isinstance(entry, dict) and all(str(entry.get(name) or "").strip() for name in ("why", "until", "expects"))):
            sorted_out["no_reason"].append(key)
    return sorted_out


def run(files: list[str], root: Path = ROOT) -> Recorder:
    """Runs the files in this process, with the repository's root as the folder of the run."""
    recorder = Recorder()
    pytest.main(["-q", "-p", "no:cacheprovider", "--continue-on-collection-errors", "--tb=short", "--rootdir", str(root),
                 *[str(root / name) for name in files]], plugins=[recorder])
    # pytest gives a test id from its root folder, and a file that is under another folder as a longer path.
    recorder.failures = {_from_root(test_id, root): text for test_id, text in recorder.failures.items()}
    return recorder


def _from_root(test_id: str, root: Path) -> str:
    name, mark, rest = test_id.partition("::")
    path = Path(name)
    if path.is_absolute():
        try:
            name = path.relative_to(root).as_posix()
        except ValueError:
            name = path.as_posix()
    return name.replace("\\", "/") + mark + rest


def first_reason(text: str) -> str:
    """The first exception line of a failure's text, for the report."""
    for line in text.splitlines():
        if line.startswith("E "):
            return line[1:].strip()[:300]
    return ""


def main(argv: list[str], root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", required=True, help="the table of the tests that wait")
    parser.add_argument("--report", help="a file that takes each failure with its class and its first exception line")
    parser.add_argument("files", nargs="*", help="legacy test files, in place of each one")
    args = parser.parse_args(argv)
    waiting = json.loads(Path(args.check).read_text(encoding="utf-8"))["tests"]
    files = [Path(name).as_posix() for name in args.files] or legacy_files(root)
    recorder = run(files, root)
    result = judge(recorder.failures, waiting, files)
    if args.report:
        lines = [f"{kind}\t{test_id}\t{first_reason(recorder.failures.get(test_id, ''))}"
                 for kind in ("unlisted", "listed", "imports") for test_id in result[kind]]
        Path(args.report).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    faults = [f"a failure that is no import wait and that the table does not hold: {test_id}: {first_reason(recorder.failures[test_id])}"
              for test_id in result["unlisted"]]
    faults += [f"the table holds an entry that covers no failure any more: {key}" for key in result["stale"]]
    faults += [f"the table's entry has no `why`, no `until` or no `expects`: {key}" for key in result["no_reason"]]
    faults += [f"a listed test fails with another text than its entry expects: {test_id}: {first_reason(recorder.failures[test_id])}"
               for test_id in result["other_reason"]]
    for fault in faults:
        print("FAULT: " + fault)
    print(f"{'FAIL' if faults else 'PASS'}: {len(files)} legacy test files, {recorder.passed} tests passed, {recorder.skipped} skipped, "
          f"{len(result['imports'])} wait for an import, {len(result['listed'])} wait by the table, "
          f"{len(result['unlisted'])} unlisted, {len(result['stale'])} stale")
    return 1 if faults else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
