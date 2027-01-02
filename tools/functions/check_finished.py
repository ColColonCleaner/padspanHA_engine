#!/usr/bin/env python
# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""Check the record of finished functions, and count them.

    python tools/functions/check_finished.py            check tests/finished_functions.toml
    python tools/functions/check_finished.py --open     also name each function that is not finished

docs/reference/FUNCTIONS.md lists the pre-engine version's functions. The record has one block for each function
that the new version has in full:

    [FN008]
    does = ["tests/engine/test_rooms.py::test_a_room_gets_its_color"]

    [[FN008.remembers]]
    text = "for each room, its color"
    tests = ["tests/engine/test_rooms.py::test_the_color_of_a_room_outlives_a_restart"]

    [[FN008.limits]]
    text = "1.5m to 30m"
    left_out = "why the new version does not have this limit"

`text` comes from the function's own text, so the check finds a record that is out of date. The tool prints one line
for each finding, and it exits with 1 when it has one:

    a block for a function that the list does not have
    a function with no test for what it does
    a remembered fact, a sentence in the limits, an outside system or a public name that no entry covers
    an entry whose text the function does not have, or with no test and no reason
    a test that does not exist
"""

from __future__ import annotations

import ast
import re
import sys
import tomllib
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
LIST = ROOT / "docs" / "reference" / "FUNCTIONS.md"
RECORD = ROOT / "tests" / "finished_functions.toml"
# The heading of each part in the list, and its name in the record.
PARTS = {"Remembers": "remembers", "Limits": "limits", "Outside": "outside", "Public names": "public_names"}
NOTHING = re.compile(r"(nothing|none)\b[^.]*\.?", re.IGNORECASE)


@dataclass(slots=True)
class Function:
    """One function of the list. `parts` has the statements that the record must cover, by the part's name."""

    title: str
    parts: dict[str, list[str]] = field(default_factory=dict)


def functions(text: str) -> dict[str, Function]:
    """The functions in the list, by their id."""
    found: dict[str, Function] = {}
    for block in re.split(r"^(?=#{1,3} )", text, flags=re.MULTILINE):
        heading = re.match(r"### (FN\d{3}) (.+)", block)
        if heading:
            found[heading[1]] = function = Function(heading[2].strip())
            for part in re.split(r"^(?=- \*\*)", block, flags=re.MULTILINE)[1:]:
                name = re.match(r"- \*\*([^*:]+):\*\*", part)
                if name and name[1] in PARTS:
                    function.parts[PARTS[name[1]]] = _statements(part[name.end() :])
    return found


def _statements(text: str) -> list[str]:
    """The items of a part that is a list, or its sentences. A part that says `nothing` has none."""
    first, *items = re.split(r"^ +- ", text, flags=re.MULTILINE)
    lead = [] if NOTHING.fullmatch(first.strip()) else re.split(r"(?<=[.!?]) (?=[A-Z*`])", " ".join(first.split()))
    return [statement for statement in (*lead, *(" ".join(item.split()) for item in items)) if statement]


@cache
def _tests_in(path: Path) -> frozenset[str]:
    """The names of the tests in a file: the functions of a Python file, or the titles in a TypeScript file."""
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".py":
        return frozenset(
            node.name
            for node in ast.walk(ast.parse(text))
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")
        )
    return frozenset(title for _, title in re.findall(r"\b(?:it|test)\((['\"`])(.+?)\1", text))


def _missing(root: Path, tests: Any) -> list[str]:
    """The tests that do not exist. A test is the path of its file, `::` and its name."""
    found = []
    for test in tests if isinstance(tests, list) else [tests]:
        name, _, title = str(test).partition("::")
        path = root / name
        if not path.is_file() or title not in _tests_in(path):
            found.append(str(test))
    return found


def findings(listed: dict[str, Function], record: dict[str, Any], root: Path) -> list[str]:
    found = []
    for key, block in record.items():
        function = listed.get(key)
        if function is None:
            found.append(f"{key}: the list has no such function")
            continue
        if not block.get("does"):
            found.append(f"{key}: no test for what it does")
        found += [f"{key}: no such test: {test}" for test in _missing(root, block.get("does") or [])]
        for part in PARTS.values():
            entries = block.get(part) or []
            statements = function.parts.get(part, [])
            for entry in entries:
                text, tests = str(entry.get("text") or ""), entry.get("tests") or []
                if not text or not any(text in statement for statement in statements):
                    found.append(f"{key}: {part}: the function does not say: {text}")
                if not tests and not entry.get("left_out"):
                    found.append(f"{key}: {part}: no test and no reason: {text}")
                found += [f"{key}: {part}: no such test: {test}" for test in _missing(root, tests)]
            texts = [str(entry.get("text")) for entry in entries if entry.get("text")]
            found += [
                f"{key}: {part}: nothing covers: {statement}"
                for statement in statements
                if not any(text in statement for text in texts)
            ]
        unknown = sorted(set(block) - {"does", *PARTS.values()})
        found += [f"{key}: a part that the list does not have: {part}" for part in unknown]
    return found


def main(arguments: list[str]) -> int:
    listed = functions(LIST.read_text(encoding="utf-8"))
    record = tomllib.loads(RECORD.read_text(encoding="utf-8"))
    found = findings(listed, record, ROOT)
    for line in found:
        print(line)
    if "--open" in arguments:
        for key, function in listed.items():
            if key not in record:
                print(f"open: {key} {function.title}")
    print(
        f"{'FAIL' if found else 'PASS'}: {len(record)} of {len(listed)} functions are finished, {len(found)} findings"
    )
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
