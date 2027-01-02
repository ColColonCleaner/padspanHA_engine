# PadSpan HA — BLE Room-Presence Tracking for Home Assistant
# Copyright (C) 2026 Garry Broeckling
# Licensed under the GNU General Public License v3.0
"""tools/functions/check_finished.py finds each gap in the record of finished functions, with a small made-up list."""

from __future__ import annotations

import importlib.util
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools" / "functions" / "check_finished.py"
LIST = """# The functions

- **Does** says what a person can do.

## The house

### FN001 Color a room

- **Does:** A person picks a color. Every map shows it.
- **Remembers:**
  - for each room, its color. A person sets it.
  - when it changed
- **Limits:** 1.5m to 30m. At most 24 colors.
- **Outside:** nothing

### FN002 See the rooms

- **Does:** A table lists each room.
- **Remembers:** nothing of its own.
"""
SOUND = """
[FN001]
does = ["tests/test_rooms.py::test_a_color"]
[[FN001.remembers]]
text = "for each room, its color"
tests = ["tests/test_rooms.py::test_a_restart", "client/rooms.test.ts::keeps the color"]
[[FN001.remembers]]
text = "when it changed"
left_out = "No screen shows it."
[[FN001.limits]]
text = "1.5m to 30m"
tests = ["tests/test_rooms.py::test_a_restart"]
[[FN001.limits]]
text = "24 colors"
tests = ["tests/test_rooms.py::test_a_color"]
[FN002]
does = ["tests/test_rooms.py::test_a_color"]
"""


@pytest.fixture(scope="module")
def check():
    spec = importlib.util.spec_from_file_location("check_finished", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # a dataclass looks its module up
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def root(tmp_path) -> Path:
    (tmp_path / "tests").mkdir()
    (tmp_path / "client").mkdir()
    (tmp_path / "tests" / "test_rooms.py").write_text(
        "def test_a_color(): ...\nasync def test_a_restart(): ...\ndef helper(): ...\n", encoding="utf-8"
    )
    (tmp_path / "client" / "rooms.test.ts").write_text("it('keeps the color', () => {})\n", encoding="utf-8")
    return tmp_path


def found(check, root: Path, record: str) -> list[str]:
    return check.findings(check.functions(LIST), tomllib.loads(record), root)


def test_the_statements_of_each_function_are_read(check) -> None:
    listed = check.functions(LIST)
    assert [(key, function.title) for key, function in listed.items()] == [
        ("FN001", "Color a room"),
        ("FN002", "See the rooms"),
    ]
    assert listed["FN001"].parts == {
        "remembers": ["for each room, its color. A person sets it.", "when it changed"],
        "limits": ["1.5m to 30m.", "At most 24 colors."],
        "outside": [],
    }
    assert listed["FN002"].parts == {"remembers": []}


def test_a_record_that_covers_each_statement_has_no_finding(check, root) -> None:
    assert found(check, root, SOUND) == []


@pytest.mark.parametrize(
    ("old", "new", "finding"),
    [
        ("[FN002]", "[FN003]", "FN003: the list has no such function"),
        (
            '[FN002]\ndoes = ["tests/test_rooms.py::test_a_color"]',
            "[FN002]\ndoes = []",
            "FN002: no test for what it does",
        ),
        ("::keeps the color", "::keeps a color", "FN001: remembers: no such test: client/rooms.test.ts::keeps a color"),
        ('text = "24 colors"', 'text = "25 colors"', "FN001: limits: the function does not say: 25 colors"),
        ('text = "24 colors"', 'text = "30m"', "FN001: limits: nothing covers: At most 24 colors."),
        ('left_out = "No screen shows it."', "", "FN001: remembers: no test and no reason: when it changed"),
        (
            '[[FN001.limits]]\ntext = "1.5m',
            '[[FN001.limit]]\ntext = "1.5m',
            "FN001: a part that the list does not have: limit",
        ),
    ],
)
def test_each_gap_is_a_finding(check, root, old, new, finding) -> None:
    assert SOUND.count(old) >= 1
    assert finding in found(check, root, SOUND.replace(old, new, 1))


@pytest.mark.parametrize("test", ["tests/test_rooms.py::helper", "tests/test_rooms.py", "tests/gone.py::test_a_color"])
def test_only_a_test_that_exists_counts(check, root, test) -> None:
    record = SOUND.replace("tests/test_rooms.py::test_a_color", test, 1)
    assert found(check, root, record) == [f"FN001: no such test: {test}"]


def test_the_list_of_the_repository_is_read_whole(check) -> None:
    text = check.LIST.read_text(encoding="utf-8")
    listed = check.functions(text)
    assert len(listed) == text.count("\n### FN") == 380
    for heading, part in check.PARTS.items():
        assert sum(part in function.parts for function in listed.values()) == text.count(f"\n- **{heading}:**")


def test_the_record_of_the_repository_has_no_finding(check) -> None:
    assert check.main([]) == 0
